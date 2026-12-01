"""データ分析: AI 賃料査定と集客分析。"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.common import ApiError, Principal, audit, staff_only
from app.db import get_db
from app.models import Listing
from app.services import decisions, listings, marketing, pricing

router = APIRouter(prefix="/api/insights")


@router.get("/pricing")
def pricing_overview(db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    try:
        m = pricing.load_model(db)
    except ValueError as e:
        raise ApiError(409, "INSUFFICIENT_DATA", str(e)) from e
    return {"model": pricing.model_summary(m), "listings": pricing.price_listings(db, date.today()),
            "points": pricing.scatter_points(db)}


class EstimateBody(BaseModel):
    station: str
    walk_minutes: int = Field(ge=0, le=60)
    area_sqm: float = Field(gt=5, le=500)
    age_years: int = Field(ge=0, le=100)
    floor: int = Field(ge=1, le=80)
    structure: str = "RC"
    layout: str = "1K"


@router.post("/pricing/estimate")
def pricing_estimate(body: EstimateBody, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    m = pricing.load_model(db)
    if body.station not in m.stations:
        raise ApiError(422, "VALIDATION_ERROR", f"学習データにない駅です（対応: {'、'.join(m.stations)}）")
    s = pricing.Sample(body.station, body.walk_minutes, body.area_sqm, body.age_years, body.floor,
                       pricing.is_rc(body.structure), pricing.layout_is_ldk(body.layout))
    audit(db, user, "pricing.estimated", None, {"station": body.station})
    db.commit()
    return {**pricing.estimate(m, s), "model": pricing.model_summary(m)}


class ApplyPrice(BaseModel):
    version: int
    rent_yen: int = Field(gt=0, le=10_000_000)


@router.post("/pricing/{listing_id}/apply")
def pricing_apply(listing_id: str, body: ApplyPrice, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    """AI の相場推定をもとに賃料を見直す。推定どおりか、人が調整したかを判断データとして残す。"""
    import uuid

    l = db.get(Listing, uuid.UUID(listing_id), with_for_update=True)
    if l is None or l.kind != "rent":
        raise ApiError(404, "NOT_FOUND", "賃貸の募集が見つかりません")
    est = pricing.estimate(pricing.load_model(db), pricing.listing_sample(db, l, date.today()))
    before = l.rent_yen
    listings.update_terms(db, l, {"rent_yen": body.rent_yen}, body.version, user.login)
    outcome = "accepted" if body.rent_yen == est["estimate_yen"] else "modified"
    decisions.record(db, kind="price", ref=l.listing_no, actor=user.login, outcome=outcome,
                     suggestion={"estimate_yen": est["estimate_yen"], "low_yen": est["low_yen"], "high_yen": est["high_yen"], "before_yen": before},
                     final={"rent_yen": body.rent_yen})
    db.commit()
    return {"listing_no": l.listing_no, "rent_yen": l.rent_yen, "version": l.version, "estimate_yen": est["estimate_yen"], "outcome": outcome}


@router.get("/marketing")
def marketing_overview(db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    return {"channels": marketing.channel_stats(db), "response_buckets": marketing.response_buckets(db),
            "leads": marketing.lead_scores(db), "weekly": marketing.weekly_trend(db),
            "source_labels": marketing.SOURCE_LABEL,
            "note": "過去の案件は架空データです。実データでの検証前に施策の判断に使わないでください。"}
