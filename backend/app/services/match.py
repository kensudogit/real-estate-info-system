"""AI 消込候補: 自動消込できなかった入金（要確認）に、当てはまりそうな請求を点数付きで提案する。

点数 = 名義の近さ（文字 2-gram の Jaccard 係数）× 0.55 + 金額の近さ × 0.35 + 期日の近さ × 0.10
- 名義はカナ・全半角・法人格（株式会社・カ）など）をそろえてから比べる（家族名義・旧姓・表記ゆれを拾う）
- 金額は「請求の残額」と「入金のうち未消込の額」を比べる。同じ契約の未払い合計（まとめ払い）とも比べる
理由を必ず添え、消し込むかどうかは人が決める（自動では消し込まない）。

判断データからの学習: 担当者が消し込んだ結果（どの候補を選んだか・候補外を選んだか）を ai_decisions に残し、
十分にたまったら（8 件以上・正例と負例の両方あり）ロジスティック回帰で 3 つの重みを学び直す。
学習前・データ不足のときは上の既定の重みを使う。
"""
from __future__ import annotations

import math
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.rules import norm_name
from app.models import AiDecision, Allocation, BankTransaction, Building, Invoice, Lease, Unit

W_NAME, W_AMOUNT, W_DATE = 0.55, 0.35, 0.10
MIN_DECISIONS = 8
FEATURES = ["名義", "金額", "期日"]


class Weights:
    def __init__(self, w: list[float], b: float, learned: bool, samples: int = 0, decisions: int = 0):
        self.w, self.b, self.learned, self.samples, self.decisions = w, b, learned, samples, decisions

    def score(self, x: list[float]) -> float:
        if not self.learned:
            return sum(wi * xi for wi, xi in zip(self.w, x))
        z = self.b + sum(wi * xi for wi, xi in zip(self.w, x))
        return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


DEFAULT = Weights([W_NAME, W_AMOUNT, W_DATE], 0.0, False)


def fit_logistic(xs: list[list[float]], ys: list[int], l2: float = 0.01, epochs: int = 600, lr: float = 0.5) -> tuple[list[float], float]:
    """ロジスティック回帰（勾配降下、標準ライブラリのみ）。"""
    w, b, n = [0.0] * len(xs[0]), 0.0, len(xs)
    for _ in range(epochs):
        gw, gb = [0.0] * len(w), 0.0
        for x, y in zip(xs, ys):
            z = max(-30.0, min(30.0, b + sum(wi * xi for wi, xi in zip(w, x))))
            e = 1 / (1 + math.exp(-z)) - y
            gb += e
            for j, xj in enumerate(x):
                gw[j] += e * xj
        b -= lr * gb / n
        w = [wj - lr * (gj / n + l2 * wj) for wj, gj in zip(w, gw)]
    return w, b


_cache: dict[tuple, Weights] = {}


def training_rows(db: Session) -> tuple[list[list[float]], list[int], int]:
    xs, ys, n = [], [], 0
    for d in db.execute(select(AiDecision).where(AiDecision.kind == "match").order_by(AiDecision.id)).scalars():
        chosen = (d.final or {}).get("invoice_id")
        cands = d.suggestion.get("candidates", [])
        if not cands:
            continue
        n += 1
        for c in cands:
            xs.append([float(v) for v in c["features"]])
            ys.append(1 if c["invoice_id"] == chosen else 0)
    return xs, ys, n


def weights(db: Session) -> Weights:
    """判断データが変わらない限り、学習済みの重みを使い回す。"""
    key = tuple(db.execute(select(func.count(), func.max(AiDecision.id)).where(AiDecision.kind == "match")).one())
    if key in _cache:
        return _cache[key]
    xs, ys, n = training_rows(db)
    wt = DEFAULT
    if n >= MIN_DECISIONS and 0 < sum(ys) < len(ys):
        w, b = fit_logistic(xs, ys)
        wt = Weights(w, b, True, len(xs), n)
    else:
        wt = Weights(DEFAULT.w, 0.0, False, len(xs), n)
    _cache.clear()
    _cache[key] = wt
    return wt


def model_info(db: Session) -> dict:
    wt = weights(db)
    rows = db.execute(select(AiDecision).where(AiDecision.kind == "match")).scalars().all()
    top1 = [r for r in rows if r.suggestion.get("candidates")]
    hit = sum(1 for r in top1 if r.suggestion.get("chosen_rank") == 1)
    return {"learned": wt.learned, "decisions": wt.decisions, "samples": wt.samples, "min_decisions": MIN_DECISIONS,
            "weights": [{"feature": f, "weight": round(w, 3)} for f, w in zip(FEATURES, wt.w)],
            "top1_accuracy": round(hit / len(top1), 4) if top1 else None,
            "note": "担当者が選んだ請求を正解として、名義・金額・期日の重みを学び直します（ロジスティック回帰）"}


