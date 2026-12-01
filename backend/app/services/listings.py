"""募集の状態遷移とポータル同期（成約・申込で全ポータルから自動で取り下げる）。"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.adapters.portal import PortalClient, PortalError
from app.common import ApiError, audit
from app.config import get_settings
from app.domain.rules import (
    LISTING_LABELS, LISTING_TRANSITIONS, PUBLISHED_STATUSES, InvalidTransition, assert_transition, walk_minutes,
)
from app.models import PORTALS, Building, FakePortalItem, Job, Listing, ListingEvent, PortalPosting, Unit


def payload_for(db: Session, listing: Listing) -> dict:
    from app.models import ListingCopy

    unit = db.get(Unit, listing.unit_id)
    b = db.get(Building, unit.building_id)
    copy = db.execute(select(ListingCopy).where(ListingCopy.listing_id == listing.id, ListingCopy.status == "approved")).scalar_one_or_none()
    return {
        "copy": {"title": copy.title, "catch_copy": copy.catch_copy, "body": copy.body} if copy else None,  # 承認済みの紹介文だけ
        "listing_no": listing.listing_no, "kind": listing.kind, "building": b.name, "unit": unit.unit_no,
        "layout": unit.layout, "area_sqm": float(unit.area_sqm), "rent_yen": listing.rent_yen, "price_yen": listing.price_yen,
        "common_fee_yen": listing.common_fee_yen, "deposit_yen": listing.deposit_yen, "key_money_yen": listing.key_money_yen,
        "station": b.nearest_station, "walk_minutes": walk_minutes(b.station_road_m), "transaction_type": listing.transaction_type,
    }


def request_sync(db: Session, listing: Listing, force: bool = False) -> int:
    """全ポータルの掲載状態を、募集の状態に合わせるよう要求する。内容が同じなら再送しない。"""
    desired = "published" if listing.status in PUBLISHED_STATUSES else "withdrawn"
    p = payload_for(db, listing)
    h = hashlib.sha256(json.dumps(p, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    n = 0
    for portal in PORTALS:
        post = db.execute(select(PortalPosting).where(PortalPosting.listing_id == listing.id, PortalPosting.portal == portal)
                          ).scalar_one_or_none()
        if post is None:
            if desired == "withdrawn":
                continue  # 一度も載せていないものは取り下げ不要
            post = PortalPosting(listing_id=listing.id, portal=portal, desired_state=desired)
            db.add(post)
            db.flush()
        elif not force and post.desired_state == desired and post.actual_state == desired and (desired == "withdrawn" or post.payload_hash == h):
            continue
        post.desired_state = desired
        post.payload_hash = h if desired == "published" else post.payload_hash
        post.requested_at = datetime.now(timezone.utc)
        post.attempts = 0
        post.last_error = None
        db.add(Job(kind="portal_sync", ref=str(post.id)))
        n += 1
    return n


def transition(db: Session, listing: Listing, dst: str, version: int, actor: str) -> Listing:
    if listing.version != version:
        raise ApiError(409, "VERSION_MISMATCH", "他の人が先に更新しました。画面を再読み込みしてください")
    try:
        assert_transition(LISTING_TRANSITIONS, LISTING_LABELS, listing.status, dst)
    except InvalidTransition as e:
        raise ApiError(409, "INVALID_TRANSITION", str(e)) from e
    db.add(ListingEvent(listing_id=listing.id, from_status=listing.status, to_status=dst, actor=actor))
    listing.status = dst
    listing.version += 1
    db.flush()
    if dst == "contracted" and listing.kind == "rent" and listing.rent_yen:
        _feed_comparable(db, listing)
    jobs = request_sync(db, listing)
    audit(db, actor, "listing.transition", listing.listing_no, {"to": dst, "portal_jobs": jobs})
    return listing


def _feed_comparable(db: Session, listing: Listing) -> None:
    """自社の成約を賃料査定の学習データに加える（業務で蓄積されるデータでモデルが育つ）。"""
    from datetime import date

    from app.models import Comparable
    from app.services.pricing import listing_sample

    unit = db.get(Unit, listing.unit_id)
    b = db.get(Building, unit.building_id)
    s = listing_sample(db, listing, date.today())
    if not s.station:
        return
    db.add(Comparable(station=s.station, walk_minutes=int(s.walk_minutes), area_sqm=float(unit.area_sqm), layout=unit.layout or "1K",
                      age_years=int(s.age_years), floor=int(s.floor), structure=b.structure or "RC", rent_yen=listing.rent_yen,
                      contracted_on=date.today(), source="operations"))
    db.flush()


def update_terms(db: Session, listing: Listing, changes: dict, version: int, actor: str) -> Listing:
    if listing.version != version:
        raise ApiError(409, "VERSION_MISMATCH", "他の人が先に更新しました。画面を再読み込みしてください")
    diff = {}
    for k in ("rent_yen", "price_yen", "common_fee_yen", "deposit_yen", "key_money_yen"):
        if k in changes and changes[k] is not None:
            v = int(changes[k])
            if v < 0:
                raise ApiError(422, "VALIDATION_ERROR", "金額は 0 以上です")
            if getattr(listing, k) != v:
                diff[k] = {"before": getattr(listing, k), "after": v}
                setattr(listing, k, v)
    if diff:
        listing.version += 1
        db.add(ListingEvent(listing_id=listing.id, from_status=listing.status, to_status=listing.status, changes=diff, actor=actor))
        db.flush()
        request_sync(db, listing)
        audit(db, actor, "listing.terms_changed", listing.listing_no, {"fields": sorted(diff)})
    return listing


# ---------------------------------------------------------------- ワーカー
def run_portal_jobs(db: Session, portal: PortalClient, limit: int = 50) -> int:
    s = get_settings()
    jobs = db.execute(select(Job).where(Job.status == "pending", Job.kind == "portal_sync", Job.run_at <= datetime.now(timezone.utc))
                      .order_by(Job.id).limit(limit).with_for_update(skip_locked=True)).scalars().all()
    for job in jobs:
        post = db.get(PortalPosting, job.ref)
        listing = db.get(Listing, post.listing_id)
        try:
            with db.begin_nested():
                if post.desired_state == "published":
                    portal.publish(db, post.portal, listing.listing_no, payload_for(db, listing))
                else:
                    portal.withdraw(db, post.portal, listing.listing_no)
            post.actual_state, post.synced_at, post.last_error = post.desired_state, datetime.now(timezone.utc), None
            job.status = "done"
        except PortalError as e:
            job.attempts += 1
            post.attempts += 1
            post.last_error = str(e)[:200]
            if e.retryable and job.attempts < s.portal_retry_limit:
                job.run_at = datetime.now(timezone.utc) + timedelta(seconds=min(2 ** job.attempts, 300) * s.portal_backoff_scale)
            else:
                job.status, post.actual_state = "dead", "error"
                audit(db, "worker", "portal.sync_failed", listing.listing_no, {"portal": post.portal})
    db.commit()
    return len(jobs)


def stale_withdrawals(db: Session, older_than: timedelta = timedelta(minutes=10)) -> list[PortalPosting]:
    cutoff = datetime.now(timezone.utc) - older_than
    return db.execute(select(PortalPosting).where(PortalPosting.desired_state == "withdrawn", PortalPosting.actual_state != "withdrawn",
                                                  PortalPosting.requested_at < cutoff)).scalars().all()


def bait_ad_risks(db: Session) -> list[dict]:
    """ポータル側で掲載中なのに、自社では募集中でない物件（おとり広告のリスク）。"""
    rows = db.execute(select(FakePortalItem, Listing).join(Listing, Listing.listing_no == FakePortalItem.listing_no)
                      .where(FakePortalItem.published.is_(True), Listing.status.not_in(PUBLISHED_STATUSES))).all()
    return [{"portal": i.portal, "listing_no": l.listing_no, "status": l.status} for i, l in rows]
