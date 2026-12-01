"""AI 消込候補と、反響への返信下書き・おすすめ物件。"""
from __future__ import annotations

from sqlalchemy import select

from app.adapters import llm
from app.demo import DEMO_BANK_CSV
from app.models import AuditLog, BankTransaction, Deal, Listing
from app.services import match, money
from tests.conftest import as_


def test_name_similarity_handles_spacing_and_width():
    assert match.name_similarity("ﾀﾅｶ ｲﾁﾛｳ", "タナカ イチロウ") == 1.0
    assert 0 < match.name_similarity("タナカハナコ", "タナカ イチロウ") < 0.5  # 家族名義は「一部一致」
    assert match.name_similarity("", "タナカ") == 0.0


def _review_txns(db):
    money.import_bank_csv(db, DEMO_BANK_CSV.encode())
    money.reconcile(db, "test")
    db.commit()
    return {t.payer_name: t for t in db.execute(select(BankTransaction).where(BankTransaction.status == "review")).scalars()}


def test_suggestions_rank_the_right_invoice_first_and_allocate(client, db):
    t = _review_txns(db)["タナカイチロウ"]  # 金額の過不足で自動消込できなかった入金
    r = client.get(f"/api/bank/transactions/{t.id}/suggestions", headers=as_("staff1")).json()
    top = r["items"][0]
    assert top["lease_no"] == "L-0004" and "名義が一致" in top["reasons"]
    assert top["suggest_amount_yen"] <= r["available_yen"]
    scores = [i["score"] for i in r["items"]]
    assert scores == sorted(scores, reverse=True)
    # 提案を担当者が採用して消し込む（自動では消し込まない）
    ok = client.post(f"/api/bank/transactions/{t.id}/allocate", headers=as_("staff1"),
                     json={"invoice_id": top["invoice_id"], "amount_yen": top["suggest_amount_yen"]})
    assert ok.status_code == 200


def test_suggestions_skip_unrelated_payers(client, db):
    t = _review_txns(db)["ｷﾑﾗ ﾖｼｵ"]  # 名義の一致する契約がない
    items = client.get(f"/api/bank/transactions/{t.id}/suggestions", headers=as_("staff1")).json()["items"]
    assert items == []  # 金額が近いだけの他人の請求は出さない


def test_suggestions_are_staff_only(client, db):
    t = _review_txns(db)["タナカイチロウ"]
    assert client.get(f"/api/bank/transactions/{t.id}/suggestions", headers=as_("owner1")).status_code == 403


def _deal_for(db, listing_no: str) -> Deal:
    return db.execute(select(Deal).join(Listing, Listing.id == Deal.listing_id).where(Listing.listing_no == listing_no)
                      .order_by(Deal.received_at.desc())).scalars().first()


def test_reply_draft_with_recommendations_passes_ad_rules(client, db):
    d = _deal_for(db, "R-B001-102")
    r = client.post(f"/api/ai/deals/{d.id}/reply-draft", headers=as_("staff1")).json()
    assert "高橋 美咲" in r["body"] and "内見" in r["body"]
    assert r["blocking"] is False, r["issues"]
    recs = r["recommendations"]
    assert recs and all(x["listing_no"] != "R-B001-102" and x["match"] >= 20 for x in recs)
    assert [x["match"] for x in recs] == sorted([x["match"] for x in recs], reverse=True)
    open_nos = set(db.execute(select(Listing.listing_no).where(Listing.status == "open")).scalars())
    assert {x["listing_no"] for x in recs} <= open_nos  # 募集中の物件だけをすすめる
    assert db.execute(select(AuditLog).where(AuditLog.action == "ai_reply.drafted")).first() is not None


class _BadGen:
    name = "stub"

    def generate_reply(self, ctx):
        return {"subject": "最高の物件です", "body": f"{ctx['customer_name']} 様 賃料 1,000円の格安物件です"}


def test_reply_draft_flags_unsupported_claims(client, db):
    llm.set_generator(_BadGen())
    try:
        d = _deal_for(db, "R-B001-102")
        r = client.post(f"/api/ai/deals/{d.id}/reply-draft", headers=as_("staff1")).json()
    finally:
        llm.set_generator(None)
    codes = {i["code"] for i in r["issues"]}
    assert r["blocking"] and {"BANNED_TERM", "PRICE_MISMATCH"} <= codes
