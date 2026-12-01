"""今日の仕事（AI ワークキュー）と、判断データ・AI 運用の API。"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.common import ApiError, Principal, audit, staff_only
from app.db import get_db
from app.services import decisions, match, pricing, workqueue

router = APIRouter(prefix="/api")


@router.get("/work-queue")
def work_queue(db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    return workqueue.build(db)


class DismissBody(BaseModel):
    key: str = Field(min_length=1, max_length=200)
    kind: str = Field(max_length=30)
    reason: str = Field(min_length=1, max_length=100)


@router.post("/work-queue/dismiss")
def dismiss(body: DismissBody, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    """見送り（今日のキューから外す）。理由は判断データとして残し、優先度の調整に使う。"""
    decisions.record(db, kind="queue", ref=body.key, actor=user.login, outcome="dismissed", reason=body.reason,
                     suggestion={"item_kind": body.kind})
    audit(db, user, "work_queue.dismissed", body.key, {"reason": body.reason})
    db.commit()
    return {"ok": True}


class TextDecision(BaseModel):
    """画面で使った（コピーした）文・使わなかった文の記録。送信はシステム外で人が行う。"""
    kind: Literal["reply", "dunning"]
    ref: str = Field(min_length=1, max_length=200)
    used: bool
    original: str = Field(max_length=20000)
    final: str = Field(default="", max_length=20000)
    reason: str | None = Field(default=None, max_length=100)


@router.post("/ai/decisions", status_code=201)
def text_decision(body: TextDecision, db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    if body.used:
        ratio = decisions.edit_ratio(body.original, body.final)
        outcome = decisions.outcome_for_text(ratio)
    else:
        ratio, outcome = None, "rejected"
    # 本文は個人名を含むため保存しない（長さと修正量だけ残す）
    d = decisions.record(db, kind=body.kind, ref=body.ref, actor=user.login, outcome=outcome, ratio=ratio,
                         reason=body.reason if not body.used else None,
                         suggestion={"length": len(body.original)}, final={"length": len(body.final)} if body.used else None)
    db.commit()
    return {"id": d.id, "outcome": outcome, "edit_ratio": ratio}


@router.get("/ai/ops")
def ai_ops(db: Session = Depends(get_db), user: Principal = Depends(staff_only)):
    out = decisions.ops(db)
    out["match_model"] = match.model_info(db)
    try:
        m = pricing.load_model(db)
        out["pricing_model"] = {**pricing.model_summary(m), "operations_samples": out["summary"]["operations_comparables"]}
    except ValueError as e:
        raise ApiError(409, "INSUFFICIENT_DATA", str(e)) from e
    return out
