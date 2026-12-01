"use client";

import {
  Activity, AlarmClock, ArrowRight, ArrowUpRight, BrainCircuit, Building2, FileSignature, Landmark, PhoneMissed, RefreshCw, ShieldAlert,
  Sparkles, TrendingUp, Zap,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState, type MouseEvent, type ReactNode } from "react";
import { useMe } from "@/components/AppShell";
import { useToast } from "@/components/Toast";
import { Button, Card, CardHeader, Chip, CountUp, Skeleton, cx } from "@/components/ui";
import { PORTAL_LABEL, api, man } from "@/lib/api";

type Dash = {
  today: string;
  kpis: { open_listings: number; uncontacted_30m: number; bait_ad_risks: number; stale_withdrawals: number; review_payments: number;
    unmatched_payments: number; overdue_invoices: number; brokerage_alerts: number; billed_yen: number; collected_yen: number };
  listing_status: { key: string; label: string; count: number }[];
  deal_stage: { key: string; label: string; count: number }[];
  bait_ad_risks: { portal: string; listing_no: string; status: string }[];
  brokerage_alerts: { id: string; listing_no: string; client_name: string; kind: string; reins_due_on: string | null; next_report_due_on: string | null; alerts: string[] }[];
};
type QItem = { key: string; kind: string; kind_label: string; priority: number; urgency: "now" | "today" | "week"; title: string; action: { type: string; label: string } };
type Queue = { items: QItem[]; ai_ready: number; dismissed_today: number };
type Ops = { summary: { decisions: number; adoption: number | null; hours_saved: number; operations_comparables: number };
  weekly: { week: string; adoption: number | null; decisions: number }[]; match_model: { learned: boolean; top1_accuracy: number | null } };

const LISTING_COLOR: Record<string, string> = {
  open: "var(--color-series-3)", applied: "var(--color-series-1)", paused: "var(--color-series-4)",
  contracted: "var(--color-series-5)", draft: "var(--color-series-6)", withdrawn: "var(--color-series-2)",
};
const URGENCY_DOT = { now: "bg-rose-500", today: "bg-amber-400", week: "bg-sky-400" };

/** カーソルの位置を CSS 変数に渡し、.spotlight の光を追従させる */
function spot(e: MouseEvent<HTMLElement>) {
  const r = e.currentTarget.getBoundingClientRect();
  e.currentTarget.style.setProperty("--mx", `${e.clientX - r.left}px`);
  e.currentTarget.style.setProperty("--my", `${e.clientY - r.top}px`);
}

function greeting(): string {
  const h = new Date().getHours();
  return h < 11 ? "おはようございます" : h < 18 ? "こんにちは" : "おつかれさまです";
}

/** 円形メーター（回収率・AI 採用率） */
function Gauge({ value, label, sub, color }: { value: number | null; label: string; sub?: string; color: string }) {
  const r = 34, c = 2 * Math.PI * r, v = Math.max(0, Math.min(1, value ?? 0));
  return (
    <div className="flex items-center gap-3">
      <div className="relative grid size-20 shrink-0 place-items-center">
        <svg viewBox="0 0 80 80" className="absolute inset-0 -rotate-90" aria-hidden>
          <circle cx="40" cy="40" r={r} fill="none" strokeWidth="7" className="stroke-slate-900/[0.07] dark:stroke-white/10" />
          <circle cx="40" cy="40" r={r} fill="none" strokeWidth="7" strokeLinecap="round" stroke={color}
            strokeDasharray={`${c * v} ${c}`} className="transition-[stroke-dasharray] duration-1000 ease-out" />
        </svg>
        <span className="text-lg font-semibold tabular-nums">{value === null ? "–" : <><CountUp value={Math.round(v * 100)} /><span className="text-xs">%</span></>}</span>
      </div>
      <div className="min-w-0">
        <p className="text-sm font-medium">{label}</p>
        {sub && <p className="truncate text-xs text-slate-500 dark:text-slate-400">{sub}</p>}
      </div>
    </div>
  );
}

