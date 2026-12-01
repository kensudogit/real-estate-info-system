"use client";

import { AlarmClock, ArrowRight, Building2, FileSignature, Landmark, PhoneMissed, RefreshCw, ShieldAlert, TrendingUp } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useMe } from "@/components/AppShell";
import { useToast } from "@/components/Toast";
import { Button, Card, CardHeader, Chip, CountUp, PageHeader, Skeleton, cx } from "@/components/ui";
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

const LISTING_COLOR: Record<string, string> = {
  open: "var(--color-series-3)", applied: "var(--color-series-1)", paused: "var(--color-series-4)",
  contracted: "var(--color-series-5)", draft: "var(--color-series-6)", withdrawn: "var(--color-series-2)",
};

function Kpi({ icon, label, value, foot, tone, href, alert, delay, display }: {
  icon: React.ReactNode; label: string; value: number | null; foot?: React.ReactNode; tone: string; href?: string; alert?: boolean;
  delay: number; display?: React.ReactNode;
}) {
  const inner = (
    <Card className={cx("group relative h-full overflow-hidden p-5 transition duration-300 hover:-translate-y-1", alert && "ring-2 ring-status-critical/50")}
      style={{ animationDelay: `${delay}ms` }}>
      <div className={cx("absolute -top-12 -right-12 size-36 rounded-full opacity-50 blur-2xl transition duration-500 group-hover:scale-125 group-hover:opacity-80", tone)} />
      <div className="relative flex items-center justify-between">
        <p className="text-xs font-medium text-slate-500 dark:text-slate-400">{label}</p>
        <div className={cx("grid size-8 place-items-center rounded-xl bg-slate-900/[0.04] text-slate-500 dark:bg-white/[0.06] dark:text-slate-300", alert && "animate-pulse text-rose-500 dark:text-rose-300")}>{icon}</div>
      </div>
      <p className="relative mt-3 text-[32px] leading-none font-semibold tracking-tight">
        {value === null ? <Skeleton className="h-9 w-16" /> : display ?? <CountUp value={value} />}
      </p>
      {foot && <div className="relative mt-3 text-xs text-slate-500 dark:text-slate-400">{foot}</div>}
    </Card>
  );
  return href ? <Link href={href} className="block h-full">{inner}</Link> : inner;
}

