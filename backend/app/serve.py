"""API の起動。ホスティング（Railway など）が渡す PORT で待ち受ける。

Railway の内部ネットワーク（サービス間の通信）は IPv6 のため、IPv6 が使える環境では IPv6 と IPv4 の両方を受ける
デュアルスタックのソケットを自前で作って uvicorn に渡す（uvicorn に host="::" を渡すと asyncio が IPv6 専用にしてしまい、
IPv4 からの接続が拒否される）。IPv6 が無効な環境（多くのローカル Docker）では 0.0.0.0 にする。HOST を指定すればそれを優先する。
"""
from __future__ import annotations

import os
import socket

import uvicorn


def dual_stack_socket(port: int) -> socket.socket | None:
    """IPv6 と IPv4 の両方を受けるソケット。IPv6 が使えなければ None。"""
    try:
        s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    except OSError:
        return None
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        s.bind(("::", port))
        s.listen(2048)
        s.set_inheritable(True)
        return s
    except OSError:
        s.close()
        return None


def main() -> None:
    port = int(os.environ.get("PORT", "8400"))
    common = {"proxy_headers": True, "forwarded_allow_ips": "*"}
    host = os.environ.get("HOST")
    if host:
        uvicorn.run("app.main:app", host=host, port=port, **common)
        return
    sock = dual_stack_socket(port)
    if sock is not None:
        print(f"listening on [::]:{port} (IPv6 + IPv4)", flush=True)
        uvicorn.run("app.main:app", fd=sock.fileno(), **common)
    else:
        uvicorn.run("app.main:app", host="0.0.0.0", port=port, **common)


if __name__ == "__main__":
    main()
