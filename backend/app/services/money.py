"""請求・入金消込・オーナー送金。金額は整数（円）。確定したものは書き換えず、取消を記録する。"""
from __future__ import annotations

import calendar
import csv
import hashlib
import io
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.common import ApiError, audit
from app.config import get_settings
from app.domain.rules import norm_name, prorate
from app.models import Allocation, BankTransaction, Building, Invoice, InvoiceLine, Lease, Owner, OwnerRemittance, Unit


# ---------------------------------------------------------------- 請求（月次・冪等）
def _due_on(month: date, due_day: int) -> date:
    """前払い：対象月の前月の due_day（月末を超える日は月末）。"""
    prev = date(month.year - (month.month == 1), (month.month - 2) % 12 + 1, 1)
    return prev.replace(day=min(due_day, calendar.monthrange(prev.year, prev.month)[1]))


def run_billing(db: Session, month: date, actor: str) -> int:
    month = month.replace(day=1)
    dim = calendar.monthrange(month.year, month.month)[1]
    end = month.replace(day=dim)
    rounding = get_settings().proration_rounding
    created = 0
    leases = db.execute(select(Lease).where(Lease.status.in_(("signed", "active", "notice_given")), Lease.starts_on <= end)).scalars()
    for lease in leases:
        last_day = min(end, lease.move_out_on or lease.ends_on)
        first_day = max(month, lease.starts_on)
        if last_day < first_day:
            continue
        days = (last_day - first_day).days + 1
        lines = [("賃料", prorate(lease.rent_yen, days, dim, rounding), "non_taxable"),
                 ("共益費", prorate(lease.common_fee_yen, days, dim, rounding), "non_taxable"),
                 ("駐車場", prorate(lease.parking_yen, days, dim, rounding), "taxable_10")]
        lines = [x for x in lines if x[1] > 0]
        total = sum(a for _, a, _ in lines)
        row = db.execute(insert(Invoice).values(
            id=uuid.uuid4(), invoice_no=f"INV-{month:%Y%m}-{lease.lease_no}", lease_id=lease.id, billing_month=month, kind="monthly",
            due_on=_due_on(month, lease.due_day), total_yen=total, paid_yen=0, status="open",
        ).on_conflict_do_nothing(constraint="invoices_unique_monthly").returning(Invoice.id)).first()
        if row is None:
            continue  # 作成済み（何度流しても二重請求しない）
        for item, amount, tax in lines:
            db.add(InvoiceLine(invoice_id=row[0], item=item, amount_yen=amount, tax_category=tax,
                               tax_yen=amount * 10 // 110 if tax == "taxable_10" else 0))  # 税込金額から内税を計算
        created += 1
    audit(db, actor, "billing.run", f"{month:%Y-%m}", {"created": created})
    return created


def _refresh_invoice(db: Session, inv: Invoice) -> None:
    paid = db.execute(select(func.coalesce(func.sum(Allocation.amount_yen), 0)).where(
        Allocation.invoice_id == inv.id, Allocation.voided_at.is_(None))).scalar()
    inv.paid_yen = int(paid)
    inv.status = "paid" if paid >= inv.total_yen else "partially_paid" if paid > 0 else "open"


# ---------------------------------------------------------------- 銀行明細の取込（冪等）
def import_bank_csv(db: Session, data: bytes, account: str = "main") -> dict:
    text = None
    for enc in ("utf-8-sig", "cp932"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ApiError(422, "CSV_ERROR", "CSV の文字コードを判定できません（UTF-8 か Shift_JIS）")
    reader = csv.DictReader(io.StringIO(text))
    need = {"txn_date", "amount_yen", "payer_name"}
    if not need <= set(reader.fieldnames or []):
        raise ApiError(422, "CSV_ERROR", "列 txn_date, amount_yen, payer_name が必要です（ref は任意）")
    new = dup = 0
    for i, r in enumerate(reader, start=2):
        try:
            amount = int(str(r["amount_yen"]).replace(",", "").strip())
            d = date.fromisoformat(r["txn_date"].strip())
        except ValueError:
            raise ApiError(422, "CSV_ERROR", f"{i} 行目の日付か金額が不正です") from None
        key = hashlib.sha256(f"{account}|{d}|{amount}|{r['payer_name'].strip()}|{(r.get('ref') or '').strip()}".encode()).hexdigest()[:24]
        row = db.execute(insert(BankTransaction).values(
            id=uuid.uuid4(), unique_key=key, txn_date=d, amount_yen=amount, payer_name=r["payer_name"].strip(),
            payer_name_norm=norm_name(r["payer_name"]), status="unmatched",
        ).on_conflict_do_nothing(index_elements=["unique_key"]).returning(BankTransaction.id)).first()
        if row:
            new += 1
        else:
            dup += 1
    return {"imported": new, "duplicates": dup}


# ---------------------------------------------------------------- 消込
def reconcile(db: Session, actor: str) -> dict:
    counts = {"matched": 0, "review": 0}
    txns = db.execute(select(BankTransaction).where(BankTransaction.status == "unmatched").order_by(BankTransaction.txn_date)
                      .with_for_update(skip_locked=True)).scalars().all()
    # 未払いの請求は 1 回だけ読み、振込名義（正規化済み）ごとに引けるようにする（明細ごとに問い合わせない）
    by_payer: dict[str, list[tuple[Invoice, Lease]]] = {}
    for inv, lease in db.execute(
        select(Invoice, Lease).join(Lease, Lease.id == Invoice.lease_id)
        .where(Invoice.status.in_(("open", "partially_paid"))).order_by(Invoice.due_on, Invoice.invoice_no)
    ).all():
        by_payer.setdefault(norm_name(lease.payer_name_kana), []).append((inv, lease))
    for t in txns:
        same = [(inv, lease) for inv, lease in by_payer.get(t.payer_name_norm, []) if inv.status in ("open", "partially_paid")]
        exact = [inv for inv, _ in same if inv.total_yen - inv.paid_yen == t.amount_yen]
        chosen: list[tuple[Invoice, int]] = []
        if len(exact) == 1:
            chosen = [(exact[0], t.amount_yen)]
        elif same and len({lease.id for _, lease in same}) == 1:
            remaining = t.amount_yen
            for inv, _ in same:  # 古い請求から順に充当（まとめ払い）
                need = inv.total_yen - inv.paid_yen
                if remaining >= need:
                    chosen.append((inv, need))
                    remaining -= need
            if remaining != 0:
                chosen = []
        if chosen:
            for inv, amount in chosen:
                db.add(Allocation(bank_txn_id=t.id, invoice_id=inv.id, amount_yen=amount, method="auto", actor="auto"))
                db.flush()
                _refresh_invoice(db, inv)
            t.status, t.review_reason = "matched", None
            counts["matched"] += 1
        else:
            t.status = "review"
            if not same:
                t.review_reason = "名義が一致する請求がありません"
            elif len({lease.id for _, lease in same}) > 1:
                t.review_reason = "同じ名義の契約が複数あります"
            else:
                diff = t.amount_yen - (same[0][0].total_yen - same[0][0].paid_yen)
                t.review_reason = f"金額の過不足 {diff:+,} 円"
            counts["review"] += 1
    audit(db, actor, "reconcile.run", None, counts)
    return counts


def manual_allocate(db: Session, txn_id: uuid.UUID, invoice_id: uuid.UUID, amount: int, actor: str) -> Allocation:
    t = db.get(BankTransaction, txn_id, with_for_update=True)
    inv = db.get(Invoice, invoice_id, with_for_update=True)
    if t is None or inv is None:
        raise ApiError(404, "NOT_FOUND", "入金明細または請求が見つかりません")
    if inv.status == "void":
        raise ApiError(409, "INVALID_STATE", "取消済みの請求です")
    used = db.execute(select(func.coalesce(func.sum(Allocation.amount_yen), 0)).where(
        Allocation.bank_txn_id == t.id, Allocation.voided_at.is_(None))).scalar()
    if amount <= 0 or amount > t.amount_yen - used:
        raise ApiError(422, "VALIDATION_ERROR", f"消込できる金額は {t.amount_yen - used:,} 円までです")
    if amount > inv.total_yen - inv.paid_yen:
        raise ApiError(422, "VALIDATION_ERROR", f"請求の残額は {inv.total_yen - inv.paid_yen:,} 円です")
    a = Allocation(bank_txn_id=t.id, invoice_id=inv.id, amount_yen=amount, method="manual", actor=actor)
    db.add(a)
    db.flush()
    _refresh_invoice(db, inv)
    if used + amount == t.amount_yen:
        t.status, t.review_reason = "matched", None
    audit(db, actor, "allocation.manual", inv.invoice_no, {"amount": amount})
    return a


def void_allocation(db: Session, alloc_id: int, actor: str) -> None:
    a = db.get(Allocation, alloc_id, with_for_update=True)
    if a is None or a.voided_at is not None:
        raise ApiError(404, "NOT_FOUND", "取り消せる消込が見つかりません")
    inv = db.get(Invoice, a.invoice_id)
    if _approved_month_for(db, inv):
        raise ApiError(409, "INVALID_STATE", "承認済みのオーナー送金に含まれる入金です。翌月の調整で訂正してください")
    a.voided_at = datetime.now(timezone.utc)
    db.flush()
    _refresh_invoice(db, inv)
    t = db.get(BankTransaction, a.bank_txn_id)
    t.status, t.review_reason = "review", "消込を取り消しました"
    audit(db, actor, "allocation.voided", inv.invoice_no, {"amount": a.amount_yen})


def _approved_month_for(db: Session, inv: Invoice) -> bool:
    lease = db.get(Lease, inv.lease_id)
    return db.execute(select(OwnerRemittance).where(OwnerRemittance.owner_id == lease.owner_id, OwnerRemittance.month == inv.billing_month,
                                                    OwnerRemittance.status == "approved")).first() is not None


# ---------------------------------------------------------------- オーナー送金
def run_remittances(db: Session, month: date, actor: str) -> int:
    month = month.replace(day=1)
    n = 0
    for owner in db.execute(select(Owner)).scalars():
        existing = db.execute(select(OwnerRemittance).where(OwnerRemittance.owner_id == owner.id, OwnerRemittance.month == month)
                              ).scalar_one_or_none()
        if existing and existing.status == "approved":
            continue  # 承認済みは書き換えない
        rows = db.execute(
            select(Invoice.invoice_no, Building.name, Unit.unit_no, func.sum(Allocation.amount_yen))
            .join(Allocation, Allocation.invoice_id == Invoice.id).join(Lease, Lease.id == Invoice.lease_id)
            .join(Unit, Unit.id == Lease.unit_id).join(Building, Building.id == Unit.building_id)
            .where(Lease.owner_id == owner.id, Invoice.billing_month == month, Allocation.voided_at.is_(None))
            .group_by(Invoice.invoice_no, Building.name, Unit.unit_no).order_by(Invoice.invoice_no)
        ).all()
        income = sum(int(r[3]) for r in rows)  # SUM(bigint) は numeric（Decimal）で返るので整数にする
        fee = income * owner.fee_rate_bp // 10000
        detail = [{"invoice_no": r[0], "building": r[1], "unit": r[2], "amount_yen": int(r[3])} for r in rows]
        if existing:
            existing.income_yen, existing.fee_yen, existing.remit_yen, existing.detail = income, fee, income - fee, detail
        else:
            db.add(OwnerRemittance(owner_id=owner.id, month=month, income_yen=income, fee_yen=fee, remit_yen=income - fee, detail=detail))
        n += 1
    audit(db, actor, "remittance.run", f"{month:%Y-%m}", {"owners": n})
    return n


def approve_remittance(db: Session, rid: uuid.UUID, actor: str) -> OwnerRemittance:
    r = db.get(OwnerRemittance, rid, with_for_update=True)
    if r is None:
        raise ApiError(404, "NOT_FOUND", "送金データが見つかりません")
    if r.status == "approved":
        raise ApiError(409, "INVALID_STATE", "承認済みです")
    r.status, r.approved_by = "approved", actor
    audit(db, actor, "remittance.approved", str(r.id), {"month": f"{r.month:%Y-%m}"})
    return r
