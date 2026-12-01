"""AI 反響対応: 最初の返信メールの下書きと、条件の近い募集中物件のおすすめ。

- おすすめは k 近傍法（面積・駅徒歩・築年数・階数を賃料モデルの標準偏差でそろえ、賃料差・駅・間取りも加味）
- 下書きは表示規約チェック（ad_rules）を通し、データにない金額や根拠のない用語を知らせる
- 下書きを作るだけで、送信はしない（送るかどうか・文面は担当者が決める）
"""
from __future__ import annotations

import math
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.llm import CopyGenerator, GenerationError
from app.common import ApiError, audit
from app.domain import ad_rules
from app.models import Building, Customer, Deal, Inquiry, Listing, Unit, User
from app.services import pricing
from app.services.ai_copy import facts_for

# 返信メールには不要な指摘（広告ではないため）
SKIP_CODES = {"MISSING_TRANSACTION_TYPE", "MISSING_PRICE"}
MIN_MATCH = 20  # これ未満の近さの物件はおすすめに出さない


def similar_listings(db: Session, base: Listing | None, today: date, k: int = 3) -> list[dict]:
    if base is None or base.kind != "rent" or not base.rent_yen:
        return []
    model = pricing.load_model(db)
    s0 = pricing.listing_sample(db, base, today)
    rows = db.execute(select(Listing, Unit, Building).join(Unit, Unit.id == Listing.unit_id).join(Building, Building.id == Unit.building_id)
                      .where(Listing.kind == "rent", Listing.status == "open", Listing.id != base.id)).all()
    scale = max(model.resid_std, 5000.0)
    out = []
    for l, u, b in rows:
        s = pricing.listing_sample(db, l, today)
        d = sum(((getattr(s, f) - getattr(s0, f)) / model.stds[f]) ** 2 for f in pricing.NUMERIC)
        d += ((l.rent_yen - base.rent_yen) / scale) ** 2
        d += (0 if s.station == s0.station else 1.5) + (0 if s.ldk == s0.ldk else 1.0)
        why = []
        if s.station == s0.station:
            why.append("同じ駅")
        if u.layout and s.ldk == s0.ldk:
            why.append("近い間取り")
        diff = l.rent_yen - base.rent_yen
        why.append("賃料が同じ" if diff == 0 else f"賃料 {diff:+,}円")
        if abs(s.area_sqm - s0.area_sqm) <= 5:
            why.append("広さが近い")
        out.append({"listing_id": str(l.id), "listing_no": l.listing_no, "property": f"{b.name} {u.unit_no}", "layout": u.layout,
                    "area_sqm": float(u.area_sqm), "walk_minutes": int(s.walk_minutes), "station": s.station, "rent_yen": l.rent_yen,
                    "match": round(100 * math.exp(-d / 6)), "reasons": why})
    out.sort(key=lambda r: -r["match"])
    return [r for r in out if r["match"] >= MIN_MATCH][:k]  # 条件の遠い物件はすすめない


def draft(db: Session, deal: Deal, gen: CopyGenerator, actor: str) -> dict:
    customer = db.get(Customer, deal.customer_id)
    listing = db.get(Listing, deal.listing_id) if deal.listing_id else None
    inq = db.execute(select(Inquiry).where(Inquiry.deal_id == deal.id).order_by(Inquiry.received_at.desc()).limit(1)).scalar_one_or_none()
    staff = db.execute(select(User).where(User.login == (deal.assignee or actor))).scalar_one_or_none()
    today = date.today()
    facts = facts_for(db, listing, today) if listing else None
    recs = similar_listings(db, listing, today)
    ctx = {"customer_name": customer.name, "source": inq.source if inq else None, "stage": deal.stage,
           "staff_name": staff.display_name if staff else actor, "listing": facts, "listing_status": listing.status if listing else None,
           "recommendations": [{k: r[k] for k in ("property", "layout", "rent_yen")} for r in recs]}
    try:
        out = gen.generate_reply(ctx)
    except GenerationError as e:
        raise ApiError(503 if e.retryable else 422, "GENERATION_FAILED", str(e)) from e
    # 検査用の事実: 問い合わせ物件の値に、おすすめ物件の賃料も「書いてよい金額」として加える
    check_facts = dict(facts or {})
    for i, r in enumerate(recs):
        check_facts[f"rec{i}_rent_yen"] = r["rent_yen"]
    issues = [i for i in ad_rules.check(out["subject"] + "\n" + out["body"], check_facts) if i["code"] not in SKIP_CODES]
    audit(db, actor, "ai_reply.drafted", listing.listing_no if listing else None,
          {"deal_id": str(deal.id), "generator": out.get("model", gen.name), "issues": len(issues), "recommendations": len(recs)})
    return {"subject": out["subject"].strip(), "body": out["body"].strip(), "issues": issues, "blocking": ad_rules.has_blocking(issues),
            "generator": out.get("model", gen.name), "recommendations": recs, "customer": customer.name,
            "note": "下書きです。自動では送信しません。内容を確認してからメールソフトで送ってください"}
