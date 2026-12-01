from datetime import date, timedelta

import pytest
from sqlalchemy import func, select, text

from app.models import FakePortalItem, Invoice, Job, Listing, OwnerRemittance, PortalPosting
from app.services import listings as listing_svc
from tests.conftest import as_


def _listing(client, no):
    for b in client.get("/api/properties", headers=as_("staff1")).json()["items"]:
        for u in b["units"]:
            for l in u["listings"]:
                if l["listing_no"] == no:
                    return l
    raise AssertionError(no)


def _sync(db, portal):
    listing_svc.run_portal_jobs(db, portal)
    listing_svc.run_portal_jobs(db, portal)


# ---------------------------------------------------------------- 募集とポータル
def test_open_listing_is_published_on_all_portals(client, db):
    l = _listing(client, "R-B001-102")
    assert l["status"] == "open" and {p["actual"] for p in l["postings"]} == {"published"} and len(l["postings"]) == 3


def test_application_withdraws_from_all_portals(client, db, portal):
    l = _listing(client, "R-B001-102")
    r = client.post(f"/api/listings/{l['id']}/transition", headers=as_("staff1"), json={"status": "applied", "version": l["version"]})
    assert r.status_code == 200 and {p["desired"] for p in r.json()["postings"]} == {"withdrawn"}
    _sync(db, portal)
    items = db.execute(select(FakePortalItem).where(FakePortalItem.listing_no == "R-B001-102")).scalars().all()
    assert len(items) == 3 and not any(i.published for i in items)  # おとり広告にならない


def test_invalid_transition_and_version_conflict(client):
    l = _listing(client, "R-B001-102")
    bad = client.post(f"/api/listings/{l['id']}/transition", headers=as_("staff1"), json={"status": "contracted", "version": l["version"]})
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "INVALID_TRANSITION"
    client.post(f"/api/listings/{l['id']}/transition", headers=as_("staff1"), json={"status": "paused", "version": l["version"]})
    stale = client.post(f"/api/listings/{l['id']}/transition", headers=as_("staff2"), json={"status": "open", "version": l["version"]})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "VERSION_MISMATCH"


def test_terms_change_resends_only_when_changed(client, db):
    l = _listing(client, "R-B003-B")
    before = db.execute(select(func.count()).select_from(Job)).scalar()
    client.patch(f"/api/listings/{l['id']}", headers=as_("staff1"), json={"version": l["version"], "rent_yen": l["rent_yen"]})
    assert db.execute(select(func.count()).select_from(Job)).scalar() == before  # 変更なし → 再送しない
    r = client.patch(f"/api/listings/{l['id']}", headers=as_("staff1"), json={"version": l["version"], "rent_yen": 67000})
    assert r.status_code == 200 and db.execute(select(func.count()).select_from(Job)).scalar() == before + 3


def test_portal_failure_retries_then_dead_shows_risk(client, db, portal):
    from app.config import get_settings

    l = _listing(client, "R-B001-202")
    portal.fail_times = {"suumo": 2}
    client.post(f"/api/listings/{l['id']}/transition", headers=as_("staff1"), json={"status": "withdrawn", "version": l["version"]})
    for _ in range(4):
        listing_svc.run_portal_jobs(db, portal)
    post = db.execute(select(PortalPosting).join(Listing).where(Listing.listing_no == "R-B001-202", PortalPosting.portal == "suumo")).scalar_one()
    assert post.actual_state == "withdrawn" and post.attempts == 2  # 2 回失敗して 3 回目で成功

    l2 = _listing(client, "R-B003-B")
    portal.fail_times = {"homes": get_settings().portal_retry_limit + 1}
    client.post(f"/api/listings/{l2['id']}/transition", headers=as_("staff1"), json={"status": "withdrawn", "version": l2["version"]})
    for _ in range(get_settings().portal_retry_limit + 1):
        listing_svc.run_portal_jobs(db, portal)
    risks = client.get("/api/dashboard", headers=as_("staff1")).json()["bait_ad_risks"]
    assert {"portal": "homes", "listing_no": "R-B003-B", "status": "withdrawn"} in risks


