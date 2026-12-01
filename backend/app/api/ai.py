"""AI アシスタント: 物件紹介文の生成と表示規約チェック。"""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.llm import get_generator
from app.common import ApiError, Principal, staff_only
from app.config import get_settings
from app.db import get_db
from app.domain import ad_rules
from app.models import Deal, Listing, ListingCopy
from app.services import ai_copy, ai_reply

router = APIRouter(prefix="/api/ai")


def _out(c: ListingCopy) -> dict:
    return {"id": str(c.id), "listing_id": str(c.listing_id), "generator": c.generator, "title": c.title, "catch_copy": c.catch_copy,
            "body": c.body, "highlights": c.highlights, "issues": c.issues, "status": c.status, "edited_by": c.edited_by,
            "approved_by": c.approved_by, "created_at": c.created_at.isoformat(), "blocking": ad_rules.has_blocking(c.issues)}


@router.get("/status")
def status(user: Principal = Depends(staff_only)):
    p = get_settings().ai_provider
    return {"provider": p, "model": "claude-opus-5-5" if p == "claude" else "template",
            "note": "template は外部 API を使わない生成です。AI_PROVIDER=claude で Claude を使います（API キー等が必要）"}


@router.get("/listings/{listing_id}/copies")
def copies(listing_id: uuid.UUID, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    l = db.get(Listing, listing_id)
    if l is None:
        raise ApiError(404, "NOT_FOUND", "募集が見つかりません")
    rows = db.execute(select(ListingCopy).where(ListingCopy.listing_id == listing_id).order_by(ListingCopy.created_at.desc())).scalars()
    return {"facts": ai_copy.facts_for(db, l, date.today()), "items": [_out(c) for c in rows]}


@router.post("/listings/{listing_id}/copies", status_code=201)
def generate(listing_id: uuid.UUID, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    l = db.get(Listing, listing_id)
    if l is None:
        raise ApiError(404, "NOT_FOUND", "募集が見つかりません")
    c = ai_copy.generate(db, l, get_generator(), user.login)
    db.commit()
    return _out(c)


class CopyEdit(BaseModel):
    title: str | None = Field(default=None, max_length=60)
    catch_copy: str | None = Field(default=None, max_length=80)
    body: str | None = Field(default=None, max_length=2000)
    highlights: list[str] | None = None


@router.patch("/copies/{copy_id}")
def edit(copy_id: uuid.UUID, body: CopyEdit, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    c = db.get(ListingCopy, copy_id, with_for_update=True)
    if c is None:
        raise ApiError(404, "NOT_FOUND", "紹介文が見つかりません")
    ai_copy.edit(db, c, body.model_dump(), user.login)
    db.commit()
    return _out(c)


@router.post("/copies/{copy_id}/approve")
def approve(copy_id: uuid.UUID, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    c = db.get(ListingCopy, copy_id, with_for_update=True)
    if c is None:
        raise ApiError(404, "NOT_FOUND", "紹介文が見つかりません")
    ai_copy.approve(db, c, user.login)
    db.commit()
    return _out(c)


class CheckBody(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    listing_id: uuid.UUID | None = None


@router.post("/compliance-check")
def compliance(body: CheckBody, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    facts = {}
    if body.listing_id:
        l = db.get(Listing, body.listing_id)
        if l is None:
            raise ApiError(404, "NOT_FOUND", "募集が見つかりません")
        facts = ai_copy.facts_for(db, l, date.today())
    issues = ad_rules.check(body.text, facts)
    return {"issues": issues, "blocking": ad_rules.has_blocking(issues)}


@router.post("/deals/{deal_id}/reply-draft")
def reply_draft(deal_id: uuid.UUID, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    d = db.get(Deal, deal_id)
    if d is None:
        raise ApiError(404, "NOT_FOUND", "案件が見つかりません")
    out = ai_reply.draft(db, d, get_generator(), user.login)
    db.commit()  # 監査ログ
    return out