function Tile({ icon, label, value, foot, href, level, delay }: {
  icon: ReactNode; label: string; value: number | null; foot?: ReactNode; href?: string; level: "ok" | "warn" | "alert"; delay: number;
}) {
  const ring = { ok: "", warn: "ring-1 ring-amber-400/40", alert: "ring-2 ring-rose-500/50" }[level];
  const dot = { ok: "bg-emerald-400", warn: "bg-amber-400", alert: "bg-rose-500" }[level];
  const body = (
    <Card onMouseMove={spot} className={cx("spotlight group h-full animate-rise p-4 transition duration-300 hover:-translate-y-0.5", ring)}
      style={{ animationDelay: `${delay}ms` }}>
      <div className="flex items-center gap-2">
        <span className="relative flex size-2">
          {level !== "ok" && <span className={cx("absolute inset-0 rounded-full animate-ping-soft", dot)} />}
          <span className={cx("relative size-2 rounded-full", dot)} />
        </span>
        <p className="flex-1 truncate text-xs font-medium text-slate-500 dark:text-slate-400">{label}</p>
        <span className="text-slate-400 transition group-hover:text-brand-500">{icon}</span>
      </div>
      <p className="mt-2.5 text-3xl leading-none font-semibold tracking-tight tabular-nums">{value === null ? <Skeleton className="h-8 w-12" /> : <CountUp value={value} />}</p>
      {foot && <p className="mt-2 truncate text-[11px] text-slate-500 dark:text-slate-400">{foot}</p>}
    </Card>
  );
  return href ? <Link href={href} className="block h-full">{body}</Link> : body;
}

