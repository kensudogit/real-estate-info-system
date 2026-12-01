"""物件紹介文の生成。既定は外部 API を使わないテンプレート生成（fake）。AI_PROVIDER=claude で Claude を使う。

Claude は公式 SDK（anthropic）で呼び、JSON スキーマの構造化出力で受け取る。安全上の拒否（stop_reason=refusal）は
サーバー側フォールバック（fallbacks: "default"）で別モデルに回し、それでも拒否されたらエラーとして扱う。
生成文は必ず ad_rules.check で検査し、人が承認するまで掲載しない。
"""
from __future__ import annotations

import hashlib
import json
from typing import Protocol

COPY_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "catch_copy": {"type": "string"},
        "body": {"type": "string"},
        "highlights": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "catch_copy", "body", "highlights"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """あなたは日本の不動産仲介会社の広告担当者です。与えられた物件データだけを使って、ポータルサイトに載せる物件紹介文を書きます。

守ること:
- 物件データにない事実（周辺施設、設備、眺望、日当たり、リフォーム歴など）や数値を書かない。書けることが少なければ短くてよい。
- 金額・面積・徒歩分数・築年数は、データの値をそのまま書く。徒歩分数は与えられた値を使い、自分で計算しない。
- 「完全」「絶対」「日本一」「最高」「格安」「激安」「抜群」「厳選」など、客観的な根拠がなければ使えない用語を使わない。
- 最後に「取引態様：○○」をデータどおりに書く。
- title は 30 文字以内、catch_copy は 40 文字以内、body は 200〜350 文字、highlights は 3〜5 個の短い箇条書き。"""


REPLY_SCHEMA = {
    "type": "object",
    "properties": {"subject": {"type": "string"}, "body": {"type": "string"}},
    "required": ["subject", "body"],
    "additionalProperties": False,
}

REPLY_PROMPT = """あなたは日本の賃貸仲介会社の営業担当者です。ポータルサイト経由の反響（問い合わせ）に送る、最初の返信メールの下書きを書きます。

守ること:
- 与えられたデータ（顧客名・問い合わせ物件・募集状況・おすすめ物件）だけを使う。データにない事実（設備・周辺環境・空室の保証・値引き）を書かない。
- 金額はデータの値をそのまま「○○,○○○円」で書く。おすすめ物件は名前・間取り・賃料だけを書き、徒歩分数や面積は書かない。
- 募集状況が open 以外（申込あり・成約済み・停止中）の物件を「ご案内できます」と書かない。その場合はおすすめ物件を案内する。
- 「完全」「絶対」「最高」「格安」「激安」「お買い得」など、根拠のない用語を使わない。
- 内見の候補日を 2〜3 つ尋ね、最後に担当者名で締める。丁寧で簡潔に（本文 250〜450 文字）。subject は 30 文字以内。"""

SOURCE_LABEL = {"suumo": "SUUMO", "homes": "LIFULL HOME'S", "athome": "at home", "web": "自社サイト", "phone": "お電話", "walk_in": "ご来店"}


class CopyGenerator(Protocol):
    name: str

    def generate(self, facts: dict) -> dict: ...

    def generate_reply(self, ctx: dict) -> dict: ...


