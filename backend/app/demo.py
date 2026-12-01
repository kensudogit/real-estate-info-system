"""架空の初期データとデモ用データ。実在の物件・人物・会社ではない。"""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.portal import FakePortal, get_portal
from app.models import (
    Building, Comparable, Customer, Deal, FakePortalItem, Inquiry, Lease, Listing, Owner, PortalPosting, Store, Unit, User,
)
from app.services import brokerage, listings, money

BUILDINGS = [
    # no, name, address, structure, built, station, road_m, owner_idx, units[(no, floor, area, layout)]
    ("B001", "架空ハイツ桜町", "東京都架空区桜町1-2-3", "RC", date(2012, 3, 1), "桜町駅", 520, 0,
     [("101", 1, 25.5, "1K"), ("102", 1, 25.5, "1K"), ("201", 2, 40.2, "1LDK"), ("202", 2, 40.2, "1LDK")]),
    ("B002", "サンプルレジデンス緑ヶ丘", "東京都架空区緑ヶ丘4-5-6", "SRC", date(2019, 9, 1), "緑ヶ丘駅", 241, 1,
     [("301", 3, 55.0, "2LDK"), ("302", 3, 30.1, "1DK"), ("501", 5, 68.4, "3LDK")]),
    ("B003", "デモコート港南", "東京都架空区港南7-8-9", "木造", date(2005, 4, 1), "港南駅", 960, 2,
     [("A", 1, 33.0, "2K"), ("B", 2, 33.0, "2K")]),
    ("B004", "モデル戸建 若葉台", "東京都架空区若葉台2-1-1", "木造", date(2015, 6, 1), "若葉台駅", 1200, None,
     [("戸建", 1, 98.5, "4LDK")]),
]
# building, unit, kind, status, rent/price, common, deposit, key
LISTINGS = [
    ("B001", "102", "rent", "open", 78000, 3000, 78000, 0),
    ("B001", "202", "rent", "open", 99000, 5000, 99000, 99000),  # 相場より安い例
    ("B002", "302", "rent", "applied", 98000, 6000, 98000, 98000),
    ("B003", "B", "rent", "open", 69000, 2000, 0, 0),
    ("B002", "501", "rent", "paused", 235000, 10000, 235000, 0),  # 相場より高い例（反響がなく停止中）
    ("B001", "101", "rent", "contracted", 76000, 3000, 76000, 0),
    ("B004", "戸建", "sale", "open", 48_800_000, 0, 0, 0),
]
OWNERS = [("架空不動産オーナーA", 500), ("サンプル資産管理（オーナーB）", 450), ("デモ商事（オーナーC）", 500)]
# lease_no, building, unit, tenant, payer kana, start, end, rent, common, parking, owner_idx
LEASES = [
    ("L-0001", "B001", "101", "山田 太郎（架空）", "ヤマダ タロウ", date(2025, 4, 1), date(2027, 3, 31), 76000, 3000, 0, 0),
    ("L-0002", "B001", "201", "株式会社サンプル商事（架空）", "カ）サンプルシヨウジ", date(2024, 10, 1), date(2026, 9, 30) + timedelta(days=730), 108000, 5000, 15000, 0),
    ("L-0003", "B002", "301", "鈴木 花子（架空）", "スズキ ハナコ", date(2025, 7, 1), date(2027, 6, 30), 165000, 8000, 22000, 1),
    ("L-0004", "B003", "A", "田中 一郎（架空）", "タナカ イチロウ", date(2024, 2, 1), date(2028, 1, 31), 67000, 2000, 0, 2),
    ("L-0005", "B002", "302", "佐藤 次郎（架空）", "サトウ ジロウ", date(2026, 12, 16), date(2028, 12, 15), 98000, 6000, 0, 1),
]
USERS = [("admin1", "店長（架空）", "admin", None), ("staff1", "営業 佐々木（架空）", "staff", None),
         ("staff2", "管理 田村（架空）", "staff", None), ("owner1", "オーナーA（架空）", "owner", 0), ("owner2", "オーナーB（架空）", "owner", 1)]
DEALS = [
    ("高橋 美咲（架空）", "タカハシ ミサキ", "090-1111-0001", "misaki@example.jp", "R-B001-102", "suumo", "new", 50),
    ("伊藤 健（架空）", "イトウ ケン", "090-1111-0002", "ken@example.jp", "R-B001-202", "homes", "contacted", 600),
    ("渡辺 彩（架空）", "ワタナベ アヤ", "090-1111-0003", None, "R-B003-B", "athome", "viewing", 1500),
    ("中村 翔（架空）", "ナカムラ ショウ", "090-1111-0004", "sho@example.jp", "R-B002-302", "suumo", "applying", 3000),
    ("小林 由美（架空）", "コバヤシ ユミ", "090-1111-0005", None, "S-B004-戸建", "web", "contacted", 4000),
    ("高橋 美咲（架空）", "タカハシ ミサキ", "09011110001", None, "R-B003-B", "web", "new", 20),  # 同一人物の可能性（名寄せ候補）
]


