"""ポータル入稿のアダプタ。各社の入稿仕様・API の有無は要確認（OPEN）のため、PoC は fake だけ。

fake は DB の fake_portal_items に掲載状態を書く（api と worker の別プロセスから同じ状態が見える）。
"""
from __future__ import annotations

from typing import Protocol

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import FakePortalItem


class PortalError(Exception):
    def __init__(self, retryable: bool, message: str):
        super().__init__(message)
        self.retryable = retryable


class PortalClient(Protocol):
    def publish(self, db: Session, portal: str, listing_no: str, payload: dict) -> None: ...
    def withdraw(self, db: Session, portal: str, listing_no: str) -> None: ...


class FakePortal:
    def __init__(self, fail_times: dict[str, int] | None = None):
        self.fail_times = dict(fail_times or {})  # portal -> 失敗させる回数（テスト用）
        self.calls: list[tuple[str, str, str]] = []

    def _maybe_fail(self, portal: str) -> None:
        if self.fail_times.get(portal, 0) > 0:
            self.fail_times[portal] -= 1
            raise PortalError(True, f"{portal}: 503 (fake)")

    def publish(self, db: Session, portal: str, listing_no: str, payload: dict) -> None:
        self.calls.append(("publish", portal, listing_no))
        self._maybe_fail(portal)
        db.execute(insert(FakePortalItem).values(portal=portal, listing_no=listing_no, published=True, payload=payload)
                   .on_conflict_do_update(index_elements=["portal", "listing_no"], set_={"published": True, "payload": payload}))

    def withdraw(self, db: Session, portal: str, listing_no: str) -> None:
        self.calls.append(("withdraw", portal, listing_no))
        self._maybe_fail(portal)
        item = db.get(FakePortalItem, (portal, listing_no))
        if item is not None:
            item.published = False


_client: PortalClient | None = None


def get_portal() -> PortalClient:
    global _client
    if _client is None:
        _client = FakePortal()
    return _client


def set_portal(client: PortalClient | None) -> None:
    global _client
    _client = client
