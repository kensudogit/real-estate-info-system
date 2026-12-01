"""AI 物件紹介文: 生成 → 表示規約チェック → 人が修正 → 承認 → ポータルへ反映。"""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.adapters.llm import CopyGenerator, GenerationError
from app.common import ApiError, audit
from app.domain import ad_rules
from app.models import Building, Listing, ListingCopy, Unit
from app.services import decisions
from app.services import listings as listing_svc
from app.services.pricing import listing_sample


def facts_for(db: Session, listing: Listing, today: date) -> dict:
    unit = db.get(Unit, listing.unit_id)
    b = db.get(Building, unit.building_id)
    s = listing_sample(db, listing, today)
    return {"listing_no": listing.listing_no, "kind": listing.kind, "building": b.name, "station": b.nearest_station,
            "walk_minutes": int(s.walk_minutes), "layout": unit.layout, "area_sqm": float(unit.area_sqm), "floor": unit.floor,
            "structure": b.structure, "age_years": int(s.age_years), "rent_yen": listing.rent_yen, "price_yen": listing.price_yen,
            "common_fee_yen": listing.common_fee_yen, "deposit_yen": listing.deposit_yen, "key_money_yen": listing.key_money_yen,
            "transaction_type": listing.transaction_type}


def _text(c: dict) -> str:
    return "\n".join([c["title"], c["catch_copy"], c["body"], *c.get("highlights", [])])


def generate(db: Session, listing: Listing, gen: CopyGenerator, actor: str) -> ListingCopy:
    facts = facts_for(db, listing, date.today())
    try:
        out = gen.generate(facts)
    except GenerationError as e:
        raise ApiError(503 if e.retryable else 422, "GENERATION_FAILED", str(e)) from e
    c = ListingCopy(listing_id=listing.id, generator=out.get("model", gen.name), title=out["title"].strip(),
                    catch_copy=out["catch_copy"].strip(), body=out["body"].strip(), highlights=[h.strip() for h in out["highlights"]][:6],
                    issues=ad_rules.check(_text(out), facts), status="draft",
                    original={k: out[k] for k in ("title", "catch_copy", "body", "highlights")})
    db.add(c)
    db.flush()
    audit(db, actor, "ai_copy.generated", listing.listing_no, {"generator": c.generator, "issues": len(c.issues)})
    return c


def edit(db: Session, c: ListingCopy, changes: dict, actor: str) -> ListingCopy:
    if c.status != "draft":
        raise ApiError(409, "INVALID_STATE", "承認済みの文は編集できません。新しく生成してください")
    for k in ("title", "catch_copy", "body"):
        if changes.get(k) is not None:
            setattr(c, k, changes[k].strip())
    if changes.get("highlights") is not None:
        c.highlights = [h.strip() for h in changes["highlights"] if h.strip()][:6]
    listing = db.get(Listing, c.listing_id)
    c.issues = ad_rules.check(_text({"title": c.title, "catch_copy": c.catch_copy, "body": c.body, "highlights": c.highlights}),
                              facts_for(db, listing, date.today()))
    c.edited_by = actor
    audit(db, actor, "ai_copy.edited", listing.listing_no, {"issues": len(c.issues)})
    return c


def approve(db: Session, c: ListingCopy, actor: str) -> ListingCopy:
    if c.status != "draft":
        raise ApiError(409, "INVALID_STATE", "下書きだけ承認できます")
    if ad_rules.has_blocking(c.issues):
        raise ApiError(409, "COMPLIANCE_BLOCKED", "表示規約上の問題（重大）が残っています。修正してから承認してください",
                       {"issues": [i for i in c.issues if i["severity"] == "high"]})
    db.execute(update(ListingCopy).where(ListingCopy.listing_id == c.listing_id, ListingCopy.status == "approved")
               .values(status="superseded"))
    c.status, c.approved_by = "approved", actor
    listing = db.get(Listing, c.listing_id)
    db.flush()
    # 判断データ: AI の文をどれだけ直して承認したか
    final = {"title": c.title, "catch_copy": c.catch_copy, "body": c.body, "highlights": c.highlights}
    ratio = decisions.edit_ratio(_text(c.original), _text(final)) if c.original else None
    decisions.record(db, kind="copy", ref=listing.listing_no, actor=actor, suggestion={"copy_id": str(c.id), "generator": c.generator},
                     final={"copy_id": str(c.id)}, ratio=ratio, outcome=decisions.outcome_for_text(ratio) if ratio is not None else "accepted")
    jobs = listing_svc.request_sync(db, listing)  # 承認した文を掲載中のポータルへ反映
    audit(db, actor, "ai_copy.approved", listing.listing_no, {"portal_jobs": jobs})
    return c


def approved_copy(db: Session, listing_id: uuid.UUID) -> ListingCopy | None:
    return db.execute(select(ListingCopy).where(ListingCopy.listing_id == listing_id, ListingCopy.status == "approved")).scalar_one_or_none()
