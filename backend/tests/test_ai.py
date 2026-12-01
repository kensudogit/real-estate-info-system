import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.adapters import llm
from app.domain import ad_rules
from app.models import Job, PortalPosting
from tests.conftest import as_


def _listing_id(client, no="R-B001-102"):
    for b in client.get("/api/properties", headers=as_("staff1")).json()["items"]:
        for u in b["units"]:
            for l in u["listings"]:
                if l["listing_no"] == no:
                    return l["id"]
    raise AssertionError(no)


def test_template_copy_is_compliant_and_approval_reaches_portals(client, db):
    lid = _listing_id(client)
    c = client.post(f"/api/ai/listings/{lid}/copies", headers=as_("staff1")).json()
    assert c["status"] == "draft" and c["generator"] == "template" and not c["blocking"]
    assert "取引態様：媒介" in c["body"] and "徒歩7分" in c["body"]  # 520m → 7 分（80m=1分・切上げ）
    before = db.execute(select(Job)).scalars().all()
    r = client.post(f"/api/ai/copies/{c['id']}/approve", headers=as_("staff1")).json()
    assert r["status"] == "approved"
    assert len(db.execute(select(Job)).scalars().all()) == len(before) + 3  # 掲載中の 3 ポータルへ再送


def test_compliance_check_catches_banned_terms_and_wrong_facts(client):
    lid = _listing_id(client)
    text = "日本一の好立地！新築同様。徒歩3分、専有面積30㎡、賃料65,000円の激安物件。"
    r = client.post("/api/ai/compliance-check", headers=as_("staff1"), json={"text": text, "listing_id": lid}).json()
    codes = {i["code"] for i in r["issues"]}
    assert {"BANNED_TERM", "WALK_MISMATCH", "AREA_MISMATCH", "PRICE_MISMATCH", "MISSING_TRANSACTION_TYPE"} <= codes
    assert r["blocking"] is True


def test_exception_terms_are_not_flagged():
    assert ad_rules.check("超高層マンションの 20 階", {}) == []


def test_edit_with_banned_term_blocks_approval(client):
    lid = _listing_id(client)
    c = client.post(f"/api/ai/listings/{lid}/copies", headers=as_("staff1")).json()
    e = client.patch(f"/api/ai/copies/{c['id']}", headers=as_("staff1"), json={"catch_copy": "最高の住み心地"}).json()
    assert e["blocking"] and e["edited_by"] == "staff1"
    r = client.post(f"/api/ai/copies/{c['id']}/approve", headers=as_("staff1"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "COMPLIANCE_BLOCKED"


def test_new_approval_supersedes_previous(client):
    lid = _listing_id(client)
    a = client.post(f"/api/ai/listings/{lid}/copies", headers=as_("staff1")).json()
    client.post(f"/api/ai/copies/{a['id']}/approve", headers=as_("staff1"))
    b = client.post(f"/api/ai/listings/{lid}/copies", headers=as_("staff1")).json()
    client.post(f"/api/ai/copies/{b['id']}/approve", headers=as_("staff1"))
    items = client.get(f"/api/ai/listings/{lid}/copies", headers=as_("staff1")).json()["items"]
    assert [i["status"] for i in items].count("approved") == 1
    assert client.patch(f"/api/ai/copies/{b['id']}", headers=as_("staff1"), json={"title": "x"}).status_code == 409


class _StubMessages:
    def __init__(self, resp):
        self.resp, self.kwargs = resp, None

    def create(self, **kw):
        self.kwargs = kw
        return self.resp


def _claude_with(resp):
    g = llm.ClaudeGenerator.__new__(llm.ClaudeGenerator)
    import anthropic

    g._anthropic = anthropic
    stub = _StubMessages(resp)
    g.client = SimpleNamespace(beta=SimpleNamespace(messages=stub))
    return g, stub


def test_claude_generator_uses_structured_output_and_fallbacks(client):
    out = {"title": "t", "catch_copy": "c", "body": "b 取引態様：媒介", "highlights": ["h"]}
    resp = SimpleNamespace(stop_reason="end_turn", model="claude-opus-5-5", content=[SimpleNamespace(type="text", text=json.dumps(out, ensure_ascii=False))])
    g, stub = _claude_with(resp)
    assert g.generate({"x": 1})["title"] == "t"
    assert stub.kwargs["model"] == "claude-opus-5-5" and stub.kwargs["fallbacks"] == "default"
    assert stub.kwargs["output_config"]["format"]["type"] == "json_schema"


def test_claude_refusal_becomes_clear_error():
    resp = SimpleNamespace(stop_reason="refusal", model="claude-opus-5-5", content=[])
    g, _ = _claude_with(resp)
    with pytest.raises(llm.GenerationError) as e:
        g.generate({})
    assert e.value.retryable is False
