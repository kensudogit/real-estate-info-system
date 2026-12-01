"use client";

import { ChevronDown, GripVertical, Menu, Pin, PinOff, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import { cx } from "@/components/ui";

type Section = {
  badge: string;
  tone: keyof typeof TONES;
  title: string;
  href: string;
  lead: string;
  items: string[];
};

// カードの配色（淡いグラデーション＋同系色のバッジ）
const TONES = {
  sky: { card: "from-sky-50 to-cyan-50/40 border-sky-200 dark:from-sky-500/10 dark:to-cyan-500/[0.03] dark:border-sky-400/25", badge: "from-sky-500 to-cyan-500", title: "text-sky-900 dark:text-sky-100" },
  pink: { card: "from-pink-50 to-fuchsia-50/40 border-pink-200 dark:from-pink-500/10 dark:to-fuchsia-500/[0.03] dark:border-pink-400/25", badge: "from-pink-500 to-fuchsia-500", title: "text-pink-900 dark:text-pink-100" },
  green: { card: "from-emerald-50 to-teal-50/40 border-emerald-200 dark:from-emerald-500/10 dark:to-teal-500/[0.03] dark:border-emerald-400/25", badge: "from-emerald-500 to-teal-500", title: "text-emerald-900 dark:text-emerald-100" },
  amber: { card: "from-amber-50 to-orange-50/40 border-amber-200 dark:from-amber-500/10 dark:to-orange-500/[0.03] dark:border-amber-400/25", badge: "from-amber-500 to-orange-500", title: "text-amber-900 dark:text-amber-100" },
  violet: { card: "from-violet-50 to-indigo-50/40 border-violet-200 dark:from-violet-500/10 dark:to-indigo-500/[0.03] dark:border-violet-400/25", badge: "from-violet-500 to-indigo-500", title: "text-violet-900 dark:text-violet-100" },
  rose: { card: "from-rose-50 to-red-50/40 border-rose-200 dark:from-rose-500/10 dark:to-red-500/[0.03] dark:border-rose-400/25", badge: "from-rose-500 to-red-500", title: "text-rose-900 dark:text-rose-100" },
  slate: { card: "from-slate-50 to-slate-100/40 border-slate-200 dark:from-white/[0.05] dark:to-white/[0.02] dark:border-white/15", badge: "from-slate-500 to-slate-700", title: "text-slate-900 dark:text-slate-100" },
} as const;

const SECTIONS: Section[] = [
  {
    badge: "OVERVIEW", tone: "sky", title: "ダッシュボード", href: "/",
    lead: "店舗の今日の状況を一画面で確認します。数字のカードを押すと、該当する画面へ移動します。",
    items: [
      "見る順 — おとり広告リスク → 未対応の反響 → 媒介契約の期限 → 要確認の入金",
      "おとり広告リスク — 赤い帯の「今すぐ取り下げを再実行」で全ポータルへ再送",
      "API — GET /api/dashboard ・ POST /api/portal/sync",
      "注意 — 期限の日数は目安。最新の法令と宅建士に確認",
    ],
  },
  {
    badge: "AI QUEUE", tone: "violet", title: "今日の仕事", href: "/today",
    lead: "業務全体から今日やることを AI が優先度順に並べ、次の一手（返信・消込・賃料見直し・督促文）を用意します。上から片付けます。",
    items: [
      "操作 — 紫のボタン＝AI の提案をそのまま実行（返信下書き・消込・賃料変更・督促文・取り下げ再実行）",
      "見送る — ✕ で理由を選ぶと今日のリストから外れる（翌日に再評価）。理由は改善に使う",
      "優先度 — 赤＝今すぐ（おとり広告・30 分超の未対応・期限超過）、黄＝今日中、青＝今週",
      "記録 — 実行・修正・見送りはすべて判断データとして自動で残る",
      "API — GET /api/work-queue ・ POST /api/work-queue/dismiss",
    ],
  },
  {
    badge: "LISTING", tone: "green", title: "物件・募集", href: "/properties",
    lead: "建物 → 部屋 → 募集の 3 層で管理します。募集中以外にすると、全ポータルから自動で取り下げます。",
    items: [
      "操作 — 「状態を変更」→ 募集中／申込あり／成約／一時停止／募集終了",
      "賃料の変更 — 金額をクリックして入力 → Enter。掲載中のポータルへ再送",
      "ポータル表示 — 緑＝掲載、黄＝処理中、赤＝失敗、取消線＝取り下げ済",
      "徒歩分数 — 道路距離 80m＝1 分・切上げで自動計算",
      "API — GET /api/properties ・ POST /api/listings/{id}/transition ・ PATCH /api/listings/{id}",
    ],
  },
  {
    badge: "CRM", tone: "pink", title: "反響・追客", href: "/deals",
    lead: "反響から成約までをカンバンで管理します。カードをドラッグして段階を進めます。",
    items: [
      "取込 — 「反響メールを取り込む（デモ）」。同じメールは二重に登録しない",
      "移動 — 許可された段階にだけ移せる。失注は理由を選ぶ",
      "赤枠のカード — 30 分以上未対応の反響。最優先で連絡",
      "AI 返信下書き — 新規・連絡済のカードから。最初の返信文と条件の近い募集中物件（k 近傍法）を提案。規約チェック済み・自動送信なし",
      "名寄せ — 電話・メールが一致する顧客を表示。「統合する」は人が確定",
      "API — GET /api/deals ・ PATCH /api/deals/{id} ・ POST /api/customers/merge",
    ],
  },
  {
    badge: "COMPLIANCE", tone: "amber", title: "媒介契約", href: "/brokerage",
    lead: "レインズ登録期限と業務報告の期限を、休業日を除いて自動計算します。",
    items: [
      "目安 — 専任：登録 7 日以内・報告 2 週ごと／専属専任：5 日以内・1 週ごと",
      "記録 — 「今日レインズに登録した」「今日業務報告をした」",
      "タイムライン — ◆＝登録期限、○＝次回報告、縦線＝今日",
      "API — GET /api/brokerage ・ POST /api/brokerage/{id}/reins ・ /reports",
    ],
  },
  {
    badge: "ACCOUNTING", tone: "violet", title: "請求・入金・送金", href: "/money",
    lead: "月次請求 → 入金明細の取込 → 自動消込 → オーナー送金の承認、の順に進めます。",
    items: [
      "請求 — 対象月を選び「月次請求を作成」。何度押しても二重に作らない",
      "入金 — CSV をドロップ（txn_date, amount_yen, payer_name, ref）→「自動消込を実行」",
      "要確認 — 「AI 候補を表示」で名義・金額・期日の近さから請求を採点。ワンクリックで消込（自動では消し込まない）。取消は ↺",
      "送金 — 「送金額を計算」→ 管理者が「承認する」。承認後は変更不可",
      "API — POST /api/billing/run ・ /api/bank/import ・ /api/reconcile/run ・ /api/bank/transactions/{id}/suggestions ・ /api/remittances/run",
    ],
  },
  {
    badge: "AI / DATA", tone: "sky", title: "データ分析", href: "/insights",
    lead: "成約事例から相場を推定する AI 賃料査定と、流入元・対応速度の集客分析です。",
    items: [
      "賃料査定 — 相場マップの ◆ をクリック → 推定賃料・80% 区間・根拠・類似事例",
      "シミュレーター — 駅・面積・徒歩・築年数などを入れて「試算する」",
      "集客分析 — 流入元ごとのファネル、初回連絡の速さ別の内見率、リードスコア",
      "注意 — 学習データは架空。実データで再学習・再検証してから判断に使う",
      "API — GET /api/insights/pricing ・ POST /api/insights/pricing/estimate ・ GET /api/insights/marketing",
    ],
  },
  {
    badge: "GEN AI", tone: "pink", title: "AI アシスタント", href: "/assistant",
    lead: "物件データだけを根拠に紹介文を作り、表示規約の機械チェックを通してから承認します。",
    items: [
      "操作 — 募集を選ぶ →「AI で生成」→ 修正 →「修正を保存して再チェック」→「承認してポータルへ反映」",
      "チェック — 特定用語（日本一・最高・激安 等）、データと違う数値、「新築」の誤用、取引態様の表示漏れ",
      "要修正が残ると承認できない。最終確認は宅建士",
      "AI — 既定はテンプレート生成。AI_PROVIDER=claude ＋ API キーで Claude（claude-opus-5-5）",
      "API — POST /api/ai/listings/{id}/copies ・ PATCH /api/ai/copies/{id} ・ POST /api/ai/compliance-check",
    ],
  },
  {
    badge: "AI OPS", tone: "amber", title: "AI 運用・判断データ", href: "/ai-ops",
    lead: "現場の判断（採用・修正・不採用・見送り）を蓄積し、AI の定着度と効果を測ります。判断データでモデルが学び直します。",
    items: [
      "見る — 採用率の週次推移、機能ごとの内訳、推計削減時間、不採用・見送りの理由",
      "学習 — 消込候補は担当者が選んだ請求を正解に重みを学び直す（8 件以上）。賃料査定は自社の成約が学習データに加わる",
      "個人情報 — 返信文・督促文の本文は保存しない（長さと修正量だけ）",
      "注意 — 削減時間は 1 件あたりの目安（仮定値）× 件数の推計。実測で置き換える",
      "API — GET /api/ai/ops ・ POST /api/ai/decisions",
    ],
  },
  {
    badge: "OWNER", tone: "green", title: "オーナー画面", href: "/owner",
    lead: "オーナーは自分の物件と、承認済みの送金明細だけを見られます。",
    items: [
      "試す — 左下の「操作ユーザー」で owner1 に切り替え",
      "他のオーナーの明細は表示されない（API も 404）",
      "API — GET /api/owner/summary",
    ],
  },
  {
    badge: "OPS", tone: "slate", title: "運用・監査", href: "/audit",
    lead: "起動・テスト・監査ログの確認方法です。",
    items: [
      "起動 — docker compose up -d --build（Web 3400 / API 8400 / DB 5460）",
      "データの作り直し — docker compose down -v → up（このプロジェクトのデモデータのみ消える）",
      "監査ログ — admin1 で表示。更新・削除は DB トリガーで禁止",
      "ショートカット — Ctrl+K で検索・移動、☀/☾ でテーマ切替",
    ],
  },
];

const POS_KEY = "re.guide.pos";
const MODE_KEY = "re.guide.mode";
export const GUIDE_WIDTH = 400;
const W = GUIDE_WIDTH;
const DOCK_MIN_VIEWPORT = 1280; // これより広い画面では右側に固定して本文を隠さない

export type GuideMode = "dock" | "float";

function matches(path: string, href: string) {
  return href === "/" ? path === "/" : path.startsWith(href);
}

/** 利用手順パネル。広い画面では右側に固定（本文を押し出す）、狭い画面や移動したときは浮動表示。 */
export function UsageGuide({ open, onClose, path, onModeChange }: {
  open: boolean; onClose: () => void; path: string; onModeChange?: (docked: boolean) => void;
}) {
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const [mode, setMode] = useState<GuideMode>("dock");
  const [wide, setWide] = useState(true);
  const [collapsed, setCollapsed] = useState(false);
  const [dragging, setDragging] = useState(false);
  const drag = useRef<{ dx: number; dy: number } | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  const cards = useRef<Record<string, HTMLElement | null>>({});
  const docked = open && wide && mode === "dock";

  const clamp = useCallback((x: number, y: number) => {
    const w = Math.min(W, window.innerWidth - 16);
    return { x: Math.max(8, Math.min(x, window.innerWidth - w - 8)), y: Math.max(8, Math.min(y, window.innerHeight - 64)) };
  }, []);

  useEffect(() => {
    const saved = localStorage.getItem(MODE_KEY);
    if (saved === "dock" || saved === "float") setMode(saved);
    const onResize = () => { setWide(window.innerWidth >= DOCK_MIN_VIEWPORT); setPos((p) => (p ? clamp(p.x, p.y) : p)); };
    onResize();
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [clamp]);

  useEffect(() => { onModeChange?.(docked); }, [docked, onModeChange]);

  useEffect(() => {
    if (!open) return;
    try {
      const saved = JSON.parse(localStorage.getItem(POS_KEY) ?? "null");
      setPos(saved ? clamp(saved.x, saved.y) : clamp(window.innerWidth - W - 24, 88));
    } catch {
      setPos(clamp(window.innerWidth - W - 24, 88));
    }
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose, clamp]);

  // 今いる画面の手順を表示範囲へ
  const current = SECTIONS.find((s) => s.href !== "/" && matches(path, s.href)) ?? SECTIONS.find((s) => matches(path, s.href));
  useEffect(() => {
    if (!open || collapsed || !current) return;
    const t = setTimeout(() => cards.current[current.href]?.scrollIntoView({ behavior: "smooth", block: "start" }), 120);
    return () => clearTimeout(t);
  }, [open, collapsed, current]);

  const changeMode = (m: GuideMode) => { setMode(m); localStorage.setItem(MODE_KEY, m); };

  function onDown(e: RPointerEvent<HTMLDivElement>) {
    if ((e.target as HTMLElement).closest("button,a")) return;
    const r = panel.current!.getBoundingClientRect();
    drag.current = { dx: e.clientX - r.left, dy: e.clientY - r.top };
    if (docked) { setPos({ x: r.left, y: r.top }); changeMode("float"); } // 固定表示からドラッグしたら浮動に切り替え
    setDragging(true);
    e.currentTarget.setPointerCapture(e.pointerId);
  }
  function onMove(e: RPointerEvent<HTMLDivElement>) {
    if (!drag.current) return;
    setPos(clamp(e.clientX - drag.current.dx, e.clientY - drag.current.dy));
  }
  function onUp() {
    if (!drag.current) return;
    drag.current = null;
    setDragging(false);
    setPos((p) => { if (p) localStorage.setItem(POS_KEY, JSON.stringify(p)); return p; });
  }

  if (!open || (!docked && !pos)) return null;
  const style: React.CSSProperties = docked
    ? { right: 16, top: 16, width: W, ...(collapsed ? {} : { bottom: 16 }) }
    : { left: pos!.x, top: pos!.y, width: `min(${W}px, calc(100vw - 16px))`, maxHeight: collapsed ? undefined : "calc(100dvh - 32px)" };
  return (
    <div ref={panel} role="complementary" aria-label="利用手順"
      className={cx("popover fixed z-40 flex flex-col overflow-hidden rounded-3xl animate-toast-in", dragging && "z-50 select-none shadow-2xl ring-2 ring-brand-400/40")}
      style={style}>
      <div className="h-1 bg-gradient-to-r from-brand-500 via-violet-500 to-pink-500" />
      <div onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}
        className={cx("flex touch-none items-center gap-3 border-b border-slate-200/70 px-4 py-3 dark:border-white/10", dragging ? "cursor-grabbing" : "cursor-grab")}>
        <Menu className="size-4 text-slate-400" />
        <span className="h-6 w-1 rounded-full bg-gradient-to-b from-violet-500 to-brand-500" />
        <div className="min-w-0 flex-1 leading-tight">
          <p className="text-base font-bold tracking-tight">利用手順</p>
          <p className="text-[10px] font-semibold tracking-[0.16em] text-slate-500 dark:text-slate-400">ARCHITECTURE &amp; OPS</p>
        </div>
        <span className="hidden items-center gap-1 text-xs font-semibold text-violet-600 sm:inline-flex dark:text-violet-300"><GripVertical className="size-3.5" />ドラッグで移動</span>
        {wide && (
          <button onClick={() => changeMode(docked ? "float" : "dock")} aria-label={docked ? "浮動表示にする" : "右側に固定する"}
            title={docked ? "浮動表示にする" : "右側に固定する（本文を隠さない）"}
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-900/5 hover:text-violet-600 dark:hover:bg-white/10 dark:hover:text-violet-300">
            {docked ? <PinOff className="size-4" /> : <Pin className="size-4" />}
          </button>
        )}
        <button onClick={() => setCollapsed((v) => !v)} aria-label={collapsed ? "開く" : "たたむ"} aria-expanded={!collapsed}
          className="grid size-9 place-items-center rounded-full bg-gradient-to-br from-violet-100 to-sky-100 text-violet-600 ring-1 ring-violet-200 transition hover:scale-105 dark:from-violet-500/20 dark:to-sky-500/20 dark:text-violet-200 dark:ring-violet-400/30">
          <ChevronDown className={cx("size-5 transition", collapsed && "rotate-180")} />
        </button>
        <button onClick={onClose} aria-label="閉じる" className="rounded-lg p-1 text-slate-400 transition hover:bg-slate-900/5 hover:text-slate-700 dark:hover:bg-white/10 dark:hover:text-slate-200">
          <X className="size-4" />
        </button>
      </div>
      {!collapsed && (
        <div className="flex-1 space-y-3 overflow-y-auto overscroll-contain p-4">
          {SECTIONS.map((s, i) => {
            const t = TONES[s.tone];
            const here = current?.href === s.href;
            return (
              <section key={s.title} ref={(el) => { cards.current[s.href] = el; }}
                className={cx("scroll-mt-3 rounded-2xl border bg-gradient-to-br p-4 animate-rise", t.card, here && "ring-2 ring-violet-400/70")}
                style={{ animationDelay: `${i * 40}ms` }}>
                <div className="flex flex-wrap items-center gap-2">
                  <span className={cx("rounded-full bg-gradient-to-r px-2.5 py-0.5 text-[10px] font-bold tracking-wider text-white shadow-sm", t.badge)}>{s.badge}</span>
                  <Link href={s.href} className={cx("text-[15px] font-bold hover:underline", t.title)}>{s.title}（{s.href}）</Link>
                  {here && <span className="ml-auto rounded-full bg-violet-600 px-2 py-0.5 text-[10px] font-bold text-white">この画面</span>}
                </div>
                <p className="mt-2 text-[13px] leading-relaxed text-slate-700 dark:text-slate-200">{s.lead}</p>
                <ul className="mt-2 list-disc space-y-1 pl-5 text-[12px] leading-relaxed text-slate-600 marker:text-slate-400 dark:text-slate-300">
                  {s.items.map((it) => <li key={it}>{it}</li>)}
                </ul>
              </section>
            );
          })}
          <p className="pb-1 text-center text-[11px] text-slate-400">? キーで開閉・Esc で閉じる・表示方法と位置は次回も保存されます</p>
        </div>
      )}
    </div>
  );
}
