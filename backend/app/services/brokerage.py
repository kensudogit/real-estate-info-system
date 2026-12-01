"""媒介契約の期限管理（レインズ登録期限・業務報告）。数値は目安で要確認。"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common import ApiError, audit
from app.domain.rules import MAX_EXCLUSIVE_MONTHS, add_months, next_report_due, reins_due
from app.models import BrokerageAgreement, BrokerageReport, Listing, Store


def create(db: Session, *, listing: Listing, store: Store, client_name: str, kind: str, signed_on: date,
           expires_on: date, actor: str) -> BrokerageAgreement:
    if expires_on <= signed_on:
        raise ApiError(422, "VALIDATION_ERROR", "満了日は締結日より後にしてください")
    if kind != "general" and expires_on > add_months(signed_on, MAX_EXCLUSIVE_MONTHS):
        raise ApiError(422, "VALIDATION_ERROR", "専任・専属専任の契約期間は 3 か月以内です（要確認）")
    a = BrokerageAgreement(listing_id=listing.id, store_id=store.id, client_name=client_name, kind=kind, signed_on=signed_on,
                           expires_on=expires_on,
                           reins_due_on=reins_due(signed_on, kind, set(store.closed_weekdays or []), set(store.holidays or [])))
    db.add(a)
    db.flush()
    audit(db, actor, "brokerage.created", listing.listing_no, {"kind": kind})
    return a


def status_of(db: Session, a: BrokerageAgreement, today: date) -> dict:
    last = db.execute(select(func.max(BrokerageReport.reported_on)).where(BrokerageReport.agreement_id == a.id)).scalar()
    report_due = next_report_due(a.signed_on, a.kind, last)
    if report_due and report_due > a.expires_on:
        report_due = None
    alerts = []
    if a.reins_due_on and a.reins_registered_on is None:
        if a.reins_due_on < today:
            alerts.append("レインズ登録期限を過ぎています")
        elif a.reins_due_on <= today + timedelta(days=2):
            alerts.append("レインズ登録期限が近づいています")
    if report_due:
        if report_due < today:
            alerts.append("業務報告の期限を過ぎています")
        elif report_due <= today + timedelta(days=2):
            alerts.append("業務報告の期限が近づいています")
    if a.expires_on <= today + timedelta(days=14):
        alerts.append("契約満了が近づいています")
    return {"last_reported_on": last.isoformat() if last else None, "next_report_due_on": report_due.isoformat() if report_due else None,
            "alerts": alerts}


def register_reins(db: Session, a: BrokerageAgreement, on: date, actor: str) -> None:
    if a.kind == "general":
        raise ApiError(409, "INVALID_STATE", "一般媒介は登録義務の対象外です（任意登録の記録は別途）")
    a.reins_registered_on = on
    audit(db, actor, "brokerage.reins_registered", str(a.id), {"late": bool(a.reins_due_on and on > a.reins_due_on)})


def add_report(db: Session, a: BrokerageAgreement, on: date, method: str, actor: str) -> None:
    if a.kind == "general":
        raise ApiError(409, "INVALID_STATE", "一般媒介は報告義務の対象外です")
    db.add(BrokerageReport(agreement_id=a.id, reported_on=on, method=method, actor=actor))
    audit(db, actor, "brokerage.reported", str(a.id), {"method": method})
