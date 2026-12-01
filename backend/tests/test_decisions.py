"""判断データの記録・学習と、今日の仕事（AI ワークキュー）・AI 運用の指標。"""
from __future__ import annotations

from sqlalchemy import func, select

from app.demo import DEMO_BANK_CSV
from app.models import AiDecision, BankTransaction, Comparable, Listing
from app.services import match, money, pricing
from tests.conftest import as_


def _decisions(db, kind):
    db.expire_all()
    return db.execute(select(AiDecision).where(AiDecision.kind == kind).order_by(AiDecision.id)).scalars().all()


def test_match_weights_are_learned_from_staff_decisions(db):
    info = match.model_info(db)
    assert info["learned"] and info["decisions"] >= match.MIN_DECISIONS
    w = {x["feature"]: x["weight"] for x in info["weights"]}
    assert w["名義"] > w["期日"]  # 担当者は名義の一致を重く見て選んでいる（デモの判断データ）
    assert 0 < info["top1_accuracy"] <= 1


def test_allocation_is_recorded_as_a_decision_and_retrains(client, db):
    money.import_bank_csv(db, DEMO_BANK_CSV.encode())
    money.reconcile(db, "test")
    db.commit()
    t = db.execute(select(BankTransaction).where(BankTransaction.payer_name == "タナカイチロウ")).scalar_one()
    sug = client.get(f"/api/bank/transactions/{t.id}/suggestions", headers=as_("staff1")).json()
    assert sug["learned"] is True
    before = match.weights(db)
    top = sug["items"][0]
    client.post(f"/api/bank/transactions/{t.id}/allocate", headers=as_("staff1"),
                json={"invoice_id": top["invoice_id"], "amount_yen": top["suggest_amount_yen"]})
    d = _decisions(db, "match")[-1]
    assert d.outcome == "accepted" and d.suggestion["chosen_rank"] == 1 and d.ref == str(t.id)
    assert match.weights(db) is not before  # 新しい判断で学び直す


def test_copy_approval_records_how_much_staff_edited(client, db):
    lid = str(db.execute(select(Listing.id).where(Listing.listing_no == "R-B001-102")).scalar_one())
    c = client.post(f"/api/ai/listings/{lid}/copies", headers=as_("staff1")).json()
    client.patch(f"/api/ai/copies/{c['id']}", headers=as_("staff1"), json={"catch_copy": "駅近の1K。内見はお気軽に"})
    client.post(f"/api/ai/copies/{c['id']}/approve", headers=as_("staff1"))
    d = [x for x in _decisions(db, "copy") if x.ref == "R-B001-102"][-1]
    assert d.outcome == "modified" and 0 < float(d.edit_ratio) < 1


def test_contracted_listing_feeds_the_rent_model(client, db):
    m1 = pricing.load_model(db)
    lid = db.execute(select(Listing.id).where(Listing.listing_no == "R-B001-102")).scalar_one()
    for st in ("applied", "contracted"):
        db.expire_all()
        l = db.get(Listing, lid)
        r = client.post(f"/api/listings/{lid}/transition", headers=as_("staff1"), json={"status": st, "version": l.version})
        assert r.status_code == 200, r.text
    db.expire_all()
    l = db.get(Listing, lid)
    assert db.execute(select(Comparable).where(Comparable.source == "operations", Comparable.rent_yen == l.rent_yen)).first()
    m2 = pricing.load_model(db)
    assert m2 is not m1 and m2.n == m1.n + 1  # 自社の成約で学習データが増え、モデルが学び直す


