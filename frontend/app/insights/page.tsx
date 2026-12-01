"use client";

import { BrainCircuit, Calculator, Gauge, Megaphone, Target, Timer, TrendingDown, TrendingUp } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useToast } from "@/components/Toast";
import { Button, Card, CardHeader, Chip, PageHeader, Skeleton, StatusChip, cx } from "@/components/ui";
import { ApiError, api, yen } from "@/lib/api";

type Factor = { factor: string; yen: number };
type Comp = { station: string; walk_minutes: number; area_sqm: number; age_years: number; floor: number; rent_yen: number; layout: string };
type PricedListing = { listing_id: string; listing_no: string; property: string; status: string; layout: string; area_sqm: number; walk_minutes: number;
  age_years: number; rent_yen: number; deviation: number; verdict: "high" | "low" | "fair"; estimate_yen: number; low_yen: number; high_yen: number;
  factors: Factor[]; comparables: Comp[] };
type ModelInfo = { samples: number; cv_mae_yen: number; cv_mape: number; interval: string; interval_half_width_yen: number; stations: string[]; method: string; note: string };
type Pricing = { model: ModelInfo; listings: PricedListing[]; points: { area_sqm: number; rent_yen: number; station: string }[] };
type Channel = { source: string; label: string; inquiries: number; contacted: number; viewing: number; applying: number; won: number;
  viewing_rate: number; win_rate: number; median_response_min: number | null };
type Lead = { deal_id: string; customer: string; stage: string; source: string; listing_no: string | null; score: number; reasons: string[]; next_contact_on: string | null };
type Marketing = { channels: Channel[]; response_buckets: { bucket: string; deals: number; viewing_rate: number | null }[]; leads: Lead[]; note: string };

const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

