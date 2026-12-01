from datetime import date

import pytest

from app.domain.rules import add_months, norm_name, next_report_due, prorate, reins_due, walk_minutes


@pytest.mark.parametrize("m,expected", [(0, 0), (1, 1), (80, 1), (80.01, 2), (160, 2), (241, 4), (520, 7), (960, 12), (1200, 15)])
def test_walk_minutes_80m_per_minute_rounded_up(m, expected):
    assert walk_minutes(m) == expected


def test_reins_due_skips_closed_days_and_holidays():
    hol = {date(2026, 12, 29), date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2), date(2027, 1, 3)}
    assert reins_due(date(2026, 12, 25), "exclusive", {2}, hol) == date(2027, 1, 8)
    assert reins_due(date(2026, 12, 25), "exclusive_dedicated", {2}, hol) == date(2027, 1, 5)
    assert reins_due(date(2026, 12, 25), "general", {2}, hol) is None
    assert reins_due(date(2026, 3, 1), "exclusive", set(), set()) == date(2026, 3, 8)


def test_report_interval_and_month_math():
    assert next_report_due(date(2026, 1, 1), "exclusive", None) == date(2026, 1, 15)
    assert next_report_due(date(2026, 1, 1), "exclusive_dedicated", date(2026, 1, 10)) == date(2026, 1, 17)
    assert next_report_due(date(2026, 1, 1), "general", None) is None
    assert add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)
    assert add_months(date(2027, 11, 30), 3) == date(2028, 2, 29)  # うるう年


def test_prorate_floor_and_round():
    assert prorate(98000, 16, 31) == 50580          # 98000*16/31 = 50580.6 → 切捨て
    assert prorate(98000, 16, 31, "round") == 50581
    assert prorate(100000, 29, 29) == 100000         # 2028 年 2 月（うるう年）の全日
    assert prorate(100000, 15, 29) == 51724


def test_payer_name_normalization():
    assert norm_name("ｶ)ｻﾝﾌﾟﾙｼｮｳｼﾞ") == norm_name("カ）サンプルシヨウジ")
    assert norm_name("ﾔﾏﾀﾞ ﾀﾛｳ") == norm_name("やまだ たろう") == norm_name("ヤマダタロウ")


def test_database_url_from_railway_uses_psycopg_driver():
    from app.config import Settings

    assert Settings(database_url="postgresql://u:p@h:5432/d").database_url == "postgresql+psycopg://u:p@h:5432/d"
    assert Settings(database_url="postgres://u:p@h:5432/d").database_url == "postgresql+psycopg://u:p@h:5432/d"
    assert Settings(database_url="postgresql+psycopg://u:p@h/d").database_url == "postgresql+psycopg://u:p@h/d"


def test_api_socket_accepts_ipv4_and_ipv6():
    """Railway の内部ネットワーク（IPv6）とローカル（IPv4）の両方から API に接続できる。"""
    import socket

    import pytest

    from app.serve import dual_stack_socket

    s = dual_stack_socket(0)
    if s is None:
        pytest.skip("この環境では IPv6 が使えない（0.0.0.0 で待ち受ける）")
    port = s.getsockname()[1]
    try:
        for family, addr in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
            with socket.socket(family, socket.SOCK_STREAM) as c:
                c.settimeout(2)
                c.connect((addr, port))
    finally:
        s.close()
