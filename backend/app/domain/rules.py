"""業務ルール（純粋関数）。スキルの scripts/{walk_minutes,deadline_calc,reconcile_payments}.py と同じ考え方。

法令・規約に関わる数値は目安（要確認）。設定値として持ち、最新の法令・規約と宅建士の確認を経て使う。
"""
from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date, timedelta

# ---------------------------------------------------------------- 表示規約: 徒歩所要時間
METERS_PER_MINUTE = 80


def walk_minutes(road_meters: float | None) -> int | None:
    """道路距離 80m につき 1 分、1 分未満は切り上げ。"""
    if road_meters is None:
        return None
    if road_meters < 0:
        raise ValueError("距離は 0 以上")
    cm = round(road_meters * 100)
    return -(-cm // (METERS_PER_MINUTE * 100))


# ---------------------------------------------------------------- 媒介契約の期限（要確認）
REINS_DAYS = {"exclusive": 7, "exclusive_dedicated": 5}
REPORT_INTERVAL_DAYS = {"exclusive": 14, "exclusive_dedicated": 7}
MAX_EXCLUSIVE_MONTHS = 3


def reins_due(signed: date, kind: str, closed_weekdays: set[int], holidays: set[date]) -> date | None:
    """締結日の翌日から数え、休業日を除いて N 日目。一般媒介は登録義務なし（None）。"""
    n = REINS_DAYS.get(kind)
    if n is None:
        return None
    d, counted = signed, 0
    while counted < n:
        d += timedelta(days=1)
        if d.weekday() in closed_weekdays or d in holidays:
            continue
        counted += 1
    return d


def next_report_due(signed: date, kind: str, last_reported: date | None) -> date | None:
    step = REPORT_INTERVAL_DAYS.get(kind)
    if step is None:
        return None
    return (last_reported or signed) + timedelta(days=step)


def add_months(d: date, months: int) -> date:
    y, m = d.year + (d.month - 1 + months) // 12, (d.month - 1 + months) % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


# ---------------------------------------------------------------- 振込名義の正規化
_SMALL = str.maketrans("ァィゥェォッャュョヮ", "アイウエオツヤユヨワ")
_CORP = ["カブシキガイシヤ", "ユウゲンガイシヤ", "ゴウドウガイシヤ", "(カ)", "(ユ)", "(ド)", "カ)", "(カ", "ユ)", "(ユ"]


def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").upper()
    s = "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in s)
    s = s.translate(_SMALL)
    for w in _CORP:
        s = s.replace(w, "")
    return re.sub(r"[\s・.,\-‐ー()（）]", "", s)


def norm_phone(s: str | None) -> str | None:
    d = re.sub(r"\D", "", unicodedata.normalize("NFKC", s or ""))
    return d or None


def norm_email(s: str | None) -> str | None:
    return (s or "").strip().lower() or None


# ---------------------------------------------------------------- 日割り
def prorate(monthly_yen: int, days: int, days_in_month: int, rounding: str = "floor") -> int:
    if days >= days_in_month:
        return monthly_yen
    num = monthly_yen * days
    return num // days_in_month if rounding == "floor" else (num * 2 + days_in_month) // (2 * days_in_month)


# ---------------------------------------------------------------- 状態遷移（ここにないものは拒否）
LISTING_TRANSITIONS = {
    "draft": {"open", "withdrawn"},
    "open": {"paused", "applied", "withdrawn"},
    "paused": {"open", "withdrawn"},
    "applied": {"contracted", "open"},  # 申込キャンセルで募集中に戻す
    "contracted": set(),
    "withdrawn": set(),
}
DEAL_TRANSITIONS = {
    "new": {"contacted", "lost"},
    "contacted": {"viewing", "applying", "lost"},
    "viewing": {"applying", "contacted", "lost"},
    "applying": {"won", "viewing", "lost"},
    "won": set(),
    "lost": {"contacted"},
}
LISTING_LABELS = {"draft": "下書き", "open": "募集中", "paused": "一時停止", "applied": "申込あり", "contracted": "成約", "withdrawn": "募集終了"}
DEAL_LABELS = {"new": "反響", "contacted": "連絡済", "viewing": "内見", "applying": "申込", "won": "成約", "lost": "失注"}
PUBLISHED_STATUSES = {"open"}  # この状態のときだけポータルに掲載する


class InvalidTransition(ValueError):
    pass


def assert_transition(table: dict[str, set[str]], labels: dict[str, str], src: str, dst: str) -> None:
    if dst not in table.get(src, set()):
        raise InvalidTransition(f"{labels.get(src, src)} から {labels.get(dst, dst)} には変更できません")
