"""性能の回帰テスト: 一覧の SQL 発行回数が件数に比例して増えない（N+1 がない）こと。"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date

from sqlalchemy import event

from app.db import engine
from app.demo import DEMO_BANK_CSV
from app.domain.rules import norm_name
from app.models import BankTransaction, Building, Listing, Unit
from app.services import money, pricing
from tests.conftest import as_


@contextmanager
def count_queries():
    n = {"q": 0}

    def on_exec(*_a, **_k):
        n["q"] += 1

    event.listen(engine(), "before_cursor_execute", on_exec)
    try:
        yield n
    finally:
        event.remove(engine(), "before_cursor_execute", on_exec)


ENDPOINTS = ["/api/properties", "/api/invoices", "/api/bank/transactions"]


def measure(client) -> dict[str, int]:
    out = {}
    for path in ENDPOINTS:
        with count_queries() as n:
            r = client.get(path, headers=as_("staff1"))
        assert r.status_code == 200, r.text
        out[path] = n["q"]
    return out


def grow(db) -> None:
    """建物・部屋・募集、請求（3 か月分）、入金明細を増やす。"""
    for i in range(8):
        b = Building(building_no=f"BX{i:02d}", name=f"増設ビル{i}", address="架空市", structure="RC", nearest_station="桜町駅", station_road_m=400)
        db.add(b)
        db.flush()
        for j in range(4):
            u = Unit(building_id=b.id, unit_no=f"{j + 1}01", floor=j + 1, area_sqm=25, layout="1K")
            db.add(u)
            db.flush()
            db.add(Listing(listing_no=f"R-BX{i:02d}-{j}", unit_id=u.id, kind="rent", status="draft", rent_yen=70000, transaction_type="broker"))
    for m in (2, 3, 4):
        money.run_billing(db, date(2027, m, 1), "test")
    for k in range(20):
        db.add(BankTransaction(unique_key=f"grow-{k}", txn_date=date(2026, 12, 20), amount_yen=1000 + k, payer_name="ﾃｽﾄ ﾀﾛｳ",
                               payer_name_norm=norm_name("ﾃｽﾄ ﾀﾛｳ"), status="review", review_reason="test"))
    db.commit()


def test_list_queries_do_not_grow_with_rows(client, db):
    money.import_bank_csv(db, DEMO_BANK_CSV.encode())
    money.reconcile(db, "test")
    db.commit()
    before = measure(client)
    grow(db)
    after = measure(client)
    assert after == before, f"件数を増やすと SQL 発行回数が増えた（N+1）: {before} → {after}"


def test_pricing_model_is_cached_until_data_changes(db):
    pricing._cache.clear()
    m1 = pricing.load_model(db)
    assert pricing.load_model(db) is m1  # 学習データが同じなら使い回す
    from app.models import Comparable

    c = db.query(Comparable).first()
    db.add(Comparable(station=c.station, walk_minutes=c.walk_minutes, area_sqm=c.area_sqm, age_years=c.age_years, floor=c.floor,
                      structure=c.structure, layout=c.layout, rent_yen=c.rent_yen, contracted_on=c.contracted_on))
    db.commit()
    assert pricing.load_model(db) is not m1  # 事例が増えたら学習し直す