/** 散布図：成約事例（面積×賃料）と、募集中の物件の位置。凡例・ホバーあり。 */
function Scatter({ points, listings, active, onPick }: { points: Pricing["points"]; listings: PricedListing[]; active: string | null; onPick: (id: string) => void }) {
  const [hover, setHover] = useState<{ x: number; y: number; text: string } | null>(null);
  const W = 640, H = 300, P = { l: 56, r: 16, t: 12, b: 36 };
  const xs = [...points.map((p) => p.area_sqm), ...listings.map((l) => l.area_sqm)];
  const ys = [...points.map((p) => p.rent_yen), ...listings.map((l) => l.rent_yen)];
  const x0 = Math.floor(Math.min(...xs) / 10) * 10, x1 = Math.ceil(Math.max(...xs) / 10) * 10;
  const y0 = Math.floor(Math.min(...ys) / 50000) * 50000, y1 = Math.ceil(Math.max(...ys) / 50000) * 50000;
  const X = (v: number) => P.l + ((v - x0) / (x1 - x0)) * (W - P.l - P.r);
  const Y = (v: number) => H - P.b - ((v - y0) / (y1 - y0)) * (H - P.t - P.b);
  const yt = Array.from({ length: Math.round((y1 - y0) / 50000) + 1 }, (_, i) => y0 + i * 50000);
  const xt = Array.from({ length: Math.round((x1 - x0) / 10) + 1 }, (_, i) => x0 + i * 10);
  return (
    <div className="relative">
      <div className="mb-2 flex flex-wrap gap-4 text-xs text-slate-600 dark:text-slate-300">
        <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-[var(--color-series-1)] opacity-60" />過去の成約事例 {points.length} 件</span>
        <span className="inline-flex items-center gap-1.5"><span className="size-3 rotate-45 rounded-[2px] bg-[var(--color-series-2)]" />募集中の物件 {listings.length} 件</span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="面積と賃料の散布図">
        {yt.map((v) => <g key={v}><line x1={P.l} x2={W - P.r} y1={Y(v)} y2={Y(v)} className="stroke-slate-200 dark:stroke-white/[0.06]" />
          <text x={P.l - 8} y={Y(v) + 4} textAnchor="end" className="fill-slate-400 text-[10px]">{v / 10000}万</text></g>)}
        {xt.map((v) => <text key={v} x={X(v)} y={H - P.b + 16} textAnchor="middle" className="fill-slate-400 text-[10px]">{v}㎡</text>)}
        {points.map((p, i) => (
          <circle key={i} cx={X(p.area_sqm)} cy={Y(p.rent_yen)} r={4} fill="var(--color-series-1)" fillOpacity={0.45}
            onMouseEnter={() => setHover({ x: X(p.area_sqm), y: Y(p.rent_yen), text: `${p.station}・${p.area_sqm}㎡・${yen(p.rent_yen)}` })} onMouseLeave={() => setHover(null)} />
        ))}
        {listings.map((l) => {
          const cx0 = X(l.area_sqm), cy0 = Y(l.rent_yen), on = active === l.listing_id;
          return (
            <g key={l.listing_id} className="cursor-pointer" onClick={() => onPick(l.listing_id)}
              onMouseEnter={() => setHover({ x: cx0, y: cy0, text: `${l.property}：募集 ${yen(l.rent_yen)} ／ 推定 ${yen(l.estimate_yen)}` })} onMouseLeave={() => setHover(null)}>
              <line x1={cx0} x2={cx0} y1={Y(l.low_yen)} y2={Y(l.high_yen)} stroke="var(--color-series-2)" strokeWidth={on ? 3 : 1.5} strokeOpacity={0.6} />
              <rect x={cx0 - (on ? 7 : 5.5)} y={cy0 - (on ? 7 : 5.5)} width={on ? 14 : 11} height={on ? 14 : 11} transform={`rotate(45 ${cx0} ${cy0})`}
                fill="var(--color-series-2)" stroke="white" strokeWidth={2} />
            </g>
          );
        })}
        <text x={W / 2} y={H - 2} textAnchor="middle" className="fill-slate-500 text-[11px]">専有面積</text>
      </svg>
      {hover && (
        <div className="popover pointer-events-none absolute z-10 rounded-xl px-3 py-1.5 text-xs whitespace-nowrap" style={{ left: `${(hover.x / W) * 100}%`, top: `${(hover.y / H) * 100}%`, transform: "translate(-50%, -130%)" }}>{hover.text}</div>
      )}
      <p className="mt-1 text-[11px] text-slate-500">縦線は推定賃料の 80% 予測区間。物件をクリックすると根拠を表示します。</p>
    </div>
  );
}

function DeviationBar({ v }: { v: number }) {
  const w = Math.min(50, Math.abs(v) * 250);
  return (
    <div className="relative h-2.5 w-36 rounded-full bg-slate-200/70 dark:bg-white/[0.06]" title={`相場との差 ${pct(v)}`}>
      <span className="absolute top-0 left-1/2 h-full w-px bg-slate-400" />
      <span className={cx("absolute top-0 h-full rounded-full", v >= 0 ? "left-1/2 bg-[var(--color-status-serious)]" : "right-1/2 bg-[var(--color-series-1)]")} style={{ width: `${w}%` }} />
    </div>
  );
}