def listing_no(b: str, u: str, kind: str) -> str:
    return f"{'R' if kind == 'rent' else 'S'}-{b}-{u}"


def seed(db: Session, today: date | None = None) -> None:
    if db.execute(select(Store).limit(1)).first():
        return
    today = today or date(2026, 12, 1)
    store = Store(name="本店（架空）", closed_weekdays=[2], holidays=[date(2026, 12, 29) + timedelta(days=i) for i in range(6)])
    db.add(store)
    owners = [Owner(name=n, fee_rate_bp=bp) for n, bp in OWNERS]
    db.add_all(owners)
    db.flush()
    for login, name, role, oi in USERS:
        db.add(User(login=login, display_name=name, role=role, owner_id=owners[oi].id if oi is not None else None))
    units: dict[tuple[str, str], Unit] = {}
    for no, name, addr, st, built, station, road, oi, us in BUILDINGS:
        b = Building(building_no=no, name=name, address=addr, structure=st, built_ym=built, nearest_station=station,
                     station_road_m=road, owner_id=owners[oi].id if oi is not None else None)
        db.add(b)
        db.flush()
        for uno, floor, area, layout in us:
            u = Unit(building_id=b.id, unit_no=uno, floor=floor, area_sqm=area, layout=layout)
            db.add(u)
            units[(no, uno)] = u
    db.flush()
    lmap: dict[str, Listing] = {}
    for b, u, kind, status, amount, common, dep, key in LISTINGS:
        l = Listing(listing_no=listing_no(b, u, kind), unit_id=units[(b, u)].id, kind=kind, status="draft",
                    rent_yen=amount if kind == "rent" else None, price_yen=amount if kind == "sale" else None,
                    common_fee_yen=common, deposit_yen=dep, key_money_yen=key, transaction_type="broker")
        db.add(l)
        db.flush()
        lmap[l.listing_no] = l
        # draft → open で掲載し、その後の状態へ（成約・申込は自動で取り下げ）
        listings.transition(db, l, "open", l.version, "seed")
        if status in ("applied", "contracted"):
            listings.transition(db, l, "applied", l.version, "seed")
        if status == "contracted":
            listings.transition(db, l, "contracted", l.version, "seed")
        if status == "paused":
            listings.transition(db, l, "paused", l.version, "seed")
    db.commit()
    listings.run_portal_jobs(db, get_portal() if isinstance(get_portal(), FakePortal) else FakePortal())
    # 取り下げに失敗して掲載が残っている例（おとり広告リスクの検知デモ）
    risky = lmap["R-B001-101"]
    db.merge(FakePortalItem(portal="homes", listing_no=risky.listing_no, published=True, payload={"demo": True}))
    p = db.execute(select(PortalPosting).where(PortalPosting.listing_id == risky.id, PortalPosting.portal == "homes")).scalar_one()
    p.actual_state, p.last_error = "error", "homes: 503 (fake)"
    p.requested_at = datetime.now(timezone.utc) - timedelta(hours=3)

    # 媒介契約（売買）
    sale = lmap["S-B004-戸建"]
    brokerage.create(db, listing=sale, store=store, client_name="売主 木村（架空）", kind="exclusive",
                     signed_on=today - timedelta(days=5), expires_on=today - timedelta(days=5) + timedelta(days=89), actor="seed")
    # 賃貸借契約と請求
    for no, b, u, tenant, kana, start, end, rent, common, parking, oi in LEASES:
        db.add(Lease(lease_no=no, unit_id=units[(b, u)].id, owner_id=owners[oi].id, tenant_name=tenant, payer_name_kana=kana,
                     status="active" if start <= today else "signed", starts_on=start, ends_on=end, rent_yen=rent,
                     common_fee_yen=common, parking_yen=parking, deposit_yen=rent, due_day=27))
    db.flush()
    money.run_billing(db, today.replace(day=1), "seed")
    money.run_billing(db, (today.replace(day=1) + timedelta(days=32)).replace(day=1), "seed")
    # 反響・追客
    now = datetime.now(timezone.utc)
    for name, kana, phone, email, lno, src, stage, minutes_ago in DEALS:
        from app.domain.rules import norm_email, norm_phone

        c = Customer(name=name, name_kana=kana, phone_norm=norm_phone(phone), email_norm=norm_email(email))
        db.add(c)
        db.flush()
        d = Deal(customer_id=c.id, listing_id=lmap[lno].id, stage=stage, reached_stage=stage, assignee="staff1",
                 received_at=now - timedelta(minutes=minutes_ago), next_contact_on=today + timedelta(days=minutes_ago % 3),
                 first_contacted_at=None if stage == "new" else now - timedelta(minutes=minutes_ago - 10))
        db.add(d)
        db.flush()
        db.add(Inquiry(deal_id=d.id, source=src, source_message_id=None))
    seed_comparables(db, today)
    seed_history(db, list(lmap.values()))
    seed_decisions(db)
    db.commit()


