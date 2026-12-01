"""今日の仕事（AI ワークキュー）: 画面を渡り歩いて仕事を探す働き方から、AI が並べた「次にやること」を上から片付ける働き方へ。

- 反響・入金・募集・媒介・請求の各業務から、今日手を付けるべきものを集めて優先度順に並べる
- 各項目に AI の提案（返信下書き・消込候補・賃料の見直し・督促文）を付け、ワンクリックで実行できるようにする
- 実行・修正・見送りはすべて判断データ（ai_decisions）として残り、提案の改善と効果測定に使われる
- 見送った項目は理由を残し、その日のキューから外す（翌日に再評価）
優先度の配点は PoC の仮定。判断データ（どの項目がよく見送られるか）を見て調整する。
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import BankTransaction, BrokerageAgreement, Customer, Deal, Invoice, Lease, Listing, Unit, Building
from app.services import brokerage, decisions, listings, marketing, match, pricing

KIND_LABEL = {"compliance": "コンプライアンス", "reply": "反響対応", "followup": "追客", "allocate": "入金消込", "reprice": "賃料の見直し",
              "brokerage": "媒介契約", "dunning": "督促"}
DISMISS_REASONS = ["今日は対応できない", "提案が合っていない", "対応済み（システム外で）", "担当ではない", "その他"]


def _dunning_text(tenant: str, invoice_no: str, month: str, remaining: int, due: date) -> str:
    return (f"{tenant} 様\n\nいつもお世話になっております。\n{month} 分のご請求（請求番号 {invoice_no}）につきまして、"
            f"お支払期日の {due.month}月{due.day}日 を過ぎておりますが、{remaining:,}円 のご入金が確認できておりません。\n"
            "お手数ですが、ご確認のうえお振込みをお願いいたします。行き違いでお支払い済みの場合は、ご容赦ください。\n\n管理担当")


def build(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    now = datetime.now(timezone.utc)
    skip = decisions.dismissed_today(db)
    items: list[dict] = []

    # 1. コンプライアンス: 自社では募集していないのにポータルに残っている掲載（おとり広告のリスク）
    for r in listings.bait_ad_risks(db):
        items.append({"key": f"bait:{r['listing_no']}:{r['portal']}", "kind": "compliance", "priority": 98,
                      "title": f"{r['listing_no']} がポータル（{r['portal']}）に残っています",
                      "detail": "募集中でない物件の掲載は、おとり広告とみなされるおそれがあります",
                      "reasons": ["取り下げの失敗を検知"], "action": {"type": "sync", "label": "取り下げを再実行"}})

    # 2. 反響対応と追客（リードスコアの順）
    leads = {l["deal_id"]: l for l in marketing.lead_scores(db, today)}
    rows = db.execute(select(Deal, Customer, Listing).join(Customer, Customer.id == Deal.customer_id)
                      .outerjoin(Listing, Listing.id == Deal.listing_id).where(Deal.stage.in_(("new", "contacted", "viewing", "applying")))).all()
    for d, c, l in rows:
        lead = leads.get(str(d.id), {"score": 50, "reasons": []})
        if d.stage == "new":
            mins = int((now - d.received_at).total_seconds() // 60)
            late = mins >= 30
            items.append({"key": f"reply:{d.id}", "kind": "reply", "priority": max(86, min(97, lead["score"] + 25)) if late else min(84, lead["score"] + 10),
                          "title": f"{c.name} 様へ最初の返信", "detail": f"{l.listing_no if l else '物件未指定'} ・ 受付から {mins // 60} 時間 {mins % 60} 分",
                          "reasons": (["30 分以上未対応（初回連絡が遅いほど内見率が下がる）"] if late else []) + lead["reasons"][:2],
                          "action": {"type": "reply", "label": "AI 返信下書きを開く", "deal_id": str(d.id), "version": d.version}})
        elif d.next_contact_on and d.next_contact_on <= today:
            items.append({"key": f"follow:{d.id}", "kind": "followup", "priority": min(90, lead["score"]),
                          "title": f"{c.name} 様に連絡（{'期日超過' if d.next_contact_on < today else '本日予定'}）",
                          "detail": f"段階：{d.stage} ・ 次回連絡日 {d.next_contact_on.isoformat()}", "reasons": lead["reasons"][:3],
                          "action": {"type": "open", "label": "反響・追客を開く", "href": "/deals"}})

    # 3. 入金の消込（AI 候補つき）
    for t in db.execute(select(BankTransaction).where(BankTransaction.status == "review")).scalars():
        sug = match.suggest(db, t, limit=1)
        top = sug["items"][0] if sug["items"] else None
        if top and top["score"] >= 60:
            action = {"type": "allocate", "label": f"{top['invoice_no']} に {top['suggest_amount_yen']:,}円 を消し込む", "txn_id": str(t.id),
                      "invoice_id": top["invoice_id"], "amount_yen": top["suggest_amount_yen"], "score": top["score"]}
            reasons = top["reasons"]
        else:
            action = {"type": "open", "label": "入金消込を開く", "href": "/money?tab=bank"}
            reasons = [t.review_reason or "要確認"]
        items.append({"key": f"txn:{t.id}", "kind": "allocate", "priority": 75 if top else 60,
                      "title": f"入金 {t.payer_name} {t.amount_yen:,}円 の消込", "detail": t.review_reason or "", "reasons": reasons, "action": action})

    # 4. 賃料の見直し（相場から ±10% 超の募集中物件）
    try:
        priced = pricing.price_listings(db, today)
    except ValueError:
        priced = []
    versions = dict(db.execute(select(Listing.listing_no, Listing.version)).all())
    for p in priced:
        if p["verdict"] == "fair" or p["status"] not in ("open", "paused"):
            continue
        dev = p["deviation"]
        gap = p["estimate_yen"] - p["rent_yen"]
        impact = f"月 {gap:+,}円（年 {gap * 12:+,}円）の見込み" if dev < 0 else f"相場より {dev:.0%} 高く、反響が減るおそれ"
        items.append({"key": f"price:{p['listing_no']}", "kind": "reprice", "priority": min(85, 50 + round(abs(dev) * 120)),
                      "title": f"{p['property']} の賃料を見直す（{'安すぎ' if dev < 0 else '高すぎ'}）",
                      "detail": f"募集 {p['rent_yen']:,}円 → 推定 {p['estimate_yen']:,}円（80% 区間 {p['low_yen']:,}〜{p['high_yen']:,}円）",
                      "impact": impact, "impact_tone": "gain" if dev < 0 else "risk",
                      "reasons": [f"{f['factor']} {f['yen']:+,}円" for f in p["factors"][:3]],
                      "action": {"type": "reprice", "label": f"{p['estimate_yen']:,}円 に変更", "listing_id": p["listing_id"],
                                 "version": versions.get(p["listing_no"]), "rent_yen": p["rent_yen"], "estimate_yen": p["estimate_yen"],
                                 "low_yen": p["low_yen"], "high_yen": p["high_yen"]}})

    # 5. 媒介契約の期限
    for a in db.execute(select(BrokerageAgreement)).scalars():
        st = brokerage.status_of(db, a, today)
        if st["alerts"]:
            overdue = any("過ぎています" in x for x in st["alerts"])
            items.append({"key": f"brk:{a.id}:{today.isoformat()}", "kind": "brokerage", "priority": 92 if overdue else 80,
                          "title": f"媒介契約（{a.client_name}）", "detail": " ／ ".join(st["alerts"]), "reasons": ["宅建業法上の期限"],
                          "action": {"type": "open", "label": "媒介契約を開く", "href": "/brokerage"}})

    # 6. 督促（期日超過の請求。督促文の下書きつき）
    for inv, lease, unit, b in db.execute(
            select(Invoice, Lease, Unit, Building).join(Lease, Lease.id == Invoice.lease_id).join(Unit, Unit.id == Lease.unit_id)
            .join(Building, Building.id == Unit.building_id)
            .where(Invoice.status.in_(("open", "partially_paid")), Invoice.due_on < today)).all():
        days = (today - inv.due_on).days
        remaining = int(inv.total_yen - inv.paid_yen)
        items.append({"key": f"dun:{inv.id}", "kind": "dunning", "priority": min(88, 50 + days),
                      "title": f"{lease.tenant_name} の請求 {remaining:,}円 が {days} 日超過", "detail": f"{b.name} {unit.unit_no} ・ {inv.invoice_no}",
                      "reasons": [f"期日 {inv.due_on.isoformat()}"],
                      "action": {"type": "dunning", "label": "督促文の下書き", "invoice_no": inv.invoice_no,
                                 "text": _dunning_text(lease.tenant_name, inv.invoice_no, inv.billing_month.strftime("%Y年%m月"), remaining, inv.due_on)}})

    items = [i for i in items if i["key"] not in skip]
    items.sort(key=lambda i: -i["priority"])
    for i in items:
        i["kind_label"] = KIND_LABEL[i["kind"]]
        i["urgency"] = "now" if i["priority"] >= 85 else "today" if i["priority"] >= 65 else "week"
    counts = {k: sum(1 for i in items if i["kind"] == k) for k in KIND_LABEL}
    ai_ready = sum(1 for i in items if i["action"]["type"] in ("reply", "allocate", "reprice", "dunning", "sync"))
    return {"today": today.isoformat(), "items": items, "counts": counts, "dismissed_today": len(skip), "ai_ready": ai_ready,
            "dismiss_reasons": DISMISS_REASONS}
