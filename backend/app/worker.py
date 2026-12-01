"""ワーカー: python -m app.worker   ポータル同期ジョブを処理する（取り下げを含む）。"""
from __future__ import annotations

import logging
import time

from app.adapters.portal import get_portal
from app.config import get_settings
from app.db import init_db, session_factory
from app.services.listings import run_portal_jobs

log = logging.getLogger("worker")


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    init_db()
    sf = session_factory()
    while True:
        try:
            with sf() as db:
                n = run_portal_jobs(db, get_portal())
            if n:
                log.info("portal jobs processed: %s", n)
        except Exception:  # noqa: BLE001
            log.exception("worker loop failed")
        time.sleep(get_settings().worker_poll_seconds)


if __name__ == "__main__":
    main()
