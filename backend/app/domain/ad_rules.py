"""広告表現のチェック（不動産の表示に関する公正競争規約の考え方を参考にした機械チェック）。

- 特定用語（根拠なく使えない言葉）: 完全・絶対・日本一・最高・格安 など
- 物件データと矛盾する数値（賃料・面積・徒歩分数など）、データにない数値
- 必須の表示（取引態様、賃料・価格）
- 「新築」の誤用（築 1 年以上）

用語リストは目安。最新の規約・施行規則で確認し、最終判断は宅建士が行う（要確認）。
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass

# 根拠がなければ使えない用語（表示規約の「特定用語」の例）。誤検出を避けるための例外を併記
BANNED_TERMS = {
    "完全": [], "完ぺき": [], "完璧": [], "絶対": [], "万全": [], "日本一": [], "日本初": [], "業界一": [], "当社だけ": [],
    "抜群": [], "特選": [], "厳選": [], "最高": [], "最高級": [], "最上級": [], "格安": [], "激安": [], "掘出": [], "掘り出し": [],
    "破格": [], "投売り": [], "投げ売り": [], "買得": [], "お買い得": [], "超": ["超高層"],
}
TRANSACTION_LABEL = {"seller": "売主", "agent": "代理", "broker": "媒介"}


@dataclass
class Issue:
    severity: str  # high（承認不可）/ medium（確認推奨）
    code: str
    message: str
    excerpt: str | None = None


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKC", s or "")


def check(text: str, facts: dict) -> list[dict]:
    t = _norm(text)
    issues: list[Issue] = []
    for term, allowed in BANNED_TERMS.items():
        for m in re.finditer(re.escape(term), t):
            ctx = t[max(0, m.start() - 2): m.end() + 3]
            if any(a in ctx for a in allowed):
                continue
            issues.append(Issue("high", "BANNED_TERM", f"「{term}」は客観的な根拠がない限り使えない用語です", t[max(0, m.start() - 8): m.end() + 8]))
            break

    allowed_yen = {v for k, v in facts.items() if k.endswith("_yen") and v}
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*(万円|円)", t):
        v = float(m.group(1).replace(",", "")) * (10000 if m.group(2) == "万円" else 1)
        if allowed_yen and not any(abs(v - a) < 1 for a in allowed_yen):
            issues.append(Issue("high", "PRICE_MISMATCH", "物件データと一致しない金額があります", m.group(0)))
    for m in re.finditer(r"徒歩\s*(\d+)\s*分", t):
        if facts.get("walk_minutes") is not None and int(m.group(1)) != facts["walk_minutes"]:
            issues.append(Issue("high", "WALK_MISMATCH", f"徒歩分数は {facts['walk_minutes']} 分です（道路距離 80m=1分・切上げ）", m.group(0)))
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(㎡|m2|平米)", t):
        if facts.get("area_sqm") is not None and abs(float(m.group(1)) - facts["area_sqm"]) > 0.05:
            issues.append(Issue("high", "AREA_MISMATCH", f"専有面積は {facts['area_sqm']}㎡ です", m.group(0)))
    for m in re.finditer(r"築\s*(\d+)\s*年", t):
        if facts.get("age_years") is not None and int(m.group(1)) != facts["age_years"]:
            issues.append(Issue("high", "AGE_MISMATCH", f"築年数は {facts['age_years']} 年です", m.group(0)))
    if "新築" in t and (facts.get("age_years") or 0) >= 1:
        issues.append(Issue("high", "NOT_NEW", "築 1 年以上の物件に「新築」は使えません", "新築"))

    tt = TRANSACTION_LABEL.get(facts.get("transaction_type", ""), "")
    if tt and f"取引態様" not in t:
        issues.append(Issue("medium", "MISSING_TRANSACTION_TYPE", f"取引態様（{tt}）の表示がありません"))
    price = facts.get("rent_yen") or facts.get("price_yen")
    if price and not re.search(r"\d[\d,]*\s*(万円|円)", t):
        issues.append(Issue("medium", "MISSING_PRICE", "賃料・価格の表示がありません"))
    return [asdict(i) for i in issues]


def has_blocking(issues: list[dict]) -> bool:
    return any(i["severity"] == "high" for i in issues)
