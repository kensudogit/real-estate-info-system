"""物件・掲載・反響/追客・媒介契約・ダッシュボード・監査。"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.adapters.portal import get_portal
from app.common import ApiError, Principal, admin_only, audit, current_user, staff_only
from app.db import get_db
from app.demo import DEMO_INQUIRIES
from app.domain.rules import DEAL_LABELS, LISTING_LABELS, walk_minutes
from app.models import (
    AuditLog, BankTransaction, BrokerageAgreement, Building, Customer, Deal, Inquiry, Invoice, Listing, PortalPosting, Store, Unit,
    User,
)
from app.services import brokerage, crm, listings

router = APIRouter(prefix="/api")


@router.get("/me")
def me(user: Principal = Depends(current_user)):
    return {"login": user.login, "display_name": user.display_name, "role": user.role,
            "owner_id": str(user.owner_id) if user.owner_id else None}


@router.get("/dev/users")
def dev_users(db: Session = Depends(get_db)):
    """開発用のユーザー切替（PoC のみ。本番は OIDC 等。OPEN）。"""
    return {"items": [{"login": u.login, "display_name": u.display_name, "role": u.role}
                      for u in db.execute(select(User).order_by(User.role, User.login)).scalars()]}


# ---------------------------------------------------------------- 物件
def _listing_out(db: Session, l: Listing, posts: list[PortalPosting]) -> dict:
    return {"id": str(l.id), "listing_no": l.listing_no, "kind": l.kind, "status": l.status, "status_label": LISTING_LABELS[l.status],
            "rent_yen": l.rent_yen, "price_yen": l.price_yen, "common_fee_yen": l.common_fee_yen, "deposit_yen": l.deposit_yen,
            "key_money_yen": l.key_money_yen, "version": l.version,
            "postings": [{"portal": p.portal, "desired": p.desired_state, "actual": p.actual_state, "error": p.last_error} for p in posts]}


@router.get("/properties")
def properties(q: str | None = None, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    """建物 → 部屋 → 募集の 3 層をまとめて返す。"""
    bq = select(Building).order_by(Building.building_no)
    if q:
        bq = bq.where(Building.name.ilike(f"%{q}%") | Building.address.ilike(f"%{q}%"))
    posts: dict[uuid.UUID, list[PortalPosting]] = {}
    for p in db.execute(select(PortalPosting).order_by(PortalPosting.portal)).scalars():
        posts.setdefault(p.listing_id, []).append(p)
    buildings = db.execute(bq).scalars().all()
    # 件数が増えても問い合わせ回数が変わらないよう、部屋と募集はまとめて取得する（N+1 を避ける）
    units_by_b: dict[uuid.UUID, list[Unit]] = {}
    for u in db.execute(select(Unit).where(Unit.building_id.in_([b.id for b in buildings])).order_by(Unit.unit_no)).scalars():
        units_by_b.setdefault(u.building_id, []).append(u)
    unit_ids = [u.id for us in units_by_b.values() for u in us]
    listings_by_u: dict[uuid.UUID, list[Listing]] = {}
    for l in db.execute(select(Listing).where(Listing.unit_id.in_(unit_ids)).order_by(Listing.created_at.desc())).scalars():
        listings_by_u.setdefault(l.unit_id, []).append(l)
    out = []
    for b in buildings:
        units = units_by_b.get(b.id, [])
        ulist = []
        for u in units:
            ls = listings_by_u.get(u.id, [])
            ulist.append({"id": str(u.id), "unit_no": u.unit_no, "floor": u.floor, "area_sqm": float(u.area_sqm), "layout": u.layout,
                          "listings": [_listing_out(db, l, posts.get(l.id, [])) for l in ls]})
        out.append({"id": str(b.id), "building_no": b.building_no, "name": b.name, "address": b.address, "structure": b.structure,
                    "built_ym": b.built_ym.isoformat()[:7] if b.built_ym else None, "station": b.nearest_station,
                    "station_road_m": b.station_road_m, "walk_minutes": walk_minutes(b.station_road_m), "units": ulist})
    return {"items": out}


class TransitionBody(BaseModel):
    status: str
    version: int


@router.post("/listings/{listing_id}/transition")
def listing_transition(listing_id: uuid.UUID, body: TransitionBody, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    l = db.get(Listing, listing_id, with_for_update=True)
    if l is None:
        raise ApiError(404, "NOT_FOUND", "募集が見つかりません")
    listings.transition(db, l, body.status, body.version, user.login)
    db.commit()
    return _listing_out(db, l, db.execute(select(PortalPosting).where(PortalPosting.listing_id == l.id)).scalars().all())


class TermsBody(BaseModel):
    version: int
    rent_yen: int | None = None
    price_yen: int | None = None
    common_fee_yen: int | None = None
    deposit_yen: int | None = None
    key_money_yen: int | None = None


@router.patch("/listings/{listing_id}")
def listing_terms(listing_id: uuid.UUID, body: TermsBody, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    l = db.get(Listing, listing_id, with_for_update=True)
    if l is None:
        raise ApiError(404, "NOT_FOUND", "募集が見つかりません")
    listings.update_terms(db, l, body.model_dump(exclude={"version"}), body.version, user.login)
    db.commit()
    return _listing_out(db, l, db.execute(select(PortalPosting).where(PortalPosting.listing_id == l.id)).scalars().all())


@router.post("/portal/sync")
def portal_sync(db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    """ワーカーを待たずにポータル同期ジョブを実行（デモ・運用の手動実行）。止まった取り下げは再要求する。"""
    for p in listings.stale_withdrawals(db, timedelta(0)):
        l = db.get(Listing, p.listing_id)
        listings.request_sync(db, l, force=True)
    db.commit()
    n = listings.run_portal_jobs(db, get_portal())
    audit(db, user, "portal.sync_manual", None, {"jobs": n})
    db.commit()
    return {"processed": n, "bait_ad_risks": listings.bait_ad_risks(db)}


# ---------------------------------------------------------------- 反響・追客
def _deal_out(d: Deal, c: Customer, l: Listing | None) -> dict:
    return {"id": str(d.id), "stage": d.stage, "stage_label": DEAL_LABELS[d.stage], "version": d.version, "assignee": d.assignee,
            "customer": {"id": str(c.id), "name": c.name, "kana": c.name_kana}, "listing_no": l.listing_no if l else None,
            "received_at": d.received_at.isoformat(), "first_contacted_at": d.first_contacted_at.isoformat() if d.first_contacted_at else None,
            "next_contact_on": d.next_contact_on.isoformat() if d.next_contact_on else None, "lost_reason": d.lost_reason}


@router.get("/deals")
def deals(db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    # 追客ボードには進行中の案件と、直近 14 日に終わった案件だけを出す（過去分は分析画面で見る）
    recent = datetime.now(timezone.utc) - timedelta(days=14)
    rows = db.execute(select(Deal, Customer, Listing).join(Customer, Customer.id == Deal.customer_id)
                      .outerjoin(Listing, Listing.id == Deal.listing_id)
                      .where(Deal.stage.not_in(("won", "lost")) | (Deal.closed_at.is_(None)) | (Deal.closed_at >= recent))
                      .order_by(Deal.received_at.desc())).all()
    return {"stages": [{"key": k, "label": v} for k, v in DEAL_LABELS.items()], "items": [_deal_out(d, c, l) for d, c, l in rows]}


class DealMove(BaseModel):
    stage: str
    version: int
    lost_reason: str | None = None
    next_contact_on: date | None = None


@router.patch("/deals/{deal_id}")
def deal_move(deal_id: uuid.UUID, body: DealMove, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    d = db.get(Deal, deal_id, with_for_update=True)
    if d is None:
        raise ApiError(404, "NOT_FOUND", "案件が見つかりません")
    crm.move_deal(db, d, body.stage, body.version, user.login, body.lost_reason, body.next_contact_on)
    db.commit()
    return _deal_out(d, db.get(Customer, d.customer_id), db.get(Listing, d.listing_id) if d.listing_id else None)


class InquiryBody(BaseModel):
    source: str = Field(min_length=1, max_length=30)
    message_id: str | None = None
    name: str = Field(min_length=1, max_length=100)
    kana: str | None = None
    phone: str | None = None
    email: str | None = None
    listing_no: str | None = None


@router.post("/inquiries")
def inquiry(body: InquiryBody, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    d, new = crm.intake(db, assignee=user.login, **body.model_dump())
    db.commit()
    return {"deal_id": str(d.id), "duplicate": not new}


@router.post("/inquiries/demo")
def inquiry_demo(db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    """ポータルの反響メールを取り込んだ想定の架空データ。"""
    res = [crm.intake(db, assignee="staff1", **x) for x in DEMO_INQUIRIES]
    db.commit()
    return {"created": sum(1 for _, new in res if new), "duplicates": sum(1 for _, new in res if not new)}


@router.get("/customers/duplicates")
def customer_duplicates(db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    return {"groups": [[{"id": str(c.id), "name": c.name, "kana": c.name_kana, "created_at": c.created_at.isoformat()} for c in g]
                       for g in crm.duplicates(db)]}


class MergeBody(BaseModel):
    keep_id: uuid.UUID
    merge_ids: list[uuid.UUID]


@router.post("/customers/merge")
def customer_merge(body: MergeBody, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    crm.merge(db, body.keep_id, body.merge_ids, user.login)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- 媒介契約
def _agreement_out(db: Session, a: BrokerageAgreement, today: date) -> dict:
    l = db.get(Listing, a.listing_id)
    return {"id": str(a.id), "listing_no": l.listing_no, "client_name": a.client_name, "kind": a.kind,
            "signed_on": a.signed_on.isoformat(), "expires_on": a.expires_on.isoformat(),
            "reins_due_on": a.reins_due_on.isoformat() if a.reins_due_on else None,
            "reins_registered_on": a.reins_registered_on.isoformat() if a.reins_registered_on else None,
            **brokerage.status_of(db, a, today)}


@router.get("/brokerage")
def brokerage_list(today: date | None = None, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    t = today or date.today()
    return {"today": t.isoformat(), "items": [_agreement_out(db, a, t) for a in
                                             db.execute(select(BrokerageAgreement).order_by(BrokerageAgreement.signed_on.desc())).scalars()]}


class AgreementBody(BaseModel):
    listing_no: str
    client_name: str = Field(min_length=1)
    kind: str = Field(pattern="^(general|exclusive|exclusive_dedicated)$")
    signed_on: date
    expires_on: date


@router.post("/brokerage", status_code=201)
def brokerage_create(body: AgreementBody, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    l = db.execute(select(Listing).where(Listing.listing_no == body.listing_no)).scalar_one_or_none()
    if l is None:
        raise ApiError(404, "NOT_FOUND", "募集が見つかりません")
    store = db.execute(select(Store)).scalars().first()
    a = brokerage.create(db, listing=l, store=store, client_name=body.client_name, kind=body.kind, signed_on=body.signed_on,
                         expires_on=body.expires_on, actor=user.login)
    db.commit()
    return _agreement_out(db, a, date.today())


class DateBody(BaseModel):
    on: date
    method: str = "email"


@router.post("/brokerage/{aid}/reins")
def brokerage_reins(aid: uuid.UUID, body: DateBody, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    a = db.get(BrokerageAgreement, aid)
    if a is None:
        raise ApiError(404, "NOT_FOUND", "媒介契約が見つかりません")
    brokerage.register_reins(db, a, body.on, user.login)
    db.commit()
    return _agreement_out(db, a, date.today())


@router.post("/brokerage/{aid}/reports")
def brokerage_report(aid: uuid.UUID, body: DateBody, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    a = db.get(BrokerageAgreement, aid)
    if a is None:
        raise ApiError(404, "NOT_FOUND", "媒介契約が見つかりません")
    brokerage.add_report(db, a, body.on, body.method, user.login)
    db.commit()
    return _agreement_out(db, a, date.today())


# ---------------------------------------------------------------- ダッシュボード・監査
@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    today = date.today()
    by_status = dict(db.execute(select(Listing.status, func.count()).group_by(Listing.status)).all())
    # 追客ファネル: 直近 30 日の反響が、それぞれどの段階まで進んだか（累積）
    since = datetime.now(timezone.utc) - timedelta(days=30)
    reached = [r for (r,) in db.execute(select(Deal.reached_stage).where(Deal.received_at >= since)).all()]
    order = crm.STAGE_ORDER
    by_stage = {k: sum(1 for r in reached if order.get(r, 0) >= order[k]) for k in order}
    by_stage["lost"] = db.execute(select(func.count()).select_from(Deal).where(Deal.received_at >= since, Deal.stage == "lost")).scalar()
    month = today.replace(day=1)
    billed, collected = db.execute(select(func.coalesce(func.sum(Invoice.total_yen), 0), func.coalesce(func.sum(Invoice.paid_yen), 0))
                                   .where(Invoice.billing_month == month, Invoice.status != "void")).one()
    billed, collected = int(billed), int(collected)
    overdue = db.execute(select(func.count()).select_from(Invoice).where(Invoice.status.in_(("open", "partially_paid")),
                                                                         Invoice.due_on < today)).scalar()
    agreements = [_agreement_out(db, a, today) for a in db.execute(select(BrokerageAgreement)).scalars()]
    alerts = [a for a in agreements if a["alerts"]]
    return {
        "today": today.isoformat(),
        "kpis": {
            "open_listings": by_status.get("open", 0),
            "uncontacted_30m": crm.uncontacted(db, 30),
            "bait_ad_risks": len(listings.bait_ad_risks(db)),
            "stale_withdrawals": len(listings.stale_withdrawals(db)),
            "review_payments": db.execute(select(func.count()).select_from(BankTransaction).where(BankTransaction.status == "review")).scalar(),
            "unmatched_payments": db.execute(select(func.count()).select_from(BankTransaction).where(BankTransaction.status == "unmatched")).scalar(),
            "overdue_invoices": overdue,
            "brokerage_alerts": len(alerts),
            "billed_yen": billed, "collected_yen": collected,
        },
        "listing_status": [{"key": k, "label": v, "count": by_status.get(k, 0)} for k, v in LISTING_LABELS.items()],
        "deal_stage": [{"key": k, "label": v, "count": by_stage.get(k, 0)} for k, v in DEAL_LABELS.items()],
        "bait_ad_risks": listings.bait_ad_risks(db),
        "brokerage_alerts": alerts,
    }


@router.get("/search")
def search(q: str, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    q = q.strip()
    if not q:
        return {"buildings": [], "customers": [], "listings": []}
    like = f"%{q}%"
    bs = db.execute(select(Building).where(Building.name.ilike(like) | Building.address.ilike(like)).limit(6)).scalars()
    ls = db.execute(select(Listing).where(Listing.listing_no.ilike(like)).limit(6)).scalars()
    return {"buildings": [{"id": str(b.id), "name": b.name, "no": b.building_no} for b in bs],
            "listings": [{"id": str(l.id), "listing_no": l.listing_no, "status": l.status} for l in ls],
            "customers": [{"id": str(c.id), "name": c.name} for c in crm.search_customers(db, q)]}


@router.get("/audit")
def audit_logs(limit: int = 200, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    rows = db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 1000))).scalars()
    return {"items": [{"id": a.id, "at": a.occurred_at.isoformat(), "actor": a.actor, "action": a.action, "target": a.target,
                       "detail": a.detail} for a in rows]}
