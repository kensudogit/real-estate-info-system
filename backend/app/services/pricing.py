"""AI 賃料査定（データサイエンス）。

- 過去の成約事例（comparables）から、リッジ回帰で「相場賃料」を推定する（標準ライブラリのみ、外部依存なし）
- 5 分割の交差検証で誤差（MAE・MAPE）を測り、その残差から 80% 予測区間を出す
- 推定の根拠として、項目ごとの寄与（円）と、条件の近い成約事例 3 件を返す
- 募集中の賃料が相場から ±10% 以上ずれていれば知らせる（高すぎ：反響減の恐れ、安すぎ：収益機会の損失）

PoC の学習データは架空。実運用では自社の成約データ（件数・期間・地域の偏り）で再学習し、精度を測り直すこと。
価格を決めるのは人。推定値は判断材料の一つとして使う。
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.rules import walk_minutes
from app.models import Building, Comparable, Listing, Unit

NUMERIC = ["area_sqm", "walk_minutes", "age_years", "floor"]
LABELS = {"area_sqm": "面積", "walk_minutes": "駅徒歩", "age_years": "築年数", "floor": "階数", "rc": "構造（RC/SRC）",
          "ldk": "LDK 間取り", "intercept": "基準"}
Z80 = 1.2816  # 正規分布の 80% 区間
RIDGE = 1.0
DEVIATION_ALERT = 0.10


def layout_is_ldk(layout: str | None) -> int:
    return 1 if layout and "LDK" in layout.upper() else 0


def is_rc(structure: str | None) -> int:
    return 1 if structure and structure.upper() in ("RC", "SRC") else 0


@dataclass
class Sample:
    station: str
    walk_minutes: float
    area_sqm: float
    age_years: float
    floor: float
    rc: int
    ldk: int
    rent_yen: float = 0.0


@dataclass
class Model:
    stations: list[str]
    means: dict[str, float]
    stds: dict[str, float]
    coef: list[float]
    names: list[str]
    n: int = 0
    mae: float = 0.0
    mape: float = 0.0
    resid_std: float = 0.0
    train: list[Sample] = field(default_factory=list)

    def vector(self, s: Sample) -> list[float]:
        x = [1.0] + [(getattr(s, k) - self.means[k]) / self.stds[k] for k in NUMERIC] + [float(s.rc), float(s.ldk)]
        x += [1.0 if s.station == st else 0.0 for st in self.stations[1:]]  # 先頭の駅を基準にしたダミー変数
        return x

    def predict(self, s: Sample) -> float:
        return sum(c * v for c, v in zip(self.coef, self.vector(s)))


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """ガウスの消去法（部分ピボット）。"""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            raise ValueError("特異行列（学習データが足りないか、項目が重複しています）")
        m[col], m[piv] = m[piv], m[col]
        for r in range(col + 1, n):
            f = m[r][col] / m[col][col]
            for c in range(col, n + 1):
                m[r][c] -= f * m[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][c] * x[c] for c in range(r + 1, n))) / m[r][r]
    return x


def _fit_raw(samples: list[Sample], stations: list[str]) -> Model:
    means = {k: statistics.fmean(getattr(s, k) for s in samples) for k in NUMERIC}
    stds = {k: (statistics.pstdev([getattr(s, k) for s in samples]) or 1.0) for k in NUMERIC}
    names = ["intercept", *NUMERIC, "rc", "ldk", *[f"station:{st}" for st in stations[1:]]]
    model = Model(stations, means, stds, [], names)
    xs = [model.vector(s) for s in samples]
    p = len(names)
    xtx = [[sum(x[i] * x[j] for x in xs) + (RIDGE if i == j and i > 0 else 0.0) for j in range(p)] for i in range(p)]
    xty = [sum(x[i] * s.rent_yen for x, s in zip(xs, samples)) for i in range(p)]
    model.coef = _solve(xtx, xty)
    return model


def fit(samples: list[Sample], folds: int = 5) -> Model:
    if len(samples) < 20:
        raise ValueError("成約事例が 20 件未満のため学習できません")
    stations = sorted({s.station for s in samples})
    errs, pct = [], []
    for k in range(folds):  # 交差検証（番号で決定論的に分割）
        tr = [s for i, s in enumerate(samples) if i % folds != k]
        te = [s for i, s in enumerate(samples) if i % folds == k]
        m = _fit_raw(tr, stations)
        for s in te:
            e = s.rent_yen - m.predict(s)
            errs.append(e)
            pct.append(abs(e) / s.rent_yen)
    model = _fit_raw(samples, stations)
    model.n = len(samples)
    model.mae = statistics.fmean(abs(e) for e in errs)
    model.mape = statistics.fmean(pct)
    model.resid_std = statistics.pstdev(errs)
    model.train = samples
    return model


def explain(model: Model, s: Sample) -> list[dict]:
    """平均的な物件と比べて、各項目が推定賃料を何円動かしているか。"""
    x = model.vector(s)
    avg = Sample(model.stations[0], model.means["walk_minutes"], model.means["area_sqm"], model.means["age_years"], model.means["floor"], 0, 0)
    xa = model.vector(avg)
    out = []
    for name, c, v, va in zip(model.names, model.coef, x, xa):
        if name == "intercept":
            continue
        yen = c * (v - va)
        label = LABELS.get(name, name.replace("station:", "駅：")) if not name.startswith("station:") else f"駅（{name[8:]}）"
        if abs(yen) >= 500:
            out.append({"factor": label, "yen": round(yen)})
    return sorted(out, key=lambda d: -abs(d["yen"]))


def comps(model: Model, s: Sample, k: int = 3) -> list[dict]:
    def dist(c: Sample) -> float:
        d = sum(((getattr(c, f) - getattr(s, f)) / model.stds[f]) ** 2 for f in NUMERIC)
        return d + (0 if c.station == s.station else 4.0) + (0 if c.ldk == s.ldk else 1.0)
    best = sorted(model.train, key=dist)[:k]
    return [{"station": c.station, "walk_minutes": int(c.walk_minutes), "area_sqm": round(c.area_sqm, 1), "age_years": int(c.age_years),
             "floor": int(c.floor), "rent_yen": int(c.rent_yen), "layout": "LDK" if c.ldk else "K/DK"} for c in best]


def estimate(model: Model, s: Sample) -> dict:
    est = model.predict(s)
    half = Z80 * model.resid_std
    rnd = lambda v: int(round(v / 500.0) * 500)  # noqa: E731 — 500 円単位に丸める
    return {"estimate_yen": rnd(est), "low_yen": rnd(est - half), "high_yen": rnd(est + half),
            "factors": explain(model, s), "comparables": comps(model, s)}


_cache: dict[tuple, Model] = {}


def load_model(db: Session) -> Model:
    """学習データ（件数・最新 ID・最新の成約日）が同じなら、学習済みモデルを使い回す。"""
    from sqlalchemy import func

    key = tuple(db.execute(select(func.count(), func.max(Comparable.id), func.max(Comparable.contracted_on))).one())
    if key in _cache:
        return _cache[key]
    rows = db.execute(select(Comparable).order_by(Comparable.id)).scalars().all()
    model = fit([Sample(r.station, r.walk_minutes, float(r.area_sqm), r.age_years, r.floor, is_rc(r.structure), layout_is_ldk(r.layout), float(r.rent_yen))
                 for r in rows])
    _cache.clear()
    _cache[key] = model
    return model


def model_summary(m: Model) -> dict:
    return {"samples": m.n, "cv_mae_yen": round(m.mae), "cv_mape": round(m.mape, 4), "interval": "80%",
            "interval_half_width_yen": round(Z80 * m.resid_std), "stations": m.stations,
            "method": "リッジ回帰（5 分割交差検証）", "note": "学習データは架空。実データで再学習・再検証が必要"}


def listing_sample(db: Session, listing: Listing, today: date) -> Sample:
    unit = db.get(Unit, listing.unit_id)
    b = db.get(Building, unit.building_id)
    age = max(0, today.year - b.built_ym.year - (1 if (today.month, today.day) < (b.built_ym.month, b.built_ym.day) else 0)) if b.built_ym else 10
    return Sample(b.nearest_station or "", float(walk_minutes(b.station_road_m) or 10), float(unit.area_sqm), float(age), float(unit.floor or 1),
                  is_rc(b.structure), layout_is_ldk(unit.layout))


def price_listings(db: Session, today: date) -> list[dict]:
    m = load_model(db)
    out = []
    rows = db.execute(select(Listing, Unit, Building).join(Unit, Unit.id == Listing.unit_id).join(Building, Building.id == Unit.building_id)
                      .where(Listing.kind == "rent", Listing.status.in_(("draft", "open", "paused", "applied")))
                      .order_by(Listing.listing_no)).all()
    for l, u, b in rows:
        s = listing_sample(db, l, today)
        e = estimate(m, s)
        dev = (l.rent_yen - e["estimate_yen"]) / e["estimate_yen"] if e["estimate_yen"] else 0.0
        verdict = "high" if dev > DEVIATION_ALERT else "low" if dev < -DEVIATION_ALERT else "fair"
        out.append({"listing_id": str(l.id), "listing_no": l.listing_no, "property": f"{b.name} {u.unit_no}", "status": l.status,
                    "layout": u.layout, "area_sqm": float(u.area_sqm), "walk_minutes": int(s.walk_minutes), "age_years": int(s.age_years),
                    "rent_yen": l.rent_yen, "deviation": round(dev, 4), "verdict": verdict, **e})
    return out


def scatter_points(db: Session) -> list[dict]:
    return [{"area_sqm": float(r.area_sqm), "rent_yen": int(r.rent_yen), "station": r.station}
            for r in db.execute(select(Comparable).order_by(Comparable.id)).scalars()]


def guard_finite(v: float) -> float:
    return v if math.isfinite(v) else 0.0
