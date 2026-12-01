"""集客分析とリードスコア（マーケティング）。

- 流入元（ポータル・Web・電話など）ごとのファネル：反響 → 連絡 → 内見 → 申込 → 成約 と、各段の到達率
- 初回連絡までの時間帯ごとの内見到達率（反響対応の速さが成果にどう効くか）
- 進行中の案件のリードスコア（0〜100）。重み付けの規則は公開し、理由を必ず添える（ブラックボックスにしない）

PoC の過去案件は架空データ。実データが十分に貯まったら、規則を学習モデル（ロジスティック回帰など）に置き換え、
交差検証で効果を確かめてから使う。
"""
from __future__ import annotations

import statistics
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Customer, Deal, Inquiry, Listing
from app.services.crm import STAGE_ORDER

SOURCE_LABEL = {"suumo": "SUUMO", "homes": "LIFULL HOME'S", "athome": "at home", "web": "自社サイト", "phone": "電話", "line": "LINE"}
BUCKETS = [("15分以内", 0, 15), ("15〜60分", 15, 60), ("1〜24時間", 60, 1440), ("24時間超", 1440, 10**9)]
STAGE_POINTS = {"new": 10, "contacted": 15, "viewing": 30, "applying": 40}


def _rows(db: Session):
    return db.execute(select(Deal, Inquiry.source).join(Inquiry, Inquiry.deal_id == Deal.id)).all()


def _response_minutes(d: Deal) -> float | None:
    if d.first_contacted_at is None:
        return None
    return max(0.0, (d.first_contacted_at - d.received_at).total_seconds() / 60)


def channel_stats(db: Session) -> list[dict]:
    by: dict[str, list[Deal]] = {}
    for d, src in _rows(db):
        by.setdefault(src, []).append(d)
    out = []
    for src, ds in by.items():
        n = len(ds)
        reached = lambda stage: sum(1 for d in ds if STAGE_ORDER.get(d.reached_stage, 0) >= STAGE_ORDER[stage])  # noqa: E731
        resp = [m for m in (_response_minutes(d) for d in ds) if m is not None]
        out.append({
            "source": src, "label": SOURCE_LABEL.get(src, src), "inquiries": n,
            "contacted": reached("contacted"), "viewing": reached("viewing"), "applying": reached("applying"), "won": reached("won"),
            "viewing_rate": round(reached("viewing") / n, 4) if n else 0.0, "win_rate": round(reached("won") / n, 4) if n else 0.0,
            "median_response_min": round(statistics.median(resp)) if resp else None,
        })
    return sorted(out, key=lambda r: (-r["won"], -r["inquiries"]))


def response_buckets(db: Session) -> list[dict]:
    out = []
    deals = [d for d, _ in _rows(db)]
    for label, lo, hi in BUCKETS:
        ds = [d for d in deals if (m := _response_minutes(d)) is not None and lo <= m < hi]
        v = sum(1 for d in ds if STAGE_ORDER.get(d.reached_stage, 0) >= STAGE_ORDER["viewing"])
        out.append({"bucket": label, "deals": len(ds), "viewing_rate": round(v / len(ds), 4) if ds else None})
    return out


def lead_scores(db: Session, today: date | None = None) -> list[dict]:
    """進行中の案件を「今日、誰に先に連絡すべきか」の順に並べる。"""
    today = today or date.today()
    now = datetime.now(timezone.utc)
    win_rate = {c["source"]: c["win_rate"] for c in channel_stats(db)}
    best = max(win_rate.values(), default=0) or 1
    out = []
    rows = db.execute(select(Deal, Inquiry.source, Customer, Listing).join(Inquiry, Inquiry.deal_id == Deal.id)
                      .join(Customer, Customer.id == Deal.customer_id).outerjoin(Listing, Listing.id == Deal.listing_id)
                      .where(Deal.stage.in_(tuple(STAGE_POINTS)))).all()
    for d, src, c, l in rows:
        score, reasons = STAGE_POINTS[d.stage], [f"段階（{d.stage}）+{STAGE_POINTS[d.stage]}"]
        age_days = (now - d.received_at).days
        if age_days <= 3:
            score += 15; reasons.append("3 日以内の反響 +15")
        elif age_days <= 7:
            score += 8; reasons.append("1 週間以内の反響 +8")
        m = _response_minutes(d)
        if m is not None and m <= 15:
            score += 10; reasons.append("15 分以内に初回連絡済み +10")
        elif d.stage == "new" and age_days == 0:
            score += 10; reasons.append("本日の未対応反響（今すぐ連絡） +10")
        ch = round(25 * win_rate.get(src, 0) / best)
        if ch:
            score += ch; reasons.append(f"成約率の高い流入元（{SOURCE_LABEL.get(src, src)}） +{ch}")
        if d.next_contact_on and d.next_contact_on < today:
            score -= 10; reasons.append("次回連絡日を過ぎている −10")
        out.append({"deal_id": str(d.id), "customer": c.name, "stage": d.stage, "source": SOURCE_LABEL.get(src, src),
                    "listing_no": l.listing_no if l else None, "score": max(0, min(100, score)), "reasons": reasons,
                    "next_contact_on": d.next_contact_on.isoformat() if d.next_contact_on else None})
    return sorted(out, key=lambda r: -r["score"])


def weekly_trend(db: Session, weeks: int = 8) -> list[dict]:
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=today.weekday() + 7 * (weeks - 1))
    buckets = {start + timedelta(weeks=i): {} for i in range(weeks)}
    for d, src in _rows(db):
        day = d.received_at.date()
        if day < start:
            continue
        wk = day - timedelta(days=day.weekday())
        if wk in buckets:
            buckets[wk][src] = buckets[wk].get(src, 0) + 1
    return [{"week": wk.isoformat(), **counts} for wk, counts in buckets.items()]
