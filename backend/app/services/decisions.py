"""判断データの記録と、AI の定着度の測定。

AI の提案に人がどう判断したか（採用・修正・不採用・見送り）を ai_decisions に残す。
- 記録は業務操作の中で自動的に行う（消込・紹介文の承認・賃料の変更など）。担当者に入力の手間を増やさない
- 集めた判断はモデルの再学習（消込候補の重み）と、採用率・修正量・削減時間の測定に使う
削減時間は「1 件あたりの手作業の目安 × 件数」の推計。実測（作業時間の計測）で置き換えること。
"""
from __future__ import annotations

import difflib
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AiDecision, Comparable

KIND_LABEL = {"match": "入金の消込候補", "reply": "反響への返信下書き", "copy": "物件紹介文", "price": "賃料の見直し",
              "dunning": "督促文の下書き", "queue": "今日の仕事（見送り）"}
# 1 件あたり、AI がなければかかっていた手作業の目安（分）。PoC の仮定値
MINUTES_SAVED = {"match": 6, "reply": 10, "copy": 25, "price": 15, "dunning": 8}
OUTCOME_LABEL = {"accepted": "そのまま採用", "modified": "修正して採用", "rejected": "不採用", "dismissed": "見送り"}


def edit_ratio(before: str, after: str) -> float:
    """0 = 変更なし、1 = 全面的に書き換え。"""
    if not before and not after:
        return 0.0
    return round(1.0 - difflib.SequenceMatcher(None, before or "", after or "").ratio(), 4)


def record(db: Session, *, kind: str, ref: str | None, suggestion: dict, outcome: str, actor: str,
           final: dict | None = None, ratio: float | None = None, reason: str | None = None) -> AiDecision:
    d = AiDecision(kind=kind, ref=ref, suggestion=suggestion, final=final, outcome=outcome, edit_ratio=ratio, reason=reason, actor=actor)
    db.add(d)
    db.flush()
    return d


def outcome_for_text(ratio: float) -> str:
    return "accepted" if ratio < 0.05 else "modified"


def dismissed_today(db: Session) -> set[str]:
    start = datetime.combine(date.today(), datetime.min.time(), tzinfo=timezone.utc)
    return set(db.execute(select(AiDecision.ref).where(AiDecision.kind == "queue", AiDecision.decided_at >= start)).scalars())


def ops(db: Session, days: int = 56) -> dict:
    """AI の定着度: 種類ごとの採用率・修正量・推計削減時間、週次の推移、見送り理由。"""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.execute(select(AiDecision).where(AiDecision.decided_at >= since).order_by(AiDecision.decided_at)).scalars().all()
    by_kind: dict[str, list[AiDecision]] = defaultdict(list)
    for r in rows:
        by_kind[r.kind].append(r)
    kinds = []
    total_minutes = 0.0
    for k, label in KIND_LABEL.items():
        rs = by_kind.get(k, [])
        if not rs:
            continue
        c = Counter(r.outcome for r in rs)
        used = c["accepted"] + c["modified"]
        ratios = [float(r.edit_ratio) for r in rs if r.edit_ratio is not None and r.outcome in ("accepted", "modified")]
        minutes = MINUTES_SAVED.get(k, 0) * (c["accepted"] + 0.5 * c["modified"])  # 修正した分は効果を半分とみなす
        total_minutes += minutes
        kinds.append({"kind": k, "label": label, "total": len(rs), "accepted": c["accepted"], "modified": c["modified"],
                      "rejected": c["rejected"], "dismissed": c["dismissed"],
                      "adoption": round(used / len(rs), 4) if k != "queue" else None,
                      "avg_edit_ratio": round(sum(ratios) / len(ratios), 4) if ratios else None, "minutes_saved": round(minutes)})
    # 週次の推移（AI の提案のうち採用された割合）
    today = date.today()
    start = today - timedelta(days=today.weekday() + 7 * 7)
    weeks = []
    for i in range(8):
        ws = start + timedelta(weeks=i)
        rs = [r for r in rows if r.kind != "queue" and ws <= r.decided_at.date() < ws + timedelta(weeks=1)]
        used = sum(1 for r in rs if r.outcome in ("accepted", "modified"))
        weeks.append({"week": ws.isoformat(), "decisions": len(rs), "adoption": round(used / len(rs), 4) if rs else None})
    reasons = Counter(r.reason for r in rows if r.reason and r.outcome in ("rejected", "dismissed"))
    ai_rows = [r for r in rows if r.kind != "queue"]
    used_all = sum(1 for r in ai_rows if r.outcome in ("accepted", "modified"))
    ops_comps = db.execute(select(func.count()).select_from(Comparable).where(Comparable.source == "operations")).scalar()
    recent = [{"id": r.id, "kind": r.kind, "label": KIND_LABEL[r.kind], "ref": r.ref, "outcome": r.outcome,
               "outcome_label": OUTCOME_LABEL[r.outcome], "edit_ratio": float(r.edit_ratio) if r.edit_ratio is not None else None,
               "reason": r.reason, "actor": r.actor, "decided_at": r.decided_at.isoformat()} for r in reversed(rows[-12:])]
    return {"days": days, "summary": {"decisions": len(ai_rows), "adoption": round(used_all / len(ai_rows), 4) if ai_rows else None,
                                      "hours_saved": round(total_minutes / 60, 1), "operations_comparables": ops_comps},
            "kinds": kinds, "weekly": weeks, "reasons": [{"reason": k, "count": v} for k, v in reasons.most_common(6)], "recent": recent,
            "note": "削減時間は 1 件あたりの手作業の目安（仮定値）× 件数の推計です。実測で置き換えてください"}