# ---------------------------------------------------------------- 分析用の架空データ（決定論的に生成）
STATION_BASE = {"桜町駅": 26000, "緑ヶ丘駅": 34000, "港南駅": 18000, "若葉台駅": 14000}


def seed_comparables(db: Session, today: date, n: int = 240) -> None:
    """過去の成約事例。賃料 = 駅の基準 + 面積・徒歩・築年・階・構造・間取りの効果 + ノイズ（約 4.5%）。"""
    rnd = random.Random(7)
    for _ in range(n):
        station = rnd.choice(list(STATION_BASE))
        area = round(rnd.uniform(18, 75), 1)
        ldk = 1 if area > 35 and rnd.random() < 0.8 else 0
        walk, age, floor = rnd.randint(1, 20), rnd.randint(0, 40), rnd.randint(1, 12)
        rc = 1 if rnd.random() < 0.7 else 0
        rent = (STATION_BASE[station] + 2300 * area - 1100 * walk - 650 * age + 700 * floor + 7000 * rc + 9000 * ldk) * (1 + rnd.gauss(0, 0.045))
        db.add(Comparable(station=station, walk_minutes=walk, area_sqm=area, layout=("1LDK" if area < 50 else "2LDK") if ldk else ("1K" if area < 30 else "2DK"),
                          age_years=age, floor=floor, structure="RC" if rc else "木造", rent_yen=int(round(rent / 500) * 500),
                          contracted_on=today - timedelta(days=rnd.randint(10, 730))))


SOURCE_MIX = [("suumo", 0.35), ("homes", 0.25), ("athome", 0.15), ("web", 0.15), ("phone", 0.10)]
VIEW_BASE = {"suumo": 0.35, "homes": 0.30, "athome": 0.28, "web": 0.45, "phone": 0.55}
RESP_FACTOR = [(15, 1.35), (60, 1.1), (1440, 0.8), (10**9, 0.5)]


def seed_history(db: Session, listings_: list[Listing], n: int = 160) -> None:
    """過去 4 か月の反響と結果。対応が速いほど内見に進みやすい、という仮定で生成した架空データ。"""
    rnd = random.Random(11)
    now = datetime.now(timezone.utc)
    rent = [l for l in listings_ if l.kind == "rent"]
    for i in range(n):
        src = rnd.choices([s for s, _ in SOURCE_MIX], [w for _, w in SOURCE_MIX])[0]
        received = now - timedelta(days=rnd.randint(22, 115), minutes=rnd.randint(0, 600))
        resp = rnd.choice([rnd.uniform(2, 15), rnd.uniform(15, 60), rnd.uniform(60, 1440), rnd.uniform(1440, 4000)])
        factor = next(f for lim, f in RESP_FACTOR if resp < lim)
        reached = "contacted"
        if rnd.random() < min(0.95, VIEW_BASE[src] * factor):
            reached = "viewing"
            if rnd.random() < 0.5:
                reached = "applying"
                if rnd.random() < 0.7:
                    reached = "won"
        c = Customer(name=f"過去顧客 H{i:03d}（架空）")
        db.add(c)
        db.flush()
        d = Deal(customer_id=c.id, listing_id=rnd.choice(rent).id, stage="won" if reached == "won" else "lost", reached_stage=reached,
                 lost_reason=None if reached == "won" else rnd.choice(["他社で決定", "条件不一致", "連絡不通", "検討中止"]),
                 assignee=rnd.choice(["staff1", "staff2"]), received_at=received, first_contacted_at=received + timedelta(minutes=resp),
                 closed_at=received + timedelta(days=rnd.randint(1, 6)))
        db.add(d)
        db.flush()
        db.add(Inquiry(deal_id=d.id, source=src, source_message_id=None))