def _grams(s: str) -> set[str]:
    return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) > 1 else {s}


def name_similarity(a: str, b: str) -> float:
    a, b = norm_name(a), norm_name(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ga, gb = _grams(a), _grams(b)
    return len(ga & gb) / len(ga | gb)


def amount_closeness(paid: int, due: int) -> float:
    if due <= 0:
        return 0.0
    return max(0.0, 1.0 - abs(paid - due) / due)


def date_closeness(txn: date, due: date) -> float:
    return math.exp(-abs((txn - due).days) / 30)


def suggest(db: Session, txn: BankTransaction, limit: int = 3) -> dict:
    used = db.execute(select(func.coalesce(func.sum(Allocation.amount_yen), 0)).where(
        Allocation.bank_txn_id == txn.id, Allocation.voided_at.is_(None))).scalar()
    available = int(txn.amount_yen - used)
    rows = db.execute(
        select(Invoice, Lease, Unit, Building).join(Lease, Lease.id == Invoice.lease_id).join(Unit, Unit.id == Lease.unit_id)
        .join(Building, Building.id == Unit.building_id)
        .where(Invoice.status.in_(("open", "partially_paid"))).order_by(Invoice.due_on, Invoice.invoice_no)
    ).all()
    lease_total: dict = {}
    for inv, lease, *_ in rows:
        lease_total[lease.id] = lease_total.get(lease.id, 0) + inv.total_yen - inv.paid_yen

    wt = weights(db)
    out = []
    for inv, lease, unit, b in rows:
        remaining = int(inv.total_yen - inv.paid_yen)
        ns = name_similarity(txn.payer_name, lease.payer_name_kana)
        a_single = amount_closeness(available, remaining)
        a_lump = amount_closeness(available, int(lease_total[lease.id]))
        amt = max(a_single, a_lump)
        ds = date_closeness(txn.txn_date, inv.due_on)
        feats = [round(ns, 4), round(amt, 4), round(ds, 4)]
        score = wt.score(feats)
        if ns < 0.15 and amt < 1.0:  # 名義が違う請求は、金額がぴったり一致するときだけ出す（他人の請求への誤消込を防ぐ）
            continue
        reasons = []
        if ns == 1.0:
            reasons.append("名義が一致")
        elif ns >= 0.4:
            reasons.append(f"名義が近い（{round(ns * 100)}%）")
        elif ns > 0:
            reasons.append("名義の一部が一致（家族・法人名義の可能性）")
        diff = available - remaining
        if diff == 0:
            reasons.append("金額が残額と一致")
        elif a_lump == 1.0 and lease_total[lease.id] != remaining:
            reasons.append("同じ契約の未払い合計と一致（まとめ払い）")
        else:
            reasons.append(f"残額との差 {diff:+,} 円")
        days = (txn.txn_date - inv.due_on).days
        reasons.append("期日どおり" if days <= 0 else f"期日から {days} 日後")
        out.append({"invoice_id": str(inv.id), "invoice_no": inv.invoice_no, "lease_no": lease.lease_no, "tenant": lease.tenant_name,
                    "property": f"{b.name} {unit.unit_no}", "billing_month": inv.billing_month.isoformat()[:7],
                    "remaining_yen": remaining, "suggest_amount_yen": min(available, remaining),
                    "score": round(score * 100), "reasons": reasons, "features": feats})
    out.sort(key=lambda d: (-d["score"], d["billing_month"]))
    return {"available_yen": available, "items": out[:limit], "learned": wt.learned,
            "method": ("担当者の過去の判断から学んだ重みで採点" if wt.learned else "名義・金額・期日の近さで採点（既定の重み）")
            + "。消し込むかは担当者が決めます"}


def record_allocation(db: Session, txn: BankTransaction, invoice_id: str, amount: int, actor: str, shown: dict | None = None) -> None:
    """担当者の消込を判断データとして残す（どの候補を選んだか）。shown は消込直前に計算した候補。"""
    from app.services import decisions

    cands = (shown or {}).get("items", [])
    rank = next((i + 1 for i, c in enumerate(cands) if c["invoice_id"] == invoice_id), None)
    outcome = "accepted" if rank == 1 else "modified" if rank else "rejected"
    decisions.record(db, kind="match", ref=str(txn.id), actor=actor, outcome=outcome,
                     reason=None if rank else "候補にない請求を選んだ",
                     suggestion={"candidates": [{"invoice_id": c["invoice_id"], "invoice_no": c["invoice_no"], "score": c["score"],
                                                 "features": c["features"]} for c in cands], "chosen_rank": rank,
                                 "payer_name": txn.payer_name, "amount_yen": txn.amount_yen},
                     final={"invoice_id": invoice_id, "amount_yen": amount})