class TemplateGenerator:
    """外部 API を使わない生成（PoC の既定・テスト用）。データの値だけで文を組み立てる。"""

    name = "template"

    def generate(self, facts: dict) -> dict:
        tt = {"seller": "売主", "agent": "代理", "broker": "媒介"}.get(facts["transaction_type"], "媒介")
        v = int(hashlib.sha256(facts["listing_no"].encode()).hexdigest(), 16) % 3  # 物件ごとに書き出しを変える
        lead = ["駅から歩いて通える", "落ち着いた住環境の", "使いやすい間取りの"][v]
        price = f"賃料 {facts['rent_yen']:,}円" if facts.get("rent_yen") else f"価格 {facts['price_yen']:,}円"
        fee = f"（共益費 {facts['common_fee_yen']:,}円）" if facts.get("common_fee_yen") else ""
        walk = f"{facts['station']}から徒歩{facts['walk_minutes']}分" if facts.get("walk_minutes") is not None else facts.get("station", "")
        title = f"{facts['building']} {facts['layout']}｜{walk}"[:30]
        deposit = "敷金なし" if not facts.get("deposit_yen") else f"敷金 {facts['deposit_yen']:,}円"
        key = "礼金なし" if not facts.get("key_money_yen") else f"礼金 {facts['key_money_yen']:,}円"
        body = (f"{lead}{facts['layout']}のお部屋です。{facts['building']}の{facts['floor']}階、専有面積{facts['area_sqm']}㎡。"
                f"{walk}。{facts['structure']}造、築{facts['age_years']}年。{price}{fee}、{deposit}、{key}。"
                f"内見のご希望はお気軽にお問い合わせください。取引態様：{tt}")
        return {"title": title, "catch_copy": f"{walk}・{facts['layout']} {facts['area_sqm']}㎡"[:40], "body": body,
                "highlights": [walk, f"{facts['layout']}・{facts['area_sqm']}㎡", f"{facts['floor']}階", f"{deposit}・{key}"]}

    def generate_reply(self, ctx: dict) -> dict:
        f = ctx.get("listing")
        src = SOURCE_LABEL.get(ctx.get("source") or "", "ポータルサイト")
        lines = [f"{ctx['customer_name']} 様", ""]
        if f:
            lines.append(f"この度は{src}より「{f['building']} {f['layout']}」へお問い合わせいただき、誠にありがとうございます。")
        else:
            lines.append(f"この度は{src}よりお問い合わせいただき、誠にありがとうございます。")
        lines.append(f"担当の{ctx['staff_name']}と申します。")
        lines.append("")
        if f and ctx.get("listing_status") == "open":
            lines.append(f"お問い合わせの物件は、現在ご案内が可能です（賃料 {f['rent_yen']:,}円）。")
        elif f:
            lines.append("お問い合わせの物件は、あいにく現在お申し込みが入っております（または募集を停止しております）。")
        recs = ctx.get("recommendations") or []
        if recs:
            lines.append("ご希望に近い条件の物件もございますので、あわせてご案内いたします。")
            lines += [f"・{r['property']}（{r['layout']}、賃料 {r['rent_yen']:,}円）" for r in recs[:3]]
        lines += ["", "内見をご希望の場合は、ご都合のよい日時を 2〜3 候補お知らせください。こちらで調整いたします。",
                  "ご不明な点がございましたら、お気軽にご返信ください。", "", f"担当：{ctx['staff_name']}"]
        subject = f"【{f['building']}】お問い合わせありがとうございます" if f else "お問い合わせありがとうございます"
        return {"subject": subject[:30], "body": "\n".join(lines)}


class ClaudeGenerator:
    name = "claude-opus-5-5"

    def __init__(self):
        import anthropic  # 遅延 import（fake モードでは不要）

        self._anthropic = anthropic
        self.client = anthropic.Anthropic()  # 認証は環境（ANTHROPIC_API_KEY など）から

    def generate(self, facts: dict) -> dict:
        return self._structured(SYSTEM_PROMPT, COPY_SCHEMA, "物件データ（JSON）:\n" + json.dumps(facts, ensure_ascii=False))

    def generate_reply(self, ctx: dict) -> dict:
        return self._structured(REPLY_PROMPT, REPLY_SCHEMA, "反響データ（JSON）:\n" + json.dumps(ctx, ensure_ascii=False))

    def _structured(self, system: str, schema: dict, user_text: str) -> dict:
        a = self._anthropic
        try:
            resp = self.client.beta.messages.create(
                model="claude-opus-5-5",
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
                system=system,
                messages=[{"role": "user", "content": user_text}],
            )
        except a.RateLimitError as e:
            raise GenerationError("混み合っています。しばらくしてから再度お試しください", retryable=True) from e
        except a.APIStatusError as e:
            raise GenerationError(f"AI の呼び出しに失敗しました（{e.status_code}）", retryable=e.status_code >= 500) from e
        except a.APIConnectionError as e:
            raise GenerationError("AI に接続できませんでした", retryable=True) from e
        if resp.stop_reason == "refusal":
            raise GenerationError("AI が生成を断りました。テンプレート生成を使ってください", retryable=False)
        text = next((b.text for b in resp.content if b.type == "text"), None)
        if not text:
            raise GenerationError("AI の応答が空でした", retryable=True)
        data = json.loads(text)
        data["model"] = resp.model
        return data


class GenerationError(Exception):
    def __init__(self, message: str, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


_gen: CopyGenerator | None = None


def get_generator() -> CopyGenerator:
    global _gen
    if _gen is None:
        from app.config import get_settings

        _gen = ClaudeGenerator() if get_settings().ai_provider == "claude" else TemplateGenerator()
    return _gen


def set_generator(g: CopyGenerator | None) -> None:
    global _gen
    _gen = g