def seed_decisions(db: Session, weeks: int = 8) -> None:
    """過去 8 週間の判断データ（架空）。導入初期は修正・不採用が多く、徐々にそのまま採用が増える想定。"""
    from app.models import AiDecision
    from app.services.match import W_AMOUNT, W_DATE, W_NAME

    rnd = random.Random(23)
    now = datetime.now(timezone.utc)

    def at(week: int) -> datetime:  # week=0 が最も古い週
        return now - timedelta(days=7 * (weeks - week) - rnd.randint(0, 6), hours=rnd.randint(0, 9))

    for i in range(36):  # 消込: 担当者が選んだ請求（名義の近さが効く、という判断の傾向）
        cands = []
        for j in range(3):
            right = j == 0
            name = rnd.uniform(0.75, 1.0) if right else rnd.uniform(0.0, 0.45)
            amount = rnd.uniform(0.6, 1.0) if right or rnd.random() < 0.5 else rnd.uniform(0.0, 0.6)
            when = rnd.uniform(0.3, 1.0)
            cands.append({"invoice_id": f"demo-{i}-{j}", "invoice_no": f"INV-DEMO-{i:02d}{j}",
                          "features": [round(name, 4), round(amount, 4), round(when, 4)]})
        score = lambda c: W_NAME * c["features"][0] + W_AMOUNT * c["features"][1] + W_DATE * c["features"][2]  # noqa: E731
        ranked = sorted(cands, key=score, reverse=True)
        for c in ranked:
            c["score"] = round(score(c) * 100)
        chosen = "demo-%d-0" % i if rnd.random() > 0.08 else None
        rank = next((k + 1 for k, c in enumerate(ranked) if c["invoice_id"] == chosen), None)
        db.add(AiDecision(kind="match", ref=f"demo-txn-{i}", actor=rnd.choice(["staff1", "staff2"]), decided_at=at(i * weeks // 36),
                          outcome="accepted" if rank == 1 else "modified" if rank else "rejected",
                          reason=None if rank else "候補にない請求を選んだ",
                          suggestion={"candidates": ranked, "chosen_rank": rank}, final={"invoice_id": chosen or "other"}))
    for w in range(weeks):  # 返信・紹介文・賃料・督促: 週を追うごとに修正量が減る
        maturity = w / (weeks - 1)
        for kind, n, base in (("reply", 4, 0.35), ("copy", 2, 0.30), ("dunning", 1, 0.15)):
            for _ in range(n):
                if rnd.random() < 0.25 * (1 - maturity) + 0.04:
                    db.add(AiDecision(kind=kind, ref=f"demo-{kind}", actor="staff1", decided_at=at(w), outcome="rejected",
                                      reason=rnd.choice(["提案が合っていない", "自分で書いた方が早い", "情報が足りない"]), suggestion={}))
                    continue
                ratio = max(0.0, rnd.gauss(base * (1 - 0.75 * maturity), 0.05))
                db.add(AiDecision(kind=kind, ref=f"demo-{kind}", actor=rnd.choice(["staff1", "staff2"]), decided_at=at(w),
                                  outcome="accepted" if ratio < 0.05 else "modified", edit_ratio=round(min(ratio, 1.0), 4), suggestion={}))
        if w % 2 == 1:
            est = rnd.randint(70, 120) * 1000
            final = est if rnd.random() < 0.6 else est + rnd.choice([-2000, -1000, 1000, 2000])
            db.add(AiDecision(kind="price", ref="demo-price", actor="admin1", decided_at=at(w), outcome="accepted" if final == est else "modified",
                              suggestion={"estimate_yen": est}, final={"rent_yen": final}))
        db.add(AiDecision(kind="queue", ref=f"demo-queue-{w}", actor="staff2", decided_at=at(w), outcome="dismissed",
                          reason=rnd.choice(["今日は対応できない", "対応済み（システム外で）", "提案が合っていない"]), suggestion={"item_kind": "followup"}))


DEMO_BANK_CSV = """txn_date,amount_yen,payer_name,ref
2026-11-25,79000,ﾔﾏﾀﾞ ﾀﾛｳ,0001
2026-11-26,128000,ｶ)ｻﾝﾌﾟﾙｼｮｳｼﾞ,0002
2026-11-27,390000,スズキハナコ,0003
2026-11-27,67000,タナカイチロウ,0004
2026-11-27,50000,ｷﾑﾗ ﾖｼｵ,0005
2026-11-25,79000,ﾔﾏﾀﾞ ﾀﾛｳ,0001
"""

DEMO_INQUIRIES = [
    {"source": "suumo", "message_id": "<demo-001@suumo.example>", "name": "森 さくら（架空）", "kana": "モリ サクラ",
     "phone": "080-2222-0001", "email": "sakura@example.jp", "listing_no": "R-B001-102"},
    {"source": "homes", "message_id": "<demo-002@homes.example>", "name": "森 さくら（架空）", "kana": "モリ サクラ",
     "phone": "08022220001", "email": None, "listing_no": "R-B003-B"},
]
