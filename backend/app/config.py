from __future__ import annotations

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://estate:estate@localhost:5460/estate"
    portal_mode: str = "fake"          # fake のみ（各社の入稿仕様は要確認。OPEN）
    seed_demo_data: bool = True
    worker_poll_seconds: float = 1.0
    portal_retry_limit: int = 5
    portal_backoff_scale: float = 1.0  # 再試行の待ち時間の倍率（テストは 0）
    proration_rounding: str = "floor"  # 日割りの端数処理: floor / round
    overdue_grace_days: int = 0
    ai_provider: str = "template"      # template（外部 API なし）/ claude（ANTHROPIC_API_KEY 等が必要）

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        """Railway・Heroku 形式（postgres:// / postgresql://）を、使っているドライバ（psycopg 3）の形式にそろえる。"""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