export default function Dashboard() {
  const toast = useToast();
  const [d, setD] = useState<Dash | null>(null);
  const [busy, setBusy] = useState(false);
  const me = useMe();
  const load = useCallback(() => api<Dash>("/dashboard").then(setD).catch(() => {}), []);
  useEffect(() => { if (me && me.role !== "owner") load(); }, [me, load]);  // オーナーは /owner へ移るので取得しない
  const k = d?.kpis;
  const rate = k && k.billed_yen ? k.collected_yen / k.billed_yen : 0;
  const totalListings = d?.listing_status.reduce((s, x) => s + x.count, 0) || 1;
  const funnelMax = Math.max(1, ...(d?.deal_stage.map((s) => s.count) ?? [1]));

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
      <PageHeader eyebrow="Overview" title={<>今日の<span className="text-gradient">店舗の状況</span></>}
        sub="集客から入居・管理・送金まで。期限と事故の芽を先に知らせます。"
        actions={<Button variant="secondary" onClick={load} icon={<RefreshCw className="size-4" />}>更新</Button>} />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-3 2xl:grid-cols-6">
        <Kpi delay={0} icon={<ShieldAlert className="size-4" />} label="おとり広告リスク" value={k?.bait_ad_risks ?? null} alert={!!k?.bait_ad_risks}
          tone="bg-status-critical/40" foot={k?.bait_ad_risks ? "成約・停止済みなのに掲載中" : "掲載と状態は一致"} />
        <Kpi delay={50} icon={<PhoneMissed className="size-4" />} label="30分以上未対応の反響" value={k?.uncontacted_30m ?? null} href="/deals"
          alert={!!k?.uncontacted_30m} tone="bg-status-serious/40" foot="初回連絡までの時間を短く" />
        <Kpi delay={100} icon={<FileSignature className="size-4" />} label="媒介契約の期限アラート" value={k?.brokerage_alerts ?? null} href="/brokerage"
          tone="bg-amber-400/40" foot="レインズ登録・業務報告" />
        <Kpi delay={150} icon={<Landmark className="size-4" />} label="要確認の入金" value={k?.review_payments ?? null} href="/money?tab=bank"
          tone="bg-violet-500/40" foot={`未処理の明細 ${k?.unmatched_payments ?? "-"} 件`} />
        <Kpi delay={200} icon={<AlarmClock className="size-4" />} label="期日超過の請求" value={k?.overdue_invoices ?? null} href="/money"
          tone="bg-rose-400/30" foot="督促の対象" />
        <Kpi delay={250} icon={<TrendingUp className="size-4" />} label="今月の回収率" value={k ? Math.round(rate * 100) : null}
          display={k ? <><CountUp value={Math.round(rate * 100)} /><span className="text-lg">%</span></> : undefined}
          tone="bg-emerald-400/40" foot={k ? `${man(k.collected_yen)} / ${man(k.billed_yen)}` : ""} />
      </div>

      {d && d.bait_ad_risks.length > 0 && (
        <Card className="mt-4 border-rose-300/60 bg-rose-50/70 p-5 dark:border-rose-500/30 dark:bg-rose-500/[0.07]">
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

      <div className="mt-4 grid gap-4 xl:grid-cols-5">
        <Card className="xl:col-span-3" style={{ animationDelay: "150ms" }}>
          <CardHeader icon={<Building2 className="size-4" />} title="募集の状況" sub={`全 ${d ? totalListings : "-"} 件・募集中だけがポータルに掲載されます`}
            actions={<Link href="/properties" className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline dark:text-brand-300">物件一覧 <ArrowRight className="size-3" /></Link>} />
          <div className="px-6 pb-6">
            {d ? (
              <>
                <div className="flex h-4 gap-[2px] overflow-hidden rounded-full bg-slate-100 dark:bg-white/5">
                  {d.listing_status.filter((s) => s.count).map((s) => (
                    <div key={s.key} title={`${s.label} ${s.count}件`} className="h-full transition-all duration-700 first:rounded-l-full last:rounded-r-full"
                      style={{ width: `${(s.count / totalListings) * 100}%`, background: LISTING_COLOR[s.key] }} />
                  ))}
                </div>
                <div className="mt-4 grid grid-cols-2 gap-x-6 gap-y-2.5 sm:grid-cols-3">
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
        <Card className="xl:col-span-2" style={{ animationDelay: "200ms" }}>
          <CardHeader icon={<TrendingUp className="size-4" />} title="追客ファネル" sub="反響から成約まで（件数）" />
          <div className="space-y-2.5 px-6 pb-6">
            {d ? d.deal_stage.filter((s) => s.key !== "lost").map((s, i) => (
              <div key={s.key} className="flex items-center gap-3">
                <span className="w-12 text-xs text-slate-500 dark:text-slate-400">{s.label}</span>
                <div className="h-7 flex-1 rounded-lg bg-slate-100 dark:bg-white/[0.04]">
                  <div className="flex h-full items-center justify-end rounded-lg bg-gradient-to-r from-brand-500/70 to-emerald-500/80 pr-2 text-xs font-semibold text-white transition-all duration-700"
                    style={{ width: `${Math.max(8, (s.count / funnelMax) * 100)}%`, transitionDelay: `${i * 80}ms` }}>{s.count}</div>
                </div>
              </div>
            )) : <Skeleton className="h-40" />}
            {d && <p className="pt-1 text-xs text-slate-500 dark:text-slate-400">失注 {d.deal_stage.find((s) => s.key === "lost")?.count ?? 0} 件</p>}
          </div>
        </Card>
      </div>

      <Card className="mt-4" style={{ animationDelay: "250ms" }}>
        <CardHeader icon={<FileSignature className="size-4" />} title="期限が近い・過ぎた媒介契約" sub="日数は休業日を除いて計算（目安。最新の法令と宅建士に確認）"
          actions={<Link href="/brokerage" className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline dark:text-brand-300">媒介契約 <ArrowRight className="size-3" /></Link>} />
        <ul className="space-y-2 px-4 pb-4">
          {d?.brokerage_alerts.length === 0 && <li className="px-3 py-4 text-sm text-slate-500">期限が近いものはありません</li>}
          {d?.brokerage_alerts.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center gap-3 rounded-2xl border border-amber-300/50 bg-amber-50/60 px-4 py-3 dark:border-amber-400/20 dark:bg-amber-400/[0.05]">
              <span className="font-mono text-xs text-slate-500">{a.listing_no}</span>
              <span className="text-sm font-medium">{a.client_name}</span>
              <span className="ml-auto flex flex-wrap gap-1.5">{a.alerts.map((x) => <Chip key={x} tone={x.includes("過ぎ") ? "critical" : "warning"}>{x}</Chip>)}</span>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}
