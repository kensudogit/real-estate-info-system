"use client";

import { Activity, BrainCircuit, Clock, Database, GitBranch, MessageSquareWarning, Percent, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { Card, CardHeader, Empty, PageHeader, Skeleton, cx } from "@/components/ui";
import { ApiError, api, fmtDate, yen } from "@/lib/api";

type Kind = { kind: string; label: string; total: number; accepted: number; modified: number; rejected: number; dismissed: number;
  adoption: number | null; avg_edit_ratio: number | null; minutes_saved: number };
type Ops = {
  summary: { decisions: number; adoption: number | null; hours_saved: number; operations_comparables: number };
  kinds: Kind[]; weekly: { week: string; decisions: number; adoption: number | null }[]; reasons: { reason: string; count: number }[];
  recent: { id: number; label: string; ref: string | null; outcome: string; outcome_label: string; edit_ratio: number | null; reason: string | null; actor: string; decided_at: string }[];
  match_model: { learned: boolean; decisions: number; samples: number; min_decisions: number; weights: { feature: string; weight: number }[]; top1_accuracy: number | null; note: string };
  pricing_model: { samples: number; cv_mae_yen: number; cv_mape: number; operations_samples: number; method: string };
  note: string;
};

const pct = (v: number | null | undefined, d = 0) => (v === null || v === undefined ? "–" : `${(v * 100).toFixed(d)}%`);
const OUTCOME_TONE: Record<string, string> = {
  accepted: "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300", modified: "bg-sky-500/12 text-sky-700 dark:text-sky-300",
  rejected: "bg-rose-500/12 text-rose-700 dark:text-rose-300", dismissed: "bg-slate-500/12 text-slate-600 dark:text-slate-300",
};

function WeeklyAdoption({ weeks }: { weeks: Ops["weekly"] }) {
  const W = 560, H = 180, pad = 28, top = 22, bw = (W - pad * 2) / weeks.length;
  return (
    <svg viewBox={`0 0 ${W} ${H + top + 22}`} className="w-full" role="img" aria-label="週ごとの採用率">
      {[0, 0.5, 1].map((t) => (
        <g key={t}>
          <line x1={pad} x2={W - pad} y1={top + (1 - t) * H} y2={top + (1 - t) * H} className="stroke-slate-900/[0.07] dark:stroke-white/10" />
          <text x={pad - 6} y={top + 4 + (1 - t) * H} textAnchor="end" className="fill-slate-400 text-[10px]">{t * 100}%</text>
        </g>
      ))}
      {weeks.map((w, i) => {
        const h = (w.adoption ?? 0) * H, x = pad + i * bw + bw * 0.18;
        return (
          <g key={w.week}>
            <title>{`${w.week} の週：採用率 ${pct(w.adoption)}（判断 ${w.decisions} 件）`}</title>
            <rect x={x} y={top + H - h} width={bw * 0.64} height={Math.max(h, 1)} rx={5} className="fill-brand-500/85" />
            {w.adoption !== null && <text x={x + bw * 0.32} y={top - 6 + H - h} textAnchor="middle" className="fill-slate-600 text-[10px] font-semibold dark:fill-slate-300">{pct(w.adoption)}</text>}
            <text x={x + bw * 0.32} y={top + H + 16} textAnchor="middle" className="fill-slate-400 text-[10px]">{w.week.slice(5).replace("-", "/")}</text>
          </g>
        );
      })}
    </svg>
  );
}

function OutcomeBar({ k }: { k: Kind }) {
  const parts = [["accepted", k.accepted], ["modified", k.modified], ["rejected", k.rejected], ["dismissed", k.dismissed]] as const;
  const color: Record<string, string> = { accepted: "bg-emerald-500", modified: "bg-sky-500", rejected: "bg-rose-500", dismissed: "bg-slate-400" };
  return (
    <div className="flex h-2 w-full overflow-hidden rounded-full bg-slate-900/[0.06] dark:bg-white/10">
      {parts.map(([o, n]) => n > 0 && <span key={o} className={color[o]} style={{ width: `${(n / k.total) * 100}%` }} title={`${o}: ${n}`} />)}
    </div>
  );
}

export default function AiOpsPage() {
  const [d, setD] = useState<Ops | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api<Ops>("/ai/ops").then(setD).catch((e) => setErr(e instanceof ApiError ? e.message : String(e))); }, []);
  const maxW = Math.max(...(d?.match_model.weights.map((w) => Math.abs(w.weight)) ?? [1]), 0.0001);

  return (
    <>
      <PageHeader eyebrow="AI Operations" title="AI 運用・判断データ"
        sub="現場の判断（採用・修正・不採用・見送り）を蓄積し、AI がどれだけ使われ、どれだけ人の作業を置き換えたかを測ります。判断データはモデルの学び直しにも使われます。" />
      {err && <Card className="p-5 text-sm text-rose-600">{err}</Card>}

      <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
          { label: "判断データ（直近 8 週）", value: d ? `${d.summary.decisions} 件` : null, icon: Database, tone: "from-sky-500 to-cyan-500" },
          { label: "AI 提案の採用率", value: d ? pct(d.summary.adoption) : null, icon: Percent, tone: "from-emerald-500 to-teal-500" },
          { label: "推計削減時間", value: d ? `${d.summary.hours_saved} 時間` : null, icon: Clock, tone: "from-violet-500 to-indigo-500" },
          { label: "業務から増えた学習データ", value: d ? `${d.summary.operations_comparables} 件` : null, icon: GitBranch, tone: "from-amber-500 to-orange-500" },
        ].map((k) => (
          <Card key={k.label} className="flex items-center gap-3 p-4">
            <span className={cx("grid size-10 place-items-center rounded-xl bg-gradient-to-br text-white", k.tone)}><k.icon className="size-5" /></span>
            <div><p className="text-xs text-slate-500">{k.label}</p>{k.value === null ? <Skeleton className="mt-1 h-7 w-20" /> : <p className="text-2xl font-semibold tabular-nums">{k.value}</p>}</div>
          </Card>
        ))}
      </div>

      <div className="grid gap-4 xl:grid-cols-5">
        <Card className="xl:col-span-3">
          <CardHeader icon={<Activity className="size-4" />} title="AI 提案の採用率（週ごと）" sub="採用 = そのまま採用＋修正して採用。現場に定着しているかの指標" />
          <div className="px-5 pb-5">{d ? <WeeklyAdoption weeks={d.weekly} /> : <Skeleton className="h-48" />}</div>
        </Card>
        <Card className="xl:col-span-2">
          <CardHeader icon={<BrainCircuit className="size-4" />} title="判断データからの学習" sub="担当者の判断を正解として学び直します" />
          <div className="space-y-5 px-5 pb-5 text-sm">
            {!d && <Skeleton className="h-40" />}
            {d && (
              <>
                <div>
                  <div className="flex items-center gap-2">
                    <p className="font-medium">入金の消込候補</p>
                    <span className={cx("rounded-full px-2 py-0.5 text-[11px] font-semibold", d.match_model.learned ? "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300" : "bg-slate-500/12 text-slate-600")}>
                      {d.match_model.learned ? "学習済み" : `学習待ち（${d.match_model.decisions}/${d.match_model.min_decisions}）`}</span>
                  </div>
                  <p className="mt-0.5 text-xs text-slate-500">判断 {d.match_model.decisions} 件 ・ 1 位の候補が選ばれた割合 {pct(d.match_model.top1_accuracy)}</p>
                  <div className="mt-2 space-y-1.5">
                    {d.match_model.weights.map((w) => (
                      <div key={w.feature} className="flex items-center gap-2 text-xs">
                        <span className="w-10 text-slate-500">{w.feature}</span>
                        <span className="relative h-2 flex-1 rounded-full bg-slate-900/[0.06] dark:bg-white/10">
                          <span className={cx("absolute inset-y-0 left-0 rounded-full", w.weight >= 0 ? "bg-brand-500" : "bg-rose-500")} style={{ width: `${(Math.abs(w.weight) / maxW) * 100}%` }} />
                        </span>
                        <span className="w-12 text-right tabular-nums">{w.weight.toFixed(2)}</span>
                      </div>
                    ))}
                  </div>
                </div>
                <div>
                  <p className="font-medium">AI 賃料査定</p>
                  <p className="mt-0.5 text-xs text-slate-500">学習データ {d.pricing_model.samples} 件（うち自社の成約から自動追加 {d.pricing_model.operations_samples} 件）</p>
                  <p className="text-xs text-slate-500">交差検証の誤差 {yen(d.pricing_model.cv_mae_yen)}（{pct(d.pricing_model.cv_mape, 1)}）・成約するたびに学び直し</p>
                </div>
              </>
            )}
          </div>
        </Card>

        <Card className="xl:col-span-3">
          <CardHeader icon={<Sparkles className="size-4" />} title="機能ごとの使われ方" sub="緑＝そのまま採用・青＝修正して採用・赤＝不採用・灰＝見送り" />
          <div className="overflow-x-auto px-3 pb-4">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-slate-500"><tr>{["機能", "件数", "内訳", "採用率", "平均修正量", "削減（分）"].map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {!d && <tr><td colSpan={6}><Skeleton className="m-3 h-24" /></td></tr>}
                {d?.kinds.map((k) => (
                  <tr key={k.kind} className="border-t border-slate-200/60 dark:border-white/[0.05]">
                    <td className="px-3 py-2.5 font-medium">{k.label}</td>
                    <td className="px-3 py-2.5 tabular-nums">{k.total}</td>
                    <td className="w-40 px-3 py-2.5"><OutcomeBar k={k} /></td>
                    <td className="px-3 py-2.5 tabular-nums">{pct(k.adoption)}</td>
                    <td className="px-3 py-2.5 tabular-nums">{k.avg_edit_ratio === null ? "–" : pct(k.avg_edit_ratio)}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{k.minutes_saved.toLocaleString("ja-JP")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {d && <p className="px-3 pt-2 text-[11px] text-slate-500">{d.note}</p>}
          </div>
        </Card>

        <Card className="xl:col-span-2">
          <CardHeader icon={<MessageSquareWarning className="size-4" />} title="不採用・見送りの理由" sub="AI と業務設計の改善点" />
          <div className="space-y-2 px-5 pb-5">
            {d && d.reasons.length === 0 && <p className="text-xs text-slate-500">まだありません</p>}
            {d?.reasons.map((r) => (
              <div key={r.reason} className="flex items-center gap-3 text-sm">
                <span className="flex-1">{r.reason}</span>
                <span className="rounded-full bg-slate-900/[0.06] px-2 text-xs font-semibold tabular-nums dark:bg-white/10">{r.count}</span>
              </div>
            ))}
          </div>
        </Card>

        <Card className="xl:col-span-5">
          <CardHeader icon={<Database className="size-4" />} title="最近の判断" sub="業務操作の中で自動的に記録されます（文面そのものは保存しません）" />
          <ul className="divide-y divide-slate-200/60 px-5 pb-4 dark:divide-white/[0.05]">
            {d && d.recent.length === 0 && <Empty icon={<Database className="size-6" />} title="判断データはまだありません" />}
            {d?.recent.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 py-2 text-sm">
                <span className="w-32 text-xs text-slate-500 tabular-nums">{fmtDate(r.decided_at, true)}</span>
                <span className="w-40 font-medium">{r.label}</span>
                <span className={cx("rounded-md px-1.5 py-0.5 text-[11px] font-semibold", OUTCOME_TONE[r.outcome])}>{r.outcome_label}</span>
                {r.edit_ratio !== null && <span className="text-xs text-slate-500">修正量 {pct(r.edit_ratio)}</span>}
                {r.reason && <span className="text-xs text-slate-500">理由：{r.reason}</span>}
                <span className="ml-auto text-xs text-slate-500">{r.actor}</span>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </>
  );
}
