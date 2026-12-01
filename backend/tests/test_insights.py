from datetime import date

from sqlalchemy import delete, func, select

from app.models import Comparable, Deal
from app.services import pricing
from tests.conftest import as_


def test_rent_model_is_validated_and_reasonable(client, db):
    r = client.get("/api/insights/pricing", headers=as_("staff1")).json()
    m = r["model"]
    total = db.execute(select(func.count()).select_from(Comparable)).scalar()
    seeded = db.execute(select(func.count()).select_from(Comparable).where(Comparable.source == "seed")).scalar()
    assert seeded == 240 and m["samples"] == total and m["method"].startswith("リッジ回帰")  # 自社の成約も学習に入る
    assert m["cv_mape"] < 0.08            # 交差検証の平均誤差率（架空データ上）
    assert m["interval_half_width_yen"] > 0
    lst = r["listings"]
    assert lst and all(x["low_yen"] <= x["estimate_yen"] <= x["high_yen"] for x in lst)
    for x in lst:  # 判定と乖離率が一致している
        assert x["verdict"] == ("high" if x["deviation"] > 0.1 else "low" if x["deviation"] < -0.1 else "fair")
        assert len(x["comparables"]) == 3 and x["factors"]
    assert len(r["points"]) == total


def test_estimate_responds_to_features_in_the_right_direction(client):
    base = {"station": "桜町駅", "walk_minutes": 7, "area_sqm": 30, "age_years": 10, "floor": 3, "structure": "RC", "layout": "1K"}
    e0 = client.post("/api/insights/pricing/estimate", headers=as_("staff1"), json=base).json()["estimate_yen"]
    bigger = client.post("/api/insights/pricing/estimate", headers=as_("staff1"), json={**base, "area_sqm": 45}).json()["estimate_yen"]
    farther = client.post("/api/insights/pricing/estimate", headers=as_("staff1"), json={**base, "walk_minutes": 18}).json()["estimate_yen"]
    older = client.post("/api/insights/pricing/estimate", headers=as_("staff1"), json={**base, "age_years": 30}).json()["estimate_yen"]
    assert bigger > e0 > farther and e0 > older
    bad = client.post("/api/insights/pricing/estimate", headers=as_("staff1"), json={**base, "station": "存在しない駅"})
    assert bad.status_code == 422


def test_insufficient_data_is_reported(client, db):
    db.execute(delete(Comparable).where(Comparable.id > 10))
    db.commit()
    r = client.get("/api/insights/pricing", headers=as_("staff1"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "INSUFFICIENT_DATA"


def test_ridge_solver_recovers_known_linear_relation(monkeypatch):
    monkeypatch.setattr(pricing, "RIDGE", 0.0)  # 正則化なしなら、ノイズのない線形関係はほぼ完全に復元できる
    samples = [pricing.Sample("A" if i % 2 else "B", 5 + i % 7, 20 + i, i % 15, 1 + i % 5, (i // 2) % 2, (i // 3) % 2, 0.0) for i in range(60)]
    for s in samples:
        s.rent_yen = 10000 + 2000 * s.area_sqm - 500 * s.walk_minutes + (3000 if s.station == "B" else 0)
    m = pricing.fit(samples)
    assert m.mae < 1


def test_marketing_funnel_and_response_effect(client, db):
    r = client.get("/api/insights/marketing", headers=as_("staff1")).json()
    total = sum(c["inquiries"] for c in r["channels"])
    assert total == db.execute(select(func.count()).select_from(Deal)).scalar()
    for c in r["channels"]:
        assert c["inquiries"] >= c["contacted"] >= c["viewing"] >= c["applying"] >= c["won"]
    b = {x["bucket"]: x for x in r["response_buckets"]}
    assert b["15分以内"]["viewing_rate"] > b["24時間超"]["viewing_rate"]  # 対応が速いほど内見に進む（架空データの仮定）
    leads = r["leads"]
    assert leads == sorted(leads, key=lambda x: -x["score"]) and all(x["reasons"] for x in leads)
    assert all(0 <= x["score"] <= 100 for x in leads)


def test_deal_board_hides_old_closed_history(client, db):
    board = client.get("/api/deals", headers=as_("staff1")).json()["items"]
    assert len(board) < db.execute(select(func.count()).select_from(Deal)).scalar()
    assert not any(d["customer"]["name"].startswith("過去顧客") for d in board)


def test_insights_are_staff_only(client):
    assert client.get("/api/insights/marketing", headers=as_("owner1")).status_code == 403
