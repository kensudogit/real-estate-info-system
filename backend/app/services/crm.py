"""反響の取り込みと追客。名寄せは候補を出すだけで、統合は人が確定する。"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.common import ApiError, audit
from app.domain.rules import DEAL_LABELS, DEAL_TRANSITIONS, InvalidTransition, assert_transition, norm_email, norm_phone
from app.models import Customer, Deal, Inquiry, Listing


STAGE_ORDER = {"new": 0, "contacted": 1, "viewing": 2, "applying": 3, "won": 4}


def intake(db: Session, *, source: str, message_id: str | None, name: str, kana: str | None, phone: str | None,
           email: str | None, listing_no: str | None, assignee: str) -> tuple[Deal, bool]:
    """反響を 1 件取り込む。同じ Message-ID は二重に取り込まない。戻り値の bool は新規かどうか。"""
    if message_id:
        existing = db.execute(select(Inquiry).where(Inquiry.source_message_id == message_id)).scalar_one_or_none()
        if existing:
            return db.get(Deal, existing.deal_id), False
    listing = None
    if listing_no:
        listing = db.execute(select(Listing).where(Listing.listing_no == listing_no)).scalar_one_or_none()
    c = Customer(name=name.strip(), name_kana=(kana or "").strip() or None, phone_norm=norm_phone(phone), email_norm=norm_email(email))
    db.add(c)
    db.flush()
    deal = Deal(customer_id=c.id, listing_id=listing.id if listing else None, stage="new", assignee=assignee,
                next_contact_on=date.today())
    db.add(deal)
    db.flush()
    db.add(Inquiry(deal_id=deal.id, source=source, source_message_id=message_id))
    audit(db, "intake", "inquiry.received", str(deal.id), {"source": source})
    return deal, True


def duplicates(db: Session) -> list[list[Customer]]:
    """電話番号・メールが同じ顧客のまとまり（統合候補）。"""
    groups = []
    for col in (Customer.phone_norm, Customer.email_norm):
        keys = db.execute(select(col).where(col.is_not(None), Customer.merged_into.is_(None)).group_by(col)
                          .having(func.count() > 1)).scalars().all()
        for k in keys:
            groups.append(db.execute(select(Customer).where(col == k, Customer.merged_into.is_(None))
                                     .order_by(Customer.created_at)).scalars().all())
    seen, out = set(), []
    for g in groups:
        key = tuple(sorted(str(c.id) for c in g))
        if key not in seen:
            seen.add(key)
            out.append(g)
    return out


def merge(db: Session, keep_id: uuid.UUID, merge_ids: list[uuid.UUID], actor: str) -> None:
    keep = db.get(Customer, keep_id)
    if keep is None or keep.merged_into is not None:
        raise ApiError(404, "NOT_FOUND", "残す顧客が見つかりません")
    for mid in merge_ids:
        if mid == keep_id:
            continue
        c = db.get(Customer, mid)
        if c is None or c.merged_into is not None:
            raise ApiError(409, "INVALID_STATE", "統合できない顧客が含まれています")
        c.merged_into = keep.id
        db.execute(update(Deal).where(Deal.customer_id == c.id).values(customer_id=keep.id))
    audit(db, actor, "customer.merged", str(keep.id), {"merged": len(merge_ids)})


def move_deal(db: Session, deal: Deal, dst: str, version: int, actor: str, lost_reason: str | None = None,
              next_contact_on: date | None = None) -> Deal:
    if deal.version != version:
        raise ApiError(409, "VERSION_MISMATCH", "他の人が先に更新しました。画面を再読み込みしてください")
    if dst != deal.stage:
        try:
            assert_transition(DEAL_TRANSITIONS, DEAL_LABELS, deal.stage, dst)
        except InvalidTransition as e:
            raise ApiError(409, "INVALID_TRANSITION", str(e)) from e
        if dst == "lost" and not (lost_reason or "").strip():
            raise ApiError(422, "VALIDATION_ERROR", "失注の理由を選んでください")
        if dst == "contacted" and deal.first_contacted_at is None:
            deal.first_contacted_at = datetime.now(timezone.utc)
        deal.stage = dst
        deal.lost_reason = lost_reason if dst == "lost" else None
        if STAGE_ORDER.get(dst, 0) > STAGE_ORDER.get(deal.reached_stage, 0):
            deal.reached_stage = dst
        deal.closed_at = datetime.now(timezone.utc) if dst in ("won", "lost") else None
    if next_contact_on is not None:
        deal.next_contact_on = next_contact_on
    deal.version += 1
    audit(db, actor, "deal.moved", str(deal.id), {"to": dst})
    return deal


def uncontacted(db: Session, minutes: int = 30) -> int:
    from datetime import timedelta

    cutoff = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    return db.execute(select(func.count()).select_from(Deal).where(Deal.stage == "new", Deal.received_at < cutoff)).scalar()


def search_customers(db: Session, q: str) -> list[Customer]:
    like = f"%{q}%"
    return db.execute(select(Customer).where(Customer.merged_into.is_(None),
                                             or_(Customer.name.ilike(like), Customer.name_kana.ilike(like))).limit(8)).scalars().all()
