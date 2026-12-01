"""API の応答時間を計測する（標準ライブラリのみ）。

    python backend/tools/bench.py --base http://127.0.0.1:8400 --n 20 --label before

各エンドポイントを n 回呼び、中央値と p95（ミリ秒）、レスポンスの大きさを出す。
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import urllib.request

ENDPOINTS = ["/api/properties", "/api/dashboard", "/api/deals", "/api/insights/pricing", "/api/insights/marketing",
             "/api/invoices", "/api/bank/transactions", "/api/brokerage"]


def hit(base: str, path: str) -> tuple[float, int]:
    req = urllib.request.Request(base + path, headers={"X-User": "staff1", "Accept-Encoding": "gzip"})
    t = time.perf_counter()
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read()
    return (time.perf_counter() - t) * 1000, len(body)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8400")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--label", default="run")
    a = ap.parse_args()
    out = {}
    for p in ENDPOINTS:
        hit(a.base, p)  # ウォームアップ
        times, size = [], 0
        for _ in range(a.n):
            ms, size = hit(a.base, p)
            times.append(ms)
        times.sort()
        out[p] = {"p50_ms": round(statistics.median(times), 1), "p95_ms": round(times[int(0.95 * (len(times) - 1))], 1), "bytes": size}
        print(f"{p:32} p50 {out[p]['p50_ms']:8.1f} ms  p95 {out[p]['p95_ms']:8.1f} ms  {size:>8} bytes")
    print(json.dumps({"label": a.label, "results": out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