def test_seeded_bait_ad_risk_is_fixed_by_manual_sync(client):
    assert client.get("/api/dashboard", headers=as_("staff1")).json()["kpis"]["bait_ad_risks"] == 1
    r = client.post("/api/portal/sync", headers=as_("staff1")).json()
    assert r["bait_ad_risks"] == []


# ---------------------------------------------------------------- 反響・追客
def test_inquiry_intake_is_idempotent_and_duplicates_listed(client):
    r1 = client.post("/api/inquiries/demo", headers=as_("staff1")).json()
    r2 = client.post("/api/inquiries/demo", headers=as_("staff1")).json()
    assert r1 == {"created": 2, "duplicates": 0} and r2 == {"created": 0, "duplicates": 2}
    groups = client.get("/api/customers/duplicates", headers=as_("staff1")).json()["groups"]
    assert any(len(g) == 2 and all("森" in c["name"] for c in g) for g in groups)  # 電話番号の表記ゆれも正規化して候補に
    g = next(g for g in groups if "森" in g[0]["name"])
    assert client.post("/api/customers/merge", headers=as_("staff1"), json={"keep_id": g[0]["id"], "merge_ids": [g[1]["id"]]}).status_code == 200
    assert not any("森" in g[0]["name"] for g in client.get("/api/customers/duplicates", headers=as_("staff1")).json()["groups"])


def test_deal_lost_requires_reason(client):
    d = next(x for x in client.get("/api/deals", headers=as_("staff1")).json()["items"] if x["stage"] == "new")
    r = client.patch(f"/api/deals/{d['id']}", headers=as_("staff1"), json={"stage": "lost", "version": d["version"]})
    assert r.status_code == 422
    r = client.patch(f"/api/deals/{d['id']}", headers=as_("staff1"), json={"stage": "contacted", "version": d["version"]})
    assert r.json()["stage"] == "contacted" and r.json()["first_contacted_at"]


# ---------------------------------------------------------------- 媒介契約
def test_brokerage_deadlines_and_term_limit(client):
    s = date(2026, 12, 25)
    bad = client.post("/api/brokerage", headers=as_("staff1"), json={"listing_no": "S-B004-戸建", "client_name": "x", "kind": "exclusive",
                                                                  "signed_on": s.isoformat(), "expires_on": (s + timedelta(days=120)).isoformat()})
    assert bad.status_code == 422
    ok = client.post("/api/brokerage", headers=as_("staff1"), json={"listing_no": "S-B004-戸建", "client_name": "x", "kind": "exclusive",
                                                                 "signed_on": s.isoformat(), "expires_on": "2027-03-24"}).json()
    assert ok["reins_due_on"] == "2027-01-08"  # 水曜定休・年末年始を除いて 7 日目
    items = client.get("/api/brokerage?today=2027-01-09", headers=as_("staff1")).json()["items"]
    a = next(x for x in items if x["id"] == ok["id"])
    assert "レインズ登録期限を過ぎています" in a["alerts"]
    client.post(f"/api/brokerage/{ok['id']}/reins", headers=as_("staff1"), json={"on": "2027-01-07"})
    client.post(f"/api/brokerage/{ok['id']}/reports", headers=as_("staff1"), json={"on": "2027-01-07", "method": "email"})
    a = next(x for x in client.get("/api/brokerage?today=2027-01-09", headers=as_("staff1")).json()["items"] if x["id"] == ok["id"])
    assert a["next_report_due_on"] == "2027-01-21" and not any("レインズ" in m for m in a["alerts"])


# ---------------------------------------------------------------- 請求・消込・送金
def test_billing_is_idempotent_and_prorated(client, db):
    assert client.post("/api/billing/run?month=2026-12", headers=as_("staff2")).json()["created"] == 0  # seed 済み
    inv = db.execute(select(Invoice).where(Invoice.invoice_no == "INV-202612-L-0005")).scalar_one()
    assert inv.total_yen == 50580 + 3096  # 12/16 入居の日割り（98,000 と 6,000 の 16/31、切捨て）


