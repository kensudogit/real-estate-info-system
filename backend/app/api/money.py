"""請求・入金消込・オーナー送金・オーナーポータル。"""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common import ApiError, Principal, audit, current_user, staff_only
from app.db import get_db
from app.demo import DEMO_BANK_CSV
from app.models import Allocation, BankTransaction, Building, Invoice, InvoiceLine, Lease, Owner, OwnerRemittance, Unit
from app.services import match, money

router = APIRouter(prefix="/api")


def _month(s: str | None) -> date:
    if not s:
        return date.today().replace(day=1)
    try:
        y, m = s.split("-")[:2]
        return date(int(y), int(m), 1)
    except ValueError:
        raise ApiError(422, "VALIDATION_ERROR", "month は YYYY-MM 形式です") from None


# ---------------------------------------------------------------- 請求
@router.post("/billing/run")
def billing_run(month: str | None = None, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    n = money.run_billing(db, _month(month), user.login)
    db.commit()
    return {"created": n}


@router.get("/invoices")
def invoices(month: str | None = None, status: str | None = None, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    q = (select(Invoice, Lease, Unit, Building).join(Lease, Lease.id == Invoice.lease_id).join(Unit, Unit.id == Lease.unit_id)
         .join(Building, Building.id == Unit.building_id).order_by(Invoice.billing_month.desc(), Invoice.invoice_no))
    if month:
        q = q.where(Invoice.billing_month == _month(month))
    if status:
        q = q.where(Invoice.status == status)
    rows = db.execute(q).all()
    lines_by_inv: dict = {}
    for ln in db.execute(select(InvoiceLine).where(InvoiceLine.invoice_id.in_([r[0].id for r in rows])).order_by(InvoiceLine.id)).scalars():
        lines_by_inv.setdefault(ln.invoice_id, []).append(ln)
    out = []
    for inv, lease, unit, b in rows:
        lines = lines_by_inv.get(inv.id, [])
        out.append({"id": str(inv.id), "invoice_no": inv.invoice_no, "lease_no": lease.lease_no, "tenant": lease.tenant_name,
                    "property": f"{b.name} {unit.unit_no}", "billing_month": inv.billing_month.isoformat()[:7],
                    "due_on": inv.due_on.isoformat(), "total_yen": inv.total_yen, "paid_yen": inv.paid_yen, "status": inv.status,
                    "overdue": inv.status in ("open", "partially_paid") and inv.due_on < date.today(),
                    "lines": [{"item": l.item, "amount_yen": l.amount_yen, "tax_category": l.tax_category, "tax_yen": l.tax_yen} for l in lines]})
    return {"items": out}


# ---------------------------------------------------------------- 入金明細・消込
@router.post("/bank/import")
async def bank_import(file: UploadFile = File(...), db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    res = money.import_bank_csv(db, await file.read(5_000_000))
    audit(db, user, "bank.imported", None, res)
    db.commit()
    return res


@router.post("/bank/import-demo")
def bank_import_demo(db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    res = money.import_bank_csv(db, DEMO_BANK_CSV.encode())
    audit(db, user, "bank.imported", None, {**res, "demo": True})
    db.commit()
    return res


@router.post("/reconcile/run")
def reconcile_run(db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    res = money.reconcile(db, user.login)
    db.commit()
    return res


@router.get("/bank/transactions")
def bank_transactions(db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    txns = db.execute(select(BankTransaction).order_by(BankTransaction.txn_date.desc(), BankTransaction.imported_at.desc())).scalars().all()
    allocs_by_t: dict = {}
    for a, inv in db.execute(select(Allocation, Invoice).join(Invoice, Invoice.id == Allocation.invoice_id)
                             .where(Allocation.bank_txn_id.in_([t.id for t in txns])).order_by(Allocation.id)).all():
        allocs_by_t.setdefault(a.bank_txn_id, []).append((a, inv))
    out = []
    for t in txns:
        allocs = allocs_by_t.get(t.id, [])
        out.append({"id": str(t.id), "txn_date": t.txn_date.isoformat(), "amount_yen": t.amount_yen, "payer_name": t.payer_name,
                    "status": t.status, "review_reason": t.review_reason,
                    "allocations": [{"id": a.id, "invoice_no": inv.invoice_no, "amount_yen": a.amount_yen, "method": a.method,
                                     "voided": a.voided_at is not None} for a, inv in allocs]})
    return {"items": out}


@router.get("/bank/transactions/{txn_id}/suggestions")
def suggestions(txn_id: uuid.UUID, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    t = db.get(BankTransaction, txn_id)
    if t is None:
        raise ApiError(404, "NOT_FOUND", "入金明細が見つかりません")
    return match.suggest(db, t)


class AllocateBody(BaseModel):
    invoice_id: uuid.UUID
    amount_yen: int


@router.post("/bank/transactions/{txn_id}/allocate")
def allocate(txn_id: uuid.UUID, body: AllocateBody, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    t = db.get(BankTransaction, txn_id)
    shown = match.suggest(db, t) if t is not None else None  # 消込前の候補（どれを選んだかを学習に使う）
    money.manual_allocate(db, txn_id, body.invoice_id, body.amount_yen, user.login)
    if t is not None:
        match.record_allocation(db, t, str(body.invoice_id), body.amount_yen, user.login, shown)
    db.commit()
    return {"ok": True}


@router.post("/allocations/{alloc_id}/void")
def void(alloc_id: int, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    money.void_allocation(db, alloc_id, user.login)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- オーナー送金
def _rem_out(r: OwnerRemittance, owner: Owner) -> dict:
    return {"id": str(r.id), "owner": owner.name, "month": r.month.isoformat()[:7], "income_yen": r.income_yen, "fee_yen": r.fee_yen,
            "remit_yen": r.remit_yen, "status": r.status, "approved_by": r.approved_by, "detail": r.detail,
            "fee_rate": owner.fee_rate_bp / 100}


@router.post("/remittances/run")
def remittance_run(month: str | None = None, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    n = money.run_remittances(db, _month(month), user.login)
    db.commit()
    return {"owners": n}


@router.get("/remittances")
def remittances(month: str | None = None, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    q = select(OwnerRemittance, Owner).join(Owner).order_by(OwnerRemittance.month.desc(), Owner.name)
    if month:
        q = q.where(OwnerRemittance.month == _month(month))
    return {"items": [_rem_out(r, o) for r, o in db.execute(q)]}


@router.post("/remittances/{rid}/approve")
def remittance_approve(rid: uuid.UUID, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    if user.role != "admin":
        raise ApiError(403, "FORBIDDEN", "送金の承認は管理者が行います")
    r = money.approve_remittance(db, rid, user.login)
    db.commit()
    return _rem_out(r, db.get(Owner, r.owner_id))


# ---------------------------------------------------------------- オーナーポータル（自分の物件・明細だけ）
@router.get("/owner/summary")
def owner_summary(db: Session = Depends(get_db), user: Principal = Depends(current_user)):
    if user.role != "owner" or user.owner_id is None:
        raise ApiError(403, "FORBIDDEN", "オーナーのみ利用できます")
    owner = db.get(Owner, user.owner_id)
    rems = db.execute(select(OwnerRemittance).where(OwnerRemittance.owner_id == owner.id, OwnerRemittance.status == "approved")
                      .order_by(OwnerRemittance.month.desc())).scalars().all()
    leases = db.execute(select(Lease, Unit, Building).join(Unit, Unit.id == Lease.unit_id).join(Building, Building.id == Unit.building_id)
                        .where(Lease.owner_id == owner.id).order_by(Building.name, Unit.unit_no)).all()
    audit(db, user, "owner.viewed_summary", str(owner.id))
    db.commit()
    return {"owner": owner.name, "fee_rate": owner.fee_rate_bp / 100,
            "remittances": [_rem_out(r, owner) for r in rems],
            "units": [{"property": f"{b.name} {u.unit_no}", "layout": u.layout, "status": l.status, "rent_yen": l.rent_yen,
                       "ends_on": l.ends_on.isoformat()} for l, u, b in leases]}


@router.get("/owner/remittances/{rid}")
def owner_remittance(rid: uuid.UUID, db: Session = Depends(get_db), user: Principal = Depends(current_user)):
    r = db.get(OwnerRemittance, rid)
    if r is None or (user.role == "owner" and r.owner_id != user.owner_id) or (user.role == "owner" and r.status != "approved"):
        raise ApiError(404, "NOT_FOUND", "明細が見つかりません")  # 他のオーナーの明細は存在も漏らさない
    if not user.is_staff and user.role != "owner":
        raise ApiError(403, "FORBIDDEN", "権限がありません")
    return _rem_out(r, db.get(Owner, r.owner_id))
