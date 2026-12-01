"""DB モデル。スキルの assets/templates/ddl.sql を下敷きに PoC 向けに簡略化。金額はすべて整数（円）。"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String, Text,
    UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


LISTING_STATUSES = ("draft", "open", "paused", "applied", "contracted", "withdrawn")
DEAL_STAGES = ("new", "contacted", "viewing", "applying", "won", "lost")
LEASE_STATUSES = ("signed", "active", "notice_given", "moved_out", "settled")


class Store(Base):
    __tablename__ = "stores"
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String)
    closed_weekdays: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger), default=list)  # 0=月…6=日
    holidays: Mapped[list[date]] = mapped_column(ARRAY(Date), default=list)


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _pk()
    login: Mapped[str] = mapped_column(String, unique=True)
    display_name: Mapped[str] = mapped_column(String)
    role: Mapped[str] = mapped_column(String)  # admin / staff / owner
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("owners.id"))


class Owner(Base):
    __tablename__ = "owners"
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String)
    fee_rate_bp: Mapped[int] = mapped_column(Integer, default=500)  # 管理手数料（basis point、500=5%）


class Building(Base):
    __tablename__ = "buildings"
    id: Mapped[uuid.UUID] = _pk()
    building_no: Mapped[str] = mapped_column(String, unique=True)
    name: Mapped[str] = mapped_column(String)
    address: Mapped[str] = mapped_column(String)
    structure: Mapped[str | None] = mapped_column(String)
    built_ym: Mapped[date | None] = mapped_column(Date)
    nearest_station: Mapped[str | None] = mapped_column(String)
    station_road_m: Mapped[int | None] = mapped_column(Integer)  # 駅までの道路距離（徒歩分数の計算元）
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("owners.id"))


class Unit(Base):
    __tablename__ = "units"
    __table_args__ = (UniqueConstraint("building_id", "unit_no"), CheckConstraint("area_sqm > 0", name="units_area"))
    id: Mapped[uuid.UUID] = _pk()
    building_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("buildings.id"), index=True)
    unit_no: Mapped[str] = mapped_column(String)
    floor: Mapped[int | None] = mapped_column(Integer)
    area_sqm: Mapped[float] = mapped_column(Numeric(8, 2))
    layout: Mapped[str | None] = mapped_column(String)


class Listing(Base):
    __tablename__ = "listings"
    __table_args__ = (
        CheckConstraint(_in("status", LISTING_STATUSES), name="listings_status"),
        CheckConstraint("kind IN ('rent','sale')", name="listings_kind"),
        CheckConstraint("transaction_type IN ('seller','agent','broker')", name="listings_tt"),
        Index("listings_one_active", "unit_id", unique=True, postgresql_where=text("status IN ('open','paused','applied')")),
    )
    id: Mapped[uuid.UUID] = _pk()
    listing_no: Mapped[str] = mapped_column(String, unique=True)
    unit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("units.id"))
    kind: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="draft")
    rent_yen: Mapped[int | None] = mapped_column(BigInteger)
    price_yen: Mapped[int | None] = mapped_column(BigInteger)
    common_fee_yen: Mapped[int] = mapped_column(BigInteger, default=0)
    deposit_yen: Mapped[int] = mapped_column(BigInteger, default=0)
    key_money_yen: Mapped[int] = mapped_column(BigInteger, default=0)
    transaction_type: Mapped[str] = mapped_column(String, default="broker")
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = _now()


class ListingEvent(Base):
    __tablename__ = "listing_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("listings.id"))
    from_status: Mapped[str | None] = mapped_column(String)
    to_status: Mapped[str] = mapped_column(String)
    changes: Mapped[dict | None] = mapped_column(JSONB)
    actor: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = _now()


PORTALS = ("suumo", "homes", "athome")


class PortalPosting(Base):
    __tablename__ = "portal_postings"
    __table_args__ = (
        UniqueConstraint("listing_id", "portal"),
        CheckConstraint("desired_state IN ('published','withdrawn')", name="pp_desired"),
        CheckConstraint("actual_state IN ('unknown','published','withdrawn','error')", name="pp_actual"),
    )
    id: Mapped[uuid.UUID] = _pk()
    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("listings.id"), index=True)
    portal: Mapped[str] = mapped_column(String)
    desired_state: Mapped[str] = mapped_column(String)
    actual_state: Mapped[str] = mapped_column(String, default="unknown")
    payload_hash: Mapped[str | None] = mapped_column(String)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String)
    requested_at: Mapped[datetime] = _now()
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FakePortalItem(Base):
    """fake ポータル側の掲載状態（本物のポータルの代わり。プロセスをまたいで見えるよう DB に置く）。"""
    __tablename__ = "fake_portal_items"
    portal: Mapped[str] = mapped_column(String, primary_key=True)
    listing_no: Mapped[str] = mapped_column(String, primary_key=True)
    published: Mapped[bool] = mapped_column(default=True)
    payload: Mapped[dict] = mapped_column(JSONB)


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String)
    name_kana: Mapped[str | None] = mapped_column(String)
    phone_norm: Mapped[str | None] = mapped_column(String, index=True)
    email_norm: Mapped[str | None] = mapped_column(String, index=True)
    merged_into: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id"))
    created_at: Mapped[datetime] = _now()


class Deal(Base):
    __tablename__ = "deals"
    __table_args__ = (
        CheckConstraint(_in("stage", DEAL_STAGES), name="deals_stage"),
        CheckConstraint("stage <> 'lost' OR lost_reason IS NOT NULL", name="deals_lost_reason"),
    )
    id: Mapped[uuid.UUID] = _pk()
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    listing_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("listings.id"))
    stage: Mapped[str] = mapped_column(String, default="new")
    lost_reason: Mapped[str | None] = mapped_column(String)
    assignee: Mapped[str | None] = mapped_column(String)
    next_contact_on: Mapped[date | None] = mapped_column(Date)
    received_at: Mapped[datetime] = _now()
    first_contacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reached_stage: Mapped[str] = mapped_column(String, default="new")  # これまでに到達した最も先の段階（ファネル分析用）
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)


class Comparable(Base):
    """過去の成約事例（賃料査定の学習データ）。PoC は架空データ。"""
    __tablename__ = "comparables"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    station: Mapped[str] = mapped_column(String)
    walk_minutes: Mapped[int] = mapped_column(Integer)
    area_sqm: Mapped[float] = mapped_column(Numeric(8, 2))
    layout: Mapped[str] = mapped_column(String)
    age_years: Mapped[int] = mapped_column(Integer)
    floor: Mapped[int] = mapped_column(Integer)
    structure: Mapped[str] = mapped_column(String)
    rent_yen: Mapped[int] = mapped_column(BigInteger)
    contracted_on: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String, default="seed", server_default="seed")  # seed（初期データ）/ operations（自社の成約から自動追加）


class Inquiry(Base):
    __tablename__ = "inquiries"
    id: Mapped[uuid.UUID] = _pk()
    deal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deals.id"), index=True)
    source: Mapped[str] = mapped_column(String)
    source_message_id: Mapped[str | None] = mapped_column(String, unique=True)  # 二重取込の防止
    received_at: Mapped[datetime] = _now()


class BrokerageAgreement(Base):
    __tablename__ = "brokerage_agreements"
    __table_args__ = (CheckConstraint("kind IN ('general','exclusive','exclusive_dedicated')", name="ba_kind"),)
    id: Mapped[uuid.UUID] = _pk()
    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("listings.id"))
    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stores.id"))
    client_name: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String)
    signed_on: Mapped[date] = mapped_column(Date)
    expires_on: Mapped[date] = mapped_column(Date)
    reins_due_on: Mapped[date | None] = mapped_column(Date)
    reins_registered_on: Mapped[date | None] = mapped_column(Date)


class BrokerageReport(Base):
    __tablename__ = "brokerage_reports"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    agreement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brokerage_agreements.id"))
    reported_on: Mapped[date] = mapped_column(Date)
    method: Mapped[str] = mapped_column(String)
    actor: Mapped[str] = mapped_column(String)


class Lease(Base):
    __tablename__ = "leases"
    __table_args__ = (CheckConstraint(_in("status", LEASE_STATUSES), name="leases_status"),)
    id: Mapped[uuid.UUID] = _pk()
    lease_no: Mapped[str] = mapped_column(String, unique=True)
    unit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("units.id"))
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("owners.id"))
    tenant_name: Mapped[str] = mapped_column(String)
    payer_name_kana: Mapped[str] = mapped_column(String)  # 振込名義
    status: Mapped[str] = mapped_column(String, default="active")
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    rent_yen: Mapped[int] = mapped_column(BigInteger)
    common_fee_yen: Mapped[int] = mapped_column(BigInteger, default=0)
    parking_yen: Mapped[int] = mapped_column(BigInteger, default=0)
    deposit_yen: Mapped[int] = mapped_column(BigInteger, default=0)
    due_day: Mapped[int] = mapped_column(SmallInteger, default=27)
    move_out_on: Mapped[date | None] = mapped_column(Date)


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("lease_id", "billing_month", "kind", name="invoices_unique_monthly"),
        CheckConstraint("status IN ('open','partially_paid','paid','void')", name="invoices_status"),
    )
    id: Mapped[uuid.UUID] = _pk()
    invoice_no: Mapped[str] = mapped_column(String, unique=True)
    lease_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leases.id"), index=True)
    billing_month: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String, default="monthly")
    due_on: Mapped[date] = mapped_column(Date)
    total_yen: Mapped[int] = mapped_column(BigInteger)
    paid_yen: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String, default="open")


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"
    __table_args__ = (CheckConstraint("tax_category IN ('non_taxable','taxable_10')", name="il_tax"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id"), index=True)
    item: Mapped[str] = mapped_column(String)
    amount_yen: Mapped[int] = mapped_column(BigInteger)
    tax_category: Mapped[str] = mapped_column(String)
    tax_yen: Mapped[int] = mapped_column(BigInteger, default=0)


class BankTransaction(Base):
    __tablename__ = "bank_transactions"
    __table_args__ = (CheckConstraint("status IN ('unmatched','matched','review','ignored')", name="bt_status"),)
    id: Mapped[uuid.UUID] = _pk()
    unique_key: Mapped[str] = mapped_column(String, unique=True)  # 取込の冪等性
    txn_date: Mapped[date] = mapped_column(Date)
    amount_yen: Mapped[int] = mapped_column(BigInteger)
    payer_name: Mapped[str] = mapped_column(String)
    payer_name_norm: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="unmatched")
    review_reason: Mapped[str | None] = mapped_column(String)
    imported_at: Mapped[datetime] = _now()


class Allocation(Base):
    __tablename__ = "allocations"
    __table_args__ = (CheckConstraint("amount_yen > 0", name="alloc_positive"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    bank_txn_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("bank_transactions.id"), index=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id"), index=True)
    amount_yen: Mapped[int] = mapped_column(BigInteger)
    method: Mapped[str] = mapped_column(String)  # auto / manual
    actor: Mapped[str] = mapped_column(String)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 取消は物理削除しない
    created_at: Mapped[datetime] = _now()


class OwnerRemittance(Base):
    __tablename__ = "owner_remittances"
    __table_args__ = (
        UniqueConstraint("owner_id", "month"),
        CheckConstraint("status IN ('draft','approved')", name="or_status"),
    )
    id: Mapped[uuid.UUID] = _pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("owners.id"))
    month: Mapped[date] = mapped_column(Date)
    income_yen: Mapped[int] = mapped_column(BigInteger)
    fee_yen: Mapped[int] = mapped_column(BigInteger)
    remit_yen: Mapped[int] = mapped_column(BigInteger)
    detail: Mapped[list] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String, default="draft")
    approved_by: Mapped[str | None] = mapped_column(String)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (CheckConstraint("status IN ('pending','done','dead')", name="jobs_status"),
                      Index("jobs_ready", "run_at", postgresql_where=text("status = 'pending'")))
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String)        # portal_sync
    ref: Mapped[str] = mapped_column(String)         # portal_postings.id
    status: Mapped[str] = mapped_column(String, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    run_at: Mapped[datetime] = _now()
    last_error: Mapped[str | None] = mapped_column(Text)


class ListingCopy(Base):
    """AI が作った物件紹介文の版。承認されたものだけがポータルへ送られる。"""
    __tablename__ = "listing_copies"
    __table_args__ = (CheckConstraint("status IN ('draft','approved','superseded')", name="lc_status"),)
    id: Mapped[uuid.UUID] = _pk()
    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("listings.id"), index=True)
    generator: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String)
    catch_copy: Mapped[str] = mapped_column(String)
    body: Mapped[str] = mapped_column(Text)
    highlights: Mapped[list] = mapped_column(JSONB)
    issues: Mapped[list] = mapped_column(JSONB)
    original: Mapped[dict | None] = mapped_column(JSONB)  # AI が最初に出した文（人の修正量を測るため）
    status: Mapped[str] = mapped_column(String, default="draft")
    edited_by: Mapped[str | None] = mapped_column(String)
    approved_by: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = _now()


DECISION_KINDS = ("match", "reply", "copy", "price", "dunning", "queue")
DECISION_OUTCOMES = ("accepted", "modified", "rejected", "dismissed")


class AiDecision(Base):
    """判断データ: AI の提案に対して人がどう判断したか（採用・修正・不採用・見送り）。

    モデルの再学習（消込候補の重み）と、AI の定着度の測定（採用率・修正量・削減時間）に使う。
    """
    __tablename__ = "ai_decisions"
    __table_args__ = (
        CheckConstraint(_in("kind", DECISION_KINDS), name="aid_kind"),
        CheckConstraint(_in("outcome", DECISION_OUTCOMES), name="aid_outcome"),
        Index("ai_decisions_kind_at", "kind", "decided_at"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String)
    ref: Mapped[str | None] = mapped_column(String, index=True)  # 対象（入金 ID・案件 ID・募集番号・作業キー）
    suggestion: Mapped[dict] = mapped_column(JSONB)  # AI が出した提案（学習用の特徴量を含む）
    final: Mapped[dict | None] = mapped_column(JSONB)  # 人が最終的に行ったこと
    outcome: Mapped[str] = mapped_column(String)
    edit_ratio: Mapped[float | None] = mapped_column(Numeric(5, 4))  # 0=そのまま採用 … 1=全面的に書き換え
    reason: Mapped[str | None] = mapped_column(String)
    actor: Mapped[str] = mapped_column(String)
    decided_at: Mapped[datetime] = _now()


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = _now()
    actor: Mapped[str] = mapped_column(String)
    action: Mapped[str] = mapped_column(String)
    target: Mapped[str | None] = mapped_column(String)
    detail: Mapped[dict | None] = mapped_column(JSONB)  # 氏名・口座番号は入れない


AUDIT_APPEND_ONLY = """
CREATE OR REPLACE FUNCTION audit_append_only() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'audit_logs is append-only'; END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS audit_no_change ON audit_logs;
CREATE TRIGGER audit_no_change BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION audit_append_only();
"""