def test_reconcile_matches_and_routes_to_review(client, db):
    assert client.post("/api/bank/import-demo", headers=as_("staff2")).json() == {"imported": 5, "duplicates": 1}
    assert client.post("/api/bank/import-demo", headers=as_("staff2")).json() == {"imported": 0, "duplicates": 6}
    assert client.post("/api/reconcile/run", headers=as_("staff2")).json() == {"matched": 3, "review": 2}
    txns = {t["payer_name"]: t for t in client.get("/api/bank/transactions", headers=as_("staff2")).json()["items"]}
    assert len(txns["スズキハナコ"]["allocations"]) == 2  # 2 か月分のまとめ払い
    assert txns["タナカイチロウ"]["review_reason"] == "金額の過不足 -2,000 円"
    assert txns["ｷﾑﾗ ﾖｼｵ"]["status"] == "review"
    # 手動消込 → 一部入金、取消で元に戻る
    inv = db.execute(select(Invoice).where(Invoice.invoice_no == "INV-202612-L-0004")).scalar_one()
    r = client.post(f"/api/bank/transactions/{txns['タナカイチロウ']['id']}/allocate", headers=as_("staff2"),
                    json={"invoice_id": str(inv.id), "amount_yen": 67000})
    assert r.status_code == 200
    db.refresh(inv)
    assert inv.status == "partially_paid" and inv.paid_yen == 67000
    over = client.post(f"/api/bank/transactions/{txns['ｷﾑﾗ ﾖｼｵ']['id']}/allocate", headers=as_("staff2"),
                       json={"invoice_id": str(inv.id), "amount_yen": 5000})
    assert over.status_code == 422  # 請求残額 2,000 円を超える
    alloc_id = next(a["id"] for t in client.get("/api/bank/transactions", headers=as_("staff2")).json()["items"]
                    if t["payer_name"] == "タナカイチロウ" for a in t["allocations"] if not a["voided"])
    assert client.post(f"/api/allocations/{alloc_id}/void", headers=as_("staff2")).status_code == 200
    db.refresh(inv)
    assert inv.status == "open" and inv.paid_yen == 0


def test_remittance_approval_owner_portal_and_isolation(client, db):
    client.post("/api/bank/import-demo", headers=as_("staff2"))
    client.post("/api/reconcile/run", headers=as_("staff2"))
    client.post("/api/remittances/run?month=2026-12", headers=as_("staff2"))
    rems = {r["owner"]: r for r in client.get("/api/remittances?month=2026-12", headers=as_("staff2")).json()["items"]}
    a = rems["架空不動産オーナーA"]
    assert a["income_yen"] == 79000 + 128000 and a["fee_yen"] == 10350 and a["remit_yen"] == 196650
    assert client.post(f"/api/remittances/{a['id']}/approve", headers=as_("staff2")).status_code == 403
    assert client.post(f"/api/remittances/{a['id']}/approve", headers=as_("admin1")).json()["status"] == "approved"
    # 承認済みは再計算で変わらない、関係する消込も取り消せない
    client.post("/api/remittances/run?month=2026-12", headers=as_("staff2"))
    assert db.execute(select(OwnerRemittance).where(OwnerRemittance.id == a["id"])).scalar_one().remit_yen == 196650
    yamada = next(t for t in client.get("/api/bank/transactions", headers=as_("staff2")).json()["items"] if t["payer_name"] == "ﾔﾏﾀﾞ ﾀﾛｳ")
    assert client.post(f"/api/allocations/{yamada['allocations'][0]['id']}/void", headers=as_("staff2")).status_code == 409
    # オーナーポータル: 自分の承認済み明細だけ
    s1 = client.get("/api/owner/summary", headers=as_("owner1")).json()
    assert [r["month"] for r in s1["remittances"]] == ["2026-12"] and all("架空ハイツ" in u["property"] for u in s1["units"])
    assert client.get(f"/api/owner/remittances/{a['id']}", headers=as_("owner2")).status_code == 404
    assert client.get("/api/remittances", headers=as_("owner1")).status_code == 403
    assert client.get("/api/properties", headers=as_("owner1")).status_code == 403


def test_audit_append_only(client, db):
    client.post("/api/billing/run?month=2027-02", headers=as_("staff2"))
    assert client.get("/api/audit", headers=as_("admin1")).json()["items"]
    with pytest.raises(Exception, match="append-only"):
        db.execute(text("DELETE FROM audit_logs"))
        db.commit()
    db.rollback()


def test_unauthenticated(client):
    assert client.get("/api/dashboard").status_code == 401