def test_price_apply_records_accept_or_adjust(client, db):
    q = client.get("/api/work-queue", headers=as_("staff1")).json()
    item = next(i for i in q["items"] if i["kind"] == "reprice")
    a = item["action"]
    r = client.post(f"/api/insights/pricing/{a['listing_id']}/apply", headers=as_("staff1"),
                    json={"version": a["version"], "rent_yen": a["estimate_yen"]}).json()
    assert r["outcome"] == "accepted" and r["rent_yen"] == a["estimate_yen"]
    # 古い版で更新しようとすると衝突
    assert client.post(f"/api/insights/pricing/{a['listing_id']}/apply", headers=as_("staff1"),
                       json={"version": a["version"], "rent_yen": a["estimate_yen"] + 1000}).status_code == 409
    r2 = client.post(f"/api/insights/pricing/{a['listing_id']}/apply", headers=as_("staff1"),
                     json={"version": r["version"], "rent_yen": a["estimate_yen"] + 1000}).json()
    assert r2["outcome"] == "modified"
    assert [d.outcome for d in _decisions(db, "price")[-2:]] == ["accepted", "modified"]


def test_work_queue_prioritizes_and_carries_ai_actions(client, db):
    q = client.get("/api/work-queue", headers=as_("staff1")).json()
    items = q["items"]
    assert [i["priority"] for i in items] == sorted([i["priority"] for i in items], reverse=True)
    assert items[0]["kind"] == "compliance"  # おとり広告のリスクが最優先
    kinds = {i["kind"] for i in items}
    assert {"reply", "reprice"} <= kinds  # 媒介契約は期限が近いときだけ出る（日付に依存）
    assert all(i["action"]["type"] == "reply" for i in items if i["kind"] == "reply")
    low = [i for i in items if i["kind"] == "reprice" and "安すぎ" in i["title"]]
    assert low and "年 +" in low[0]["impact"]  # 安すぎる募集は収益機会として示す
    assert q["ai_ready"] > 0
    assert client.get("/api/work-queue", headers=as_("owner1")).status_code == 403


def test_dismiss_removes_item_for_today_and_keeps_reason(client, db):
    item = client.get("/api/work-queue", headers=as_("staff1")).json()["items"][1]
    client.post("/api/work-queue/dismiss", headers=as_("staff1"), json={"key": item["key"], "kind": item["kind"], "reason": "今日は対応できない"})
    keys = {i["key"] for i in client.get("/api/work-queue", headers=as_("staff1")).json()["items"]}
    assert item["key"] not in keys
    d = _decisions(db, "queue")[-1]
    assert d.ref == item["key"] and d.reason == "今日は対応できない" and d.outcome == "dismissed"


def test_text_decisions_store_edit_ratio_not_personal_text(client, db):
    orig = "高橋 美咲 様\nお問い合わせありがとうございます。内見の候補日をお知らせください。"
    r = client.post("/api/ai/decisions", headers=as_("staff1"),
                    json={"kind": "reply", "ref": "deal-x", "used": True, "original": orig, "final": orig.replace("候補日", "ご希望日")}).json()
    assert r["outcome"] == "modified" and 0 < r["edit_ratio"] < 0.2
    r = client.post("/api/ai/decisions", headers=as_("staff1"),
                    json={"kind": "reply", "ref": "deal-y", "used": False, "original": orig, "reason": "提案が合っていない"}).json()
    assert r["outcome"] == "rejected"
    d = _decisions(db, "reply")[-2]
    assert "高橋" not in str(d.suggestion) and "高橋" not in str(d.final)  # 本文（個人名）は保存しない


def test_ai_ops_reports_adoption_learning_and_savings(client, db):
    r = client.get("/api/ai/ops", headers=as_("staff1")).json()
    s = r["summary"]
    assert s["decisions"] > 0 and 0 < s["adoption"] <= 1 and s["hours_saved"] > 0
    kinds = {k["kind"] for k in r["kinds"]}
    assert {"match", "reply", "copy", "price"} <= kinds
    assert len(r["weekly"]) == 8
    wk = [w["adoption"] for w in r["weekly"] if w["adoption"] is not None]
    assert wk[-1] >= wk[0]  # デモの判断データでは、使い込むほど採用率が上がる
    assert r["match_model"]["learned"] and r["pricing_model"]["samples"] >= 240
    assert db.execute(select(func.count()).select_from(AiDecision)).scalar() > 0