export default function Dashboard() {
  const toast = useToast();
  const me = useMe();
  const [d, setD] = useState<Dash | null>(null);
  const [q, setQ] = useState<Queue | null>(null);
  const [ops, setOps] = useState<Ops | null>(null);
  const [busy, setBusy] = useState(false);
  // 時刻で変わる挨拶はブラウザで決める（サーバー＝UTC との差でハイドレーションがずれないように）
  const [hello, setHello] = useState("ようこそ");
  useEffect(() => { setHello(greeting()); }, []);

  const load = useCallback(() => Promise.all([
    api<Dash>("/dashboard").then(setD),
    api<Queue>("/work-queue").then(setQ),
    api<Ops>("/ai/ops").then(setOps),
  ]).catch(() => {}), []);
  useEffect(() => { if (me && me.role !== "owner") load(); }, [me, load]);  // オーナーは /owner へ移るので取得しない

  const k = d?.kpis;
  const rate = k && k.billed_yen ? k.collected_yen / k.billed_yen : null;
  const totalListings = d?.listing_status.reduce((s, x) => s + x.count, 0) || 1;
  const funnelMax = Math.max(1, ...(d?.deal_stage.map((s) => s.count) ?? [1]));
  const now = q?.items.filter((i) => i.urgency === "now").length ?? 0;
  const weekMax = Math.max(1, ...(ops?.weekly.map((w) => w.decisions) ?? [1]));

  async function sync() {
    setBusy(true);
    try {
      const r = await api<{ processed: number; bait_ad_risks: unknown[] }>("/portal/sync", { method: "POST" });
      toast(r.bait_ad_risks.length ? "error" : "success", r.bait_ad_risks.length ? `まだ ${r.bait_ad_risks.length} 件の掲載が残っています` : `同期しました（${r.processed} 件）。残っている掲載はありません`);
      await load();
    } finally { setBusy(false); }
  }

  return (
    <>
      {/* ---------------------------------------------------------- AI ブリーフィング */}
      <section onMouseMove={spot} className="glass border-glow spotlight relative mb-4 overflow-hidden p-6 animate-rise lg:p-8">
        <div aria-hidden className="pointer-events-none absolute -top-24 -right-16 size-80 rounded-full bg-gradient-to-br from-brand-500/30 via-violet-500/25 to-emerald-400/20 blur-3xl animate-float" />
        <div className="relative grid gap-8 xl:grid-cols-[1.4fr_1fr]">
          <div>
            <p className="inline-flex items-center gap-2 rounded-full border border-brand-400/30 bg-brand-500/10 px-3 py-1 text-[11px] font-semibold tracking-wider text-brand-700 uppercase dark:text-brand-200">
              <Sparkles className="size-3.5" />AI Briefing ・ {d?.today ?? ""}
            </p>
            <h1 className="mt-4 text-3xl font-semibold tracking-tight lg:text-[40px] lg:leading-[1.15]">
              {hello}、<span className="text-gradient">{me?.display_name.replace(/（.*?）/, "") ?? ""}</span> さん
            </h1>
            <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-slate-600 dark:text-slate-300">
              {q ? (
                <>今日の仕事は <b className="text-slate-900 dark:text-white">{q.items.length} 件</b>。
                  {now > 0 ? <>そのうち <b className="text-rose-600 dark:text-rose-300">{now} 件は今すぐ</b>対応が必要です。</> : "急ぎの案件はありません。"}
                  {" "}<b className="text-slate-900 dark:text-white">{q.ai_ready} 件</b>は AI が次の一手を用意済みです。</>
              ) : <Skeleton className="h-5 w-96 max-w-full" />}
            </p>
            <ul className="mt-5 space-y-2">
              {!q && [0, 1, 2].map((i) => <Skeleton key={i} className="h-12" />)}
              {q?.items.slice(0, 3).map((i, n) => (
                <li key={i.key} className="animate-rise" style={{ animationDelay: `${120 + n * 70}ms` }}>
                  <Link href="/today" className="group flex items-center gap-3 rounded-2xl border border-slate-200/70 bg-white/60 px-4 py-3 transition hover:border-brand-400/50 hover:bg-white dark:border-white/[0.08] dark:bg-white/[0.03] dark:hover:bg-white/[0.07]">
                    <span className={cx("size-2 shrink-0 rounded-full", URGENCY_DOT[i.urgency])} />
                    <span className="w-24 shrink-0 text-[11px] font-medium text-slate-500 dark:text-slate-400">{i.kind_label}</span>
                    <span className="min-w-0 flex-1 truncate text-sm font-medium">{i.title}</span>
                    <span className="hidden shrink-0 items-center gap-1 text-xs text-brand-600 sm:inline-flex dark:text-brand-300">
                      {i.action.type !== "open" && <Zap className="size-3" />}{i.action.label}
                    </span>
                    <ArrowRight className="size-4 shrink-0 text-slate-400 transition group-hover:translate-x-0.5 group-hover:text-brand-500" />
                  </Link>
                </li>
              ))}
            </ul>
            <div className="mt-5 flex flex-wrap gap-2">
              <Link href="/today"><Button icon={<Zap className="size-4" />}>今日の仕事を始める</Button></Link>
              <Button variant="secondary" onClick={load} icon={<RefreshCw className="size-4" />}>更新</Button>
            </div>
          </div>
          <div className="grid content-center gap-5 rounded-3xl border border-slate-200/60 bg-white/40 p-5 dark:border-white/[0.06] dark:bg-white/[0.02]">
            <Gauge value={rate} label="今月の回収率" color="var(--color-series-3)" sub={k ? `${man(k.collected_yen)} / ${man(k.billed_yen)}` : undefined} />
            <Gauge value={ops?.summary.adoption ?? null} label="AI 提案の採用率（8 週）" color="var(--color-series-1)"
              sub={ops ? `判断データ ${ops.summary.decisions} 件 ・ 推計 ${ops.summary.hours_saved} 時間の削減` : undefined} />
            <div className="flex items-center gap-3 text-xs text-slate-500 dark:text-slate-400">
              <BrainCircuit className="size-4 text-violet-500" />
              <span>消込モデル：{ops ? (ops.match_model.learned ? "現場の判断から学習済み" : "学習待ち") : "…"}</span>
              <span className="ml-auto">成約からの学習データ {ops?.summary.operations_comparables ?? "–"} 件</span>
            </div>
          </div>
        </div>
      </section>

      {d && d.bait_ad_risks.length > 0 && (
        <Card className="mb-4 border-rose-300/60 bg-rose-50/70 p-5 animate-rise dark:border-rose-500/30 dark:bg-rose-500/[0.07]">
          <div className="flex flex-wrap items-center gap-4">
            <div className="grid size-11 place-items-center rounded-2xl bg-status-critical text-white shadow-lg shadow-rose-600/30"><ShieldAlert className="size-5" /></div>
            <div className="min-w-0 flex-1">
              <p className="font-semibold">募集中ではない物件がポータルに残っています（おとり広告のおそれ）</p>
              <p className="mt-1 flex flex-wrap gap-2 text-sm">
                {d.bait_ad_risks.map((r) => <Chip key={r.portal + r.listing_no} tone="critical">{PORTAL_LABEL[r.portal]}・{r.listing_no}</Chip>)}
              </p>
            </div>
            <Button variant="danger" loading={busy} onClick={sync} icon={<RefreshCw className="size-4" />}>今すぐ取り下げを再実行</Button>
          </div>
        </Card>
      )}

      {/* ---------------------------------------------------------- 指標（状態の点で、注意が必要なものだけ目立たせる） */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 2xl:grid-cols-6">
        <Tile delay={0} icon={<ShieldAlert className="size-4" />} label="おとり広告リスク" value={k?.bait_ad_risks ?? null}
          level={k?.bait_ad_risks ? "alert" : "ok"} foot={k?.bait_ad_risks ? "成約・停止済みなのに掲載中" : "掲載と状態は一致"} />
        <Tile delay={40} icon={<PhoneMissed className="size-4" />} label="30 分以上未対応の反響" value={k?.uncontacted_30m ?? null} href="/deals"
          level={k?.uncontacted_30m ? "alert" : "ok"} foot="初回連絡までの時間を短く" />
        <Tile delay={80} icon={<FileSignature className="size-4" />} label="媒介契約の期限" value={k?.brokerage_alerts ?? null} href="/brokerage"
          level={k?.brokerage_alerts ? "warn" : "ok"} foot="レインズ登録・業務報告" />
        <Tile delay={120} icon={<Landmark className="size-4" />} label="要確認の入金" value={k?.review_payments ?? null} href="/money?tab=bank"
          level={k?.review_payments ? "warn" : "ok"} foot={`未処理の明細 ${k?.unmatched_payments ?? "-"} 件`} />
        <Tile delay={160} icon={<AlarmClock className="size-4" />} label="期日超過の請求" value={k?.overdue_invoices ?? null} href="/money"
          level={k?.overdue_invoices ? "warn" : "ok"} foot="督促文は AI が下書き" />
        <Tile delay={200} icon={<Building2 className="size-4" />} label="募集中の物件" value={k?.open_listings ?? null} href="/properties"
          level="ok" foot="ポータルに掲載中" />
      </div>

      {/* ---------------------------------------------------------- 下段（ベントーグリッド） */}
      <div className="mt-4 grid gap-4 xl:grid-cols-6">
        <Card onMouseMove={spot} className="spotlight animate-rise xl:col-span-2" style={{ animationDelay: "120ms" }}>
          <CardHeader icon={<Activity className="size-4" />} title="AI の定着度" sub="週ごとの採用率（高さ＝判断の件数）"
            actions={<Link href="/ai-ops" className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline dark:text-brand-300">詳細 <ArrowUpRight className="size-3" /></Link>} />
          <div className="px-6 pb-6">
            {ops ? (
              <div className="flex h-32 items-end gap-1.5" role="img" aria-label="週ごとの AI 採用率">
                {ops.weekly.map((w) => (
                  <div key={w.week} className="group relative flex h-full flex-1 flex-col justify-end" title={`${w.week}：採用率 ${w.adoption === null ? "–" : Math.round(w.adoption * 100) + "%"}（${w.decisions} 件）`}>
                    <div className="rounded-t-md bg-gradient-to-t from-brand-600/70 to-violet-400/80 transition-all duration-700 group-hover:from-brand-500 group-hover:to-violet-300"
                      style={{ height: `${Math.max(4, (w.decisions / weekMax) * 100)}%`, opacity: 0.35 + 0.65 * (w.adoption ?? 0) }} />
                  </div>
                ))}
              </div>
            ) : <Skeleton className="h-32" />}
            <div className="mt-3 flex justify-between text-[10px] text-slate-400"><span>8 週前</span><span>今週</span></div>
          </div>
        </Card>

        <Card onMouseMove={spot} className="spotlight animate-rise xl:col-span-2" style={{ animationDelay: "160ms" }}>
          <CardHeader icon={<TrendingUp className="size-4" />} title="追客ファネル" sub="直近 30 日の反響が進んだ段階" />
          <div className="space-y-2 px-6 pb-6">
            {d ? d.deal_stage.filter((s) => s.key !== "lost").map((s, i) => (
              <div key={s.key} className="flex items-center gap-3">
                <span className="w-12 text-xs text-slate-500 dark:text-slate-400">{s.label}</span>
                <div className="h-6 flex-1 overflow-hidden rounded-lg bg-slate-100 dark:bg-white/[0.04]">
                  <div className="flex h-full items-center justify-end rounded-lg bg-gradient-to-r from-brand-500/60 to-emerald-500/80 pr-2 text-[11px] font-semibold text-white transition-all duration-700"
                    style={{ width: `${Math.max(10, (s.count / funnelMax) * 100)}%`, transitionDelay: `${i * 80}ms` }}>{s.count}</div>
                </div>
              </div>
            )) : <Skeleton className="h-36" />}
            {d && <p className="pt-1 text-xs text-slate-500 dark:text-slate-400">失注 {d.deal_stage.find((s) => s.key === "lost")?.count ?? 0} 件</p>}
          </div>
        </Card>

        <Card onMouseMove={spot} className="spotlight animate-rise xl:col-span-2" style={{ animationDelay: "200ms" }}>
          <CardHeader icon={<Building2 className="size-4" />} title="募集の状況" sub={`全 ${d ? totalListings : "-"} 件`}
            actions={<Link href="/properties" className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline dark:text-brand-300">物件 <ArrowUpRight className="size-3" /></Link>} />
          <div className="px-6 pb-6">
            {d ? (
              <>
                <div className="flex h-3 gap-[2px] overflow-hidden rounded-full bg-slate-100 dark:bg-white/5">
                  {d.listing_status.filter((s) => s.count).map((s) => (
                    <div key={s.key} title={`${s.label} ${s.count}件`} className="h-full transition-all duration-700"
                      style={{ width: `${(s.count / totalListings) * 100}%`, background: LISTING_COLOR[s.key] }} />
                  ))}
                </div>
                <div className="mt-4 grid grid-cols-2 gap-x-5 gap-y-2">
                  {d.listing_status.map((s) => (
                    <div key={s.key} className="flex items-center justify-between text-sm">
                      <span className="inline-flex items-center gap-2 text-slate-600 dark:text-slate-300"><span className="size-2.5 rounded-[3px]" style={{ background: LISTING_COLOR[s.key] }} />{s.label}</span>
                      <span className="font-semibold tabular-nums">{s.count}</span>
                    </div>
                  ))}
                </div>
              </>
            ) : <Skeleton className="h-24" />}
          </div>
        </Card>

        <Card className="animate-rise xl:col-span-6" style={{ animationDelay: "240ms" }}>
          <CardHeader icon={<FileSignature className="size-4" />} title="期限が近い・過ぎた媒介契約" sub="日数は休業日を除いて計算（目安。最新の法令と宅建士に確認）"
            actions={<Link href="/brokerage" className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline dark:text-brand-300">媒介契約 <ArrowUpRight className="size-3" /></Link>} />
          <ul className="space-y-2 px-4 pb-4">
            {d?.brokerage_alerts.length === 0 && <li className="px-3 py-3 text-sm text-slate-500">期限が近いものはありません</li>}
            {d?.brokerage_alerts.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center gap-3 rounded-2xl border border-amber-300/50 bg-amber-50/60 px-4 py-3 dark:border-amber-400/20 dark:bg-amber-400/[0.05]">
                <span className="font-mono text-xs text-slate-500">{a.listing_no}</span>
                <span className="text-sm font-medium">{a.client_name}</span>
                <span className="ml-auto flex flex-wrap gap-1.5">{a.alerts.map((x) => <Chip key={x} tone={x.includes("過ぎ") ? "critical" : "warning"}>{x}</Chip>)}</span>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </>
  );
}
