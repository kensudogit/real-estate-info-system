"""AI 消込候補: 自動消込できなかった入金（要確認）に、当てはまりそうな請求を点数付きで提案する。

点数 = 名義の近さ（文字 2-gram の Jaccard 係数）× 0.55 + 金額の近さ × 0.35 + 期日の近さ × 0.10
- 名義はカナ・全半角・法人格（株式会社・カ）など）をそろえてから比べる（家族名義・旧姓・表記ゆれを拾う）
- 金額は「請求の残額」と「入金のうち未消込の額」を比べる。同じ契約の未払い合計（まとめ払い）とも比べる
理由を必ず添え、消し込むかどうかは人が決める（自動では消し込まない）。
"""
from __future__ import annotations

import math
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.rules import norm_name
from app.models import Allocation, BankTransaction, Invoice, Lease, Unit, Building

W_NAME, W_AMOUNT, W_DATE = 0.55, 0.35, 0.10


def _grams(s: str) -> set[str]:
    return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) > 1 else {s}


def name_similarity(a: str, b: str) -> float:
    a, b = norm_name(a), norm_name(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ga, gb = _grams(a), _grams(b)
    return len(ga & gb) / len(ga | gb)


def amount_closeness(paid: int, due: int) -> float:
    if due <= 0:
        return 0.0
    return max(0.0, 1.0 - abs(paid - due) / due)


def date_closeness(txn: date, due: date) -> float:
    return math.exp(-abs((txn - due).days) / 30)


def suggest(db: Session, txn: BankTransaction, limit: int = 3) -> dict:
    used = db.execute(select(func.coalesce(func.sum(Allocation.amount_yen), 0)).where(
        Allocation.bank_txn_id == txn.id, Allocation.voided_at.is_(None))).scalar()
    available = int(txn.amount_yen - used)
    rows = db.execute(
        select(Invoice, Lease, Unit, Building).join(Lease, Lease.id == Invoice.lease_id).join(Unit, Unit.id == Lease.unit_id)
        .join(Building, Building.id == Unit.building_id)
        .where(Invoice.status.in_(("open", "partially_paid"))).order_by(Invoice.due_on, Invoice.invoice_no)
    ).all()
    lease_total: dict = {}
    for inv, lease, *_ in rows:
        lease_total[lease.id] = lease_total.get(lease.id, 0) + inv.total_yen - inv.paid_yen

    out = []
    for inv, lease, unit, b in rows:
        remaining = int(inv.total_yen - inv.paid_yen)
        ns = name_similarity(txn.payer_name, lease.payer_name_kana)
        a_single = amount_closeness(available, remaining)
        a_lump = amount_closeness(available, int(lease_total[lease.id]))
        amt = max(a_single, a_lump)
        ds = date_closeness(txn.txn_date, inv.due_on)
        score = W_NAME * ns + W_AMOUNT * amt + W_DATE * ds
        if ns < 0.15 and amt < 1.0:  # 名義が違う請求は、金額がぴったり一致するときだけ出す（他人の請求への誤消込を防ぐ）
            continue
        reasons = []
        if ns == 1.0:
            reasons.append("名義が一致")
        elif ns >= 0.4:
            reasons.append(f"名義が近い（{round(ns * 100)}%）")
        elif ns > 0:
            reasons.append("名義の一部が一致（家族・法人名義の可能性）")
        diff = available - remaining
        if diff == 0:
            reasons.append("金額が残額と一致")
        elif a_lump == 1.0 and lease_total[lease.id] != remaining:
            reasons.append("同じ契約の未払い合計と一致（まとめ払い）")
        else:
            reasons.append(f"残額との差 {diff:+,} 円")
        days = (txn.txn_date - inv.due_on).days
        reasons.append("期日どおり" if days <= 0 else f"期日から {days} 日後")
        out.append({"invoice_id": str(inv.id), "invoice_no": inv.invoice_no, "lease_no": lease.lease_no, "tenant": lease.tenant_name,
                    "property": f"{b.name} {unit.unit_no}", "billing_month": inv.billing_month.isoformat()[:7],
                    "remaining_yen": remaining, "suggest_amount_yen": min(available, remaining),
                    "score": round(score * 100), "reasons": reasons})
    out.sort(key=lambda d: (-d["score"], d["billing_month"]))
    return {"available_yen": available, "items": out[:limit],
            "method": "名義の近さ・金額の近さ・期日の近さで採点（消し込むかは担当者が決めます）"}