function PricingTab() {
  const toast = useToast();
  const [d, setD] = useState<Pricing | null>(null);
  const [pick, setPick] = useState<string | null>(null);
  const [form, setForm] = useState({ station: "桜町駅", walk_minutes: 7, area_sqm: 30, age_years: 10, floor: 3, structure: "RC", layout: "1K" });
  const [sim, setSim] = useState<{ estimate_yen: number; low_yen: number; high_yen: number; factors: Factor[]; comparables: Comp[] } | null>(null);
  useEffect(() => { api<Pricing>("/insights/pricing").then((r) => { setD(r); setPick(r.listings.find((l) => l.verdict !== "fair")?.listing_id ?? r.listings[0]?.listing_id ?? null); }).catch((e) => toast("error", e instanceof ApiError ? e.message : String(e))); }, [toast]);
  const sel = d?.listings.find((l) => l.listing_id === pick) ?? null;

  async function simulate() {
    try { setSim(await api("/insights/pricing/estimate", { method: "POST", body: JSON.stringify(form) })); }
    catch (e) { toast("error", e instanceof ApiError ? e.message : String(e)); }
  }
  const num = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [k]: Number(e.target.value) }));

  if (!d) return <Skeleton className="h-96 rounded-3xl" />;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-4">
        {[
          { icon: <BrainCircuit className="size-4" />, label: "学習した成約事例", value: `${d.model.samples} 件`, sub: d.model.method },
          { icon: <Gauge className="size-4" />, label: "交差検証の平均誤差", value: yen(d.model.cv_mae_yen), sub: `平均誤差率 ${pct(d.model.cv_mape)}` },
          { icon: <Target className="size-4" />, label: "予測区間（80%）", value: `±${yen(d.model.interval_half_width_yen)}`, sub: "残差から計算" },
          { icon: <TrendingUp className="size-4" />, label: "相場から ±10% 超", value: `${d.listings.filter((l) => l.verdict !== "fair").length} / ${d.listings.length} 件`, sub: "見直し候補" },
        ].map((k, i) => (
          <Card key={k.label} className="p-5" style={{ animationDelay: `${i * 50}ms` }}>
            <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">{k.label}<span className="text-brand-500">{k.icon}</span></div>
            <p className="mt-2 text-2xl font-semibold tracking-tight tabular-nums">{k.value}</p>
            <p className="mt-1 text-[11px] text-slate-500">{k.sub}</p>
          </Card>
        ))}
      </div>
      <p className="rounded-2xl border border-amber-300/50 bg-amber-50/60 px-4 py-2.5 text-xs text-amber-900 dark:border-amber-400/20 dark:bg-amber-400/[0.06] dark:text-amber-200">{d.model.note}。賃料を決めるのは担当者です。推定値は判断材料の一つとして使ってください。</p>

      <div className="grid gap-4 xl:grid-cols-5">
        <Card className="xl:col-span-3">
          <CardHeader icon={<BrainCircuit className="size-4" />} title="相場マップ" sub="成約事例の分布と、募集中の物件の位置" />
          <div className="px-5 pb-5"><Scatter points={d.points} listings={d.listings} active={pick} onPick={setPick} /></div>
        </Card>
        <Card className="xl:col-span-2">
          <CardHeader icon={<Target className="size-4" />} title={sel ? sel.property : "物件を選択"} sub={sel ? `${sel.layout}・${sel.area_sqm}㎡・徒歩${sel.walk_minutes}分・築${sel.age_years}年` : ""} />
          {sel && (
            <div className="space-y-4 px-6 pb-6">
              <div className="flex items-end justify-between">
                <div><p className="text-xs text-slate-500">推定賃料（80% 区間）</p>
                  <p className="text-3xl font-semibold tracking-tight tabular-nums">{yen(sel.estimate_yen)}</p>
                  <p className="text-xs text-slate-500 tabular-nums">{yen(sel.low_yen)} 〜 {yen(sel.high_yen)}</p></div>
                <div className="text-right"><p className="text-xs text-slate-500">現在の募集賃料</p>
                  <p className="text-xl font-semibold tabular-nums">{yen(sel.rent_yen)}</p>
                  <Chip tone={sel.verdict === "fair" ? "good" : sel.verdict === "high" ? "warning" : "info"}>
                    {sel.verdict === "fair" ? "相場の範囲内" : sel.verdict === "high" ? `相場より ${pct(sel.deviation)} 高い` : `相場より ${pct(-sel.deviation)} 安い`}
                  </Chip></div>
              </div>
              <div>
                <p className="mb-2 text-xs font-medium text-slate-500">推定の根拠（平均的な物件との差）</p>
                <ul className="space-y-1.5">{sel.factors.slice(0, 6).map((f) => (
                  <li key={f.factor} className="flex items-center gap-2 text-sm">
                    <span className="w-28 shrink-0 text-slate-600 dark:text-slate-300">{f.factor}</span>
                    <div className="relative h-2 flex-1 rounded-full bg-slate-200/60 dark:bg-white/[0.05]">
                      <span className="absolute top-0 left-1/2 h-full w-px bg-slate-400" />
                      <span className={cx("absolute top-0 h-full rounded-full", f.yen >= 0 ? "left-1/2 bg-emerald-500" : "right-1/2 bg-rose-400")}
                        style={{ width: `${Math.min(50, (Math.abs(f.yen) / 60000) * 50)}%` }} />
                    </div>
                    <span className={cx("w-20 text-right text-xs tabular-nums", f.yen >= 0 ? "text-emerald-600 dark:text-emerald-300" : "text-rose-600 dark:text-rose-300")}>{f.yen >= 0 ? "+" : ""}{f.yen.toLocaleString()}円</span>
                  </li>))}</ul>
              </div>
              <div>
                <p className="mb-2 text-xs font-medium text-slate-500">条件の近い成約事例</p>
                <ul className="space-y-1.5">{sel.comparables.map((c, i) => (
                  <li key={i} className="flex items-center justify-between rounded-xl bg-slate-900/[0.03] px-3 py-2 text-xs dark:bg-white/[0.04]">
                    <span>{c.station}・徒歩{c.walk_minutes}分・{c.area_sqm}㎡・築{c.age_years}年・{c.floor}階</span>
                    <b className="tabular-nums">{yen(c.rent_yen)}</b></li>))}</ul>
              </div>
            </div>
          )}
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-5">
        <Card className="xl:col-span-3">
          <CardHeader icon={<TrendingDown className="size-4" />} title="募集中の物件と相場の差" sub="右（オレンジ）は相場より高い、左（青）は安い" />
          <div className="overflow-x-auto px-3 pb-4">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-slate-500"><tr>{["物件", "状態", "募集賃料", "推定賃料", "相場との差", ""].map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr></thead>
              <tbody>{d.listings.map((l) => (
                <tr key={l.listing_id} onClick={() => setPick(l.listing_id)} className={cx("cursor-pointer border-t border-slate-200/60 transition hover:bg-slate-900/[0.02] dark:border-white/[0.05] dark:hover:bg-white/[0.03]", pick === l.listing_id && "bg-brand-500/[0.06]")}>
                  <td className="px-3 py-2.5">{l.property}</td>
                  <td className="px-3 py-2.5"><StatusChip status={l.status} /></td>
                  <td className="px-3 py-2.5 tabular-nums">{yen(l.rent_yen)}</td>
                  <td className="px-3 py-2.5 tabular-nums text-slate-500">{yen(l.estimate_yen)}</td>
                  <td className="px-3 py-2.5"><DeviationBar v={l.deviation} /></td>
                  <td className="px-3 py-2.5 text-xs tabular-nums">{l.deviation >= 0 ? "+" : ""}{pct(l.deviation)}</td>
                </tr>))}</tbody>
            </table>
          </div>
        </Card>
        <Card className="xl:col-span-2">
          <CardHeader icon={<Calculator className="size-4" />} title="賃料シミュレーター" sub="条件を入れて相場を試算" />
          <div className="grid grid-cols-2 gap-3 px-6">
            <label className="col-span-2 text-xs text-slate-500">駅<select className="mt-1 w-full" value={form.station} onChange={(e) => setForm((f) => ({ ...f, station: e.target.value }))}>{d.model.stations.map((s) => <option key={s}>{s}</option>)}</select></label>
            {([["area_sqm", "面積（㎡）"], ["walk_minutes", "駅徒歩（分）"], ["age_years", "築年数"], ["floor", "階"]] as const).map(([k, l]) => (
              <label key={k} className="text-xs text-slate-500">{l}<input type="number" className="mt-1 w-full" value={form[k]} onChange={num(k)} /></label>))}
            <label className="text-xs text-slate-500">構造<select className="mt-1 w-full" value={form.structure} onChange={(e) => setForm((f) => ({ ...f, structure: e.target.value }))}><option>RC</option><option>SRC</option><option>木造</option></select></label>
            <label className="text-xs text-slate-500">間取り<select className="mt-1 w-full" value={form.layout} onChange={(e) => setForm((f) => ({ ...f, layout: e.target.value }))}>{["1K", "1DK", "1LDK", "2DK", "2LDK", "3LDK"].map((x) => <option key={x}>{x}</option>)}</select></label>
          </div>
          <div className="px-6 py-4"><Button className="w-full" onClick={simulate} icon={<Calculator className="size-4" />}>試算する</Button></div>
          {sim && (
            <div className="mx-6 mb-6 rounded-2xl bg-gradient-to-br from-brand-500/15 to-emerald-500/10 p-4 animate-toast-in">
              <p className="text-xs text-slate-500">推定賃料</p>
              <p className="text-3xl font-semibold tracking-tight tabular-nums">{yen(sim.estimate_yen)}</p>
              <p className="text-xs text-slate-500 tabular-nums">80% 区間 {yen(sim.low_yen)} 〜 {yen(sim.high_yen)}</p>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

function MarketingTab() {
  const [d, setD] = useState<Marketing | null>(null);
  useEffect(() => { api<Marketing>("/insights/marketing").then(setD).catch(() => {}); }, []);
  const maxRate = useMemo(() => Math.max(0.01, ...(d?.response_buckets.map((b) => b.viewing_rate ?? 0) ?? [0])), [d]);
  if (!d) return <Skeleton className="h-96 rounded-3xl" />;
  const stages = ["inquiries", "contacted", "viewing", "applying", "won"] as const;
  const stageLabel = { inquiries: "反響", contacted: "連絡", viewing: "内見", applying: "申込", won: "成約" };
  return (
    <div className="space-y-4">
      <p className="rounded-2xl border border-amber-300/50 bg-amber-50/60 px-4 py-2.5 text-xs text-amber-900 dark:border-amber-400/20 dark:bg-amber-400/[0.06] dark:text-amber-200">{d.note}</p>
      <div className="grid gap-4 xl:grid-cols-5">
        <Card className="xl:col-span-3">
          <CardHeader icon={<Megaphone className="size-4" />} title="流入元ごとのファネル" sub="反響から成約まで、各段階に到達した件数と成約率" />
          <div className="space-y-4 px-6 pb-6">
            {d.channels.map((c) => (
              <div key={c.source}>
                <div className="mb-1.5 flex items-baseline justify-between text-sm">
                  <span className="font-medium">{c.label}</span>
                  <span className="text-xs text-slate-500">成約率 <b className="text-slate-800 dark:text-slate-100">{pct(c.win_rate)}</b>・内見率 {pct(c.viewing_rate)}・初回連絡の中央値 {c.median_response_min ?? "-"} 分</span>
                </div>
                <div className="flex gap-1">
                  {stages.map((s, i) => (
                    <div key={s} className="flex-1" title={`${stageLabel[s]} ${c[s]} 件`}>
                      <div className="h-7 rounded-md bg-slate-100 dark:bg-white/[0.04]">
                        <div className="flex h-full items-center justify-center rounded-md text-[11px] font-semibold text-white transition-all duration-700"
                          style={{ width: `${Math.max(14, (c[s] / c.inquiries) * 100)}%`, background: `var(--color-series-${i + 1})` }}>{c[s]}</div>
                      </div>
                    </div>))}
                </div>
              </div>
            ))}
            <div className="flex flex-wrap gap-3 pt-1 text-[11px] text-slate-500">
              {stages.map((s, i) => <span key={s} className="inline-flex items-center gap-1"><span className="size-2.5 rounded-[3px]" style={{ background: `var(--color-series-${i + 1})` }} />{stageLabel[s]}</span>)}
            </div>
          </div>
        </Card>
        <Card className="xl:col-span-2">
          <CardHeader icon={<Timer className="size-4" />} title="初回連絡の速さと内見率" sub="反響から初回連絡までの時間帯別" />
          <div className="space-y-3 px-6 pb-6">
            {d.response_buckets.map((b) => (
              <div key={b.bucket} className="flex items-center gap-3 text-sm">
                <span className="w-20 shrink-0 text-xs text-slate-500">{b.bucket}</span>
                <div className="h-8 flex-1 rounded-lg bg-slate-100 dark:bg-white/[0.04]">
                  <div className="flex h-full items-center justify-end rounded-lg bg-gradient-to-r from-brand-500 to-emerald-500 pr-2 text-xs font-semibold text-white transition-all duration-700"
                    style={{ width: `${Math.max(10, ((b.viewing_rate ?? 0) / maxRate) * 100)}%` }}>{b.viewing_rate === null ? "-" : pct(b.viewing_rate)}</div>
                </div>
                <span className="w-12 text-right text-[11px] text-slate-500">{b.deals}件</span>
              </div>))}
            <p className="pt-1 text-xs text-slate-500">対応が速いほど内見に進みやすい傾向。まず「15 分以内の初回連絡」を目標にします。</p>
          </div>
        </Card>
      </div>
      <Card>
        <CardHeader icon={<Target className="size-4" />} title="今日優先して連絡する顧客（リードスコア）" sub="規則に基づく 0〜100 点。理由を必ず表示します" />
        <ul className="grid gap-3 px-4 pb-4 md:grid-cols-2 xl:grid-cols-3">
          {d.leads.map((l, i) => (
            <li key={l.deal_id} className="popover flex gap-4 rounded-2xl p-4 animate-rise" style={{ animationDelay: `${i * 40}ms` }}>
              <div className="relative grid size-14 shrink-0 place-items-center">
                <svg viewBox="0 0 36 36" className="absolute inset-0 -rotate-90"><circle cx="18" cy="18" r="15.5" fill="none" strokeWidth="3.5" className="stroke-slate-200 dark:stroke-white/10" />
                  <circle cx="18" cy="18" r="15.5" fill="none" strokeWidth="3.5" strokeLinecap="round" stroke="url(#lg)" strokeDasharray={`${(l.score / 100) * 97.4} 97.4`} />
                  <defs><linearGradient id="lg"><stop offset="0%" stopColor="oklch(0.6 0.21 195)" /><stop offset="100%" stopColor="oklch(0.7 0.17 155)" /></linearGradient></defs></svg>
                <span className="text-sm font-semibold tabular-nums">{l.score}</span>
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2"><p className="truncate font-medium">{l.customer}</p><StatusChip status={l.stage} /></div>
                <p className="text-[11px] text-slate-500">{l.source}{l.listing_no && `・${l.listing_no}`}</p>
                <ul className="mt-1.5 space-y-0.5 text-[11px] text-slate-600 dark:text-slate-300">{l.reasons.map((r) => <li key={r}>・{r}</li>)}</ul>
              </div>
            </li>))}
        </ul>
      </Card>
    </div>
  );
}

function InsightsInner() {
  const params = useSearchParams();
  const [tab, setTab] = useState(params.get("tab") ?? "pricing");
  return (
    <>
      <PageHeader eyebrow="Intelligence" title={<>データ<span className="text-gradient">分析</span></>}
        sub="成約データから相場を推定する AI 賃料査定と、流入元・対応速度から集客を改善するマーケティング分析。" />
      <div role="tablist" className="glass mb-5 inline-flex rounded-2xl p-1">
        {[["pricing", "AI 賃料査定", BrainCircuit], ["marketing", "集客分析", Megaphone]].map(([k, l, Icon]) => {
          const I = Icon as typeof BrainCircuit;
          return (
            <button key={k as string} role="tab" aria-selected={tab === k} onClick={() => setTab(k as string)}
              className={cx("inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-medium transition", tab === k ? "bg-white text-slate-900 shadow dark:bg-white/15 dark:text-white" : "text-slate-500 hover:text-slate-800 dark:text-slate-400")}>
              <I className="size-4" />{l as string}
            </button>
          );
        })}
      </div>
      {tab === "pricing" ? <PricingTab /> : <MarketingTab />}
    </>
  );
}

export default function InsightsPage() {
  return <Suspense><InsightsInner /></Suspense>;
}
