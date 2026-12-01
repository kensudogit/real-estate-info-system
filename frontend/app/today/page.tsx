"use client";

import {
  ArrowRight, BellRing, Building2, Check, CircleSlash, Copy, FileSignature, Inbox, KanbanSquare, Landmark, ListChecks, RefreshCw,
  ShieldAlert, Sparkles, TrendingUp, X,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type ComponentType } from "react";
import { ReplyDraft } from "@/components/ReplyDraft";
import { useToast } from "@/components/Toast";
import { Button, Card, Empty, PageHeader, Skeleton, cx } from "@/components/ui";
import { ApiError, api, yen } from "@/lib/api";

type Action = { type: "reply" | "allocate" | "reprice" | "dunning" | "sync" | "open"; label: string; href?: string; deal_id?: string; version?: number;
  txn_id?: string; invoice_id?: string; amount_yen?: number; score?: number; listing_id?: string; rent_yen?: number; estimate_yen?: number;
  low_yen?: number; high_yen?: number; invoice_no?: string; text?: string };
type Item = { key: string; kind: string; kind_label: string; priority: number; urgency: "now" | "today" | "week"; title: string; detail: string;
  impact?: string; impact_tone?: "gain" | "risk"; reasons: string[]; action: Action };
type Queue = { today: string; items: Item[]; counts: Record<string, number>; dismissed_today: number; ai_ready: number; dismiss_reasons: string[] };

const KIND_ICON: Record<string, ComponentType<{ className?: string }>> = {
  compliance: ShieldAlert, reply: Inbox, followup: KanbanSquare, allocate: Landmark, reprice: TrendingUp, brokerage: FileSignature, dunning: BellRing,
};
const URGENCY = {
  now: { label: "今すぐ", ring: "stroke-rose-500", chip: "bg-rose-500/12 text-rose-700 dark:text-rose-300" },
  today: { label: "今日中", ring: "stroke-amber-500", chip: "bg-amber-500/12 text-amber-700 dark:text-amber-300" },
  week: { label: "今週", ring: "stroke-sky-500", chip: "bg-sky-500/12 text-sky-700 dark:text-sky-300" },
};

function PriorityRing({ value, urgency }: { value: number; urgency: Item["urgency"] }) {
  const r = 17, c = 2 * Math.PI * r;
  return (
    <div className="relative grid size-11 shrink-0 place-items-center" title={`優先度 ${value}`}>
      <svg viewBox="0 0 40 40" className="absolute inset-0 -rotate-90">
        <circle cx="20" cy="20" r={r} className="fill-none stroke-slate-900/[0.07] dark:stroke-white/10" strokeWidth="3.5" />
        <circle cx="20" cy="20" r={r} className={cx("fill-none transition-all", URGENCY[urgency].ring)} strokeWidth="3.5" strokeLinecap="round"
          strokeDasharray={`${(c * value) / 100} ${c}`} />
      </svg>
      <span className="text-xs font-bold tabular-nums">{value}</span>
    </div>
  );
}

function RepriceDialog({ a, title, onDone, onClose }: { a: Action; title: string; onDone: () => void; onClose: () => void }) {
  const toast = useToast();
  const [rent, setRent] = useState(String(a.estimate_yen ?? ""));
  const [busy, setBusy] = useState(false);
  const diff = Number(rent) - (a.rent_yen ?? 0);
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4 backdrop-blur-sm" onClick={onClose}>
      <Card className="w-full max-w-md p-6" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true" aria-label="賃料の見直し">
        <p className="font-semibold">{title}</p>
        <p className="mt-1 text-xs text-slate-500">AI の相場推定 {yen(a.estimate_yen)}（80% 区間 {yen(a.low_yen)}〜{yen(a.high_yen)}）。最終的な賃料は担当者が決めます。</p>
        <div className="mt-4 grid grid-cols-2 gap-3 text-sm">
          <div className="rounded-xl bg-slate-900/[0.04] p-3 dark:bg-white/[0.05]"><p className="text-xs text-slate-500">現在の募集賃料</p><p className="mt-1 text-lg font-semibold tabular-nums">{yen(a.rent_yen)}</p></div>
          <label className="rounded-xl bg-brand-500/10 p-3"><span className="text-xs text-slate-500">新しい賃料</span>
            <input type="number" step={500} value={rent} onChange={(e) => setRent(e.target.value)} className="mt-1 w-full text-lg font-semibold tabular-nums" aria-label="新しい賃料" />
          </label>
        </div>
        <p className={cx("mt-2 text-xs tabular-nums", diff >= 0 ? "text-emerald-700 dark:text-emerald-300" : "text-amber-700 dark:text-amber-300")}>
          月 {diff >= 0 ? "+" : ""}{diff.toLocaleString("ja-JP")}円 ／ 年 {diff >= 0 ? "+" : ""}{(diff * 12).toLocaleString("ja-JP")}円。変更すると掲載中のポータルへ自動で反映します。
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>やめる</Button>
          <Button loading={busy} disabled={!Number(rent)} onClick={async () => {
            setBusy(true);
            try {
              const r = await api<{ outcome: string }>(`/insights/pricing/${a.listing_id}/apply`, { method: "POST", body: JSON.stringify({ version: a.version, rent_yen: Number(rent) }) });
              toast("success", r.outcome === "accepted" ? "AI の推定どおりに変更しました" : "調整した賃料で変更しました");
              onDone();
            } catch (e) { toast("error", e instanceof ApiError ? e.message : String(e)); } finally { setBusy(false); }
          }}>この賃料に変更</Button>
        </div>
      </Card>
    </div>
  );
}

function DunningDialog({ a, title, itemKey, onDone, onClose }: { a: Action; title: string; itemKey: string; onDone: () => void; onClose: () => void }) {
  const [text, setText] = useState(a.text ?? "");
  const [copied, setCopied] = useState(false);
  const logged = useRef(false);
  const log = (used: boolean) => {
    if (logged.current) return;
    logged.current = true;
    api("/ai/decisions", { method: "POST", body: JSON.stringify({ kind: "dunning", ref: itemKey, used, original: a.text ?? "", final: used ? text : "",
      reason: used ? null : "下書きを使わずに閉じた" }) }).catch(() => {});
  };
  const close = () => { if (!copied) log(false); onClose(); };
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4 backdrop-blur-sm" onClick={close}>
      <Card className="w-full max-w-xl p-6" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true" aria-label="督促文の下書き">
        <p className="font-semibold">督促文の下書き</p>
        <p className="mt-1 text-xs text-slate-500">{title}。丁寧な文面を用意しました。自動では送信しません。</p>
        <textarea className="mt-4 h-56 w-full text-sm leading-relaxed" value={text} onChange={(e) => setText(e.target.value)} aria-label="督促文" />
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="ghost" onClick={close}>閉じる</Button>
          <Button icon={copied ? <Check className="size-4" /> : <Copy className="size-4" />} onClick={async () => {
            await navigator.clipboard.writeText(text);
            setCopied(true);
            log(true);
            setTimeout(onDone, 900);
          }}>{copied ? "コピーしました" : "コピーして使う"}</Button>
        </div>
      </Card>
    </div>
  );
}

export default function TodayPage() {
  const toast = useToast();
  const router = useRouter();
  const [q, setQ] = useState<Queue | null>(null);
  const [filter, setFilter] = useState("all");
  const [busy, setBusy] = useState<string | null>(null);
  const [done, setDone] = useState<string[]>([]);
  const [dismissFor, setDismissFor] = useState<string | null>(null);
  const [reply, setReply] = useState<Item | null>(null);
  const [reprice, setReprice] = useState<Item | null>(null);
  const [dunning, setDunning] = useState<Item | null>(null);

  const load = useCallback(() => api<Queue>("/work-queue").then(setQ), []);
  useEffect(() => { load().catch((e) => toast("error", e instanceof ApiError ? e.message : String(e))); }, [load, toast]);

  const finish = useCallback((key: string, msg?: string) => {
    setDone((d) => [...d, key]);
    if (msg) toast("success", msg);
    setTimeout(() => { load(); setDone((d) => d.filter((k) => k !== key)); }, 450);
  }, [load, toast]);

  async function act(i: Item) {
    const a = i.action;
    if (a.type === "open" && a.href) return router.push(a.href);
    if (a.type === "reply") return setReply(i);
    if (a.type === "reprice") return setReprice(i);
    if (a.type === "dunning") return setDunning(i);
    setBusy(i.key);
    try {
      if (a.type === "allocate") {
        await api(`/bank/transactions/${a.txn_id}/allocate`, { method: "POST", body: JSON.stringify({ invoice_id: a.invoice_id, amount_yen: a.amount_yen }) });
        finish(i.key, "AI 候補で消し込みました");
      } else if (a.type === "sync") {
        await api("/portal/sync", { method: "POST" });
        finish(i.key, "ポータルの取り下げを再実行しました");
      }
    } catch (e) { toast("error", e instanceof ApiError ? e.message : String(e)); } finally { setBusy(null); }
  }

  async function dismiss(i: Item, reason: string) {
    setDismissFor(null);
    await api("/work-queue/dismiss", { method: "POST", body: JSON.stringify({ key: i.key, kind: i.kind, reason }) });
    finish(i.key, "今日のリストから外しました（理由は改善に使います）");
  }

  const items = useMemo(() => (q?.items ?? []).filter((i) => filter === "all" || i.kind === filter), [q, filter]);
  const urgent = q?.items.filter((i) => i.urgency === "now").length ?? 0;
  const kinds = useMemo(() => Object.entries(q?.counts ?? {}).filter(([, n]) => n > 0), [q]);

  return (
    <>
      <PageHeader eyebrow="AI Work Queue" title="今日の仕事"
        sub="反響・入金・募集・媒介・請求から、今日やるべきことを AI が優先度順に並べ、次の一手を用意しました。上から片付けてください。"
        actions={<Button variant="secondary" icon={<RefreshCw className="size-4" />} onClick={() => load()}>更新</Button>} />

      <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
          { label: "今日のタスク", value: q?.items.length, icon: ListChecks, tone: "from-sky-500 to-cyan-500" },
          { label: "今すぐ対応", value: urgent, icon: ShieldAlert, tone: "from-rose-500 to-red-500" },
          { label: "AI がすぐ実行できる", value: q?.ai_ready, icon: Sparkles, tone: "from-violet-500 to-indigo-500" },
          { label: "今日見送った", value: q?.dismissed_today, icon: CircleSlash, tone: "from-slate-500 to-slate-700" },
        ].map((k) => (
          <Card key={k.label} className="flex items-center gap-3 p-4">
            <span className={cx("grid size-10 place-items-center rounded-xl bg-gradient-to-br text-white", k.tone)}><k.icon className="size-5" /></span>
            <div><p className="text-xs text-slate-500">{k.label}</p><p className="text-2xl font-semibold tabular-nums">{k.value ?? "–"}</p></div>
          </Card>
        ))}
      </div>

      <div role="tablist" className="mb-3 flex flex-wrap gap-1.5">
        {[["all", "すべて", q?.items.length ?? 0] as const, ...kinds.map(([k, n]) => [k, q?.items.find((i) => i.kind === k)?.kind_label ?? k, n] as const)].map(([k, l, n]) => (
          <button key={k} role="tab" aria-selected={filter === k} onClick={() => setFilter(k)}
            className={cx("rounded-full px-3 py-1.5 text-xs font-medium transition", filter === k ? "bg-brand-600 text-white shadow" : "bg-slate-900/[0.05] text-slate-600 hover:bg-slate-900/10 dark:bg-white/[0.06] dark:text-slate-300")}>
            {l}<span className="ml-1 opacity-70 tabular-nums">{n}</span>
          </button>
        ))}
      </div>

      <div className="space-y-2.5">
        {q === null && <><Skeleton className="h-24" /><Skeleton className="h-24" /><Skeleton className="h-24" /></>}
        {q && items.length === 0 && (
          <Card><Empty icon={<Check className="size-6" />} title="今日の仕事はすべて片付きました" sub="新しい反響や入金が届くと、ここに並びます。" /></Card>
        )}
        {items.map((i) => {
          const Icon = KIND_ICON[i.kind] ?? Building2;
          const aiAction = i.action.type !== "open";
          return (
            <Card key={i.key} className={cx("flex flex-wrap items-center gap-4 p-4 transition-all duration-500", done.includes(i.key) && "translate-x-6 opacity-0")}>
              <PriorityRing value={i.priority} urgency={i.urgency} />
              <div className="min-w-0 flex-1 basis-72">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1 rounded-md bg-slate-900/[0.05] px-1.5 py-0.5 text-[11px] font-medium text-slate-600 dark:bg-white/[0.06] dark:text-slate-300">
                    <Icon className="size-3" />{i.kind_label}</span>
                  <span className={cx("rounded-md px-1.5 py-0.5 text-[11px] font-semibold", URGENCY[i.urgency].chip)}>{URGENCY[i.urgency].label}</span>
                </div>
                <p className="mt-1 font-semibold">{i.title}</p>
                <p className="text-xs text-slate-500">{i.detail}</p>
                {i.impact && <p className={cx("mt-1 text-xs font-medium", i.impact_tone === "risk" ? "text-amber-700 dark:text-amber-300" : "text-emerald-700 dark:text-emerald-300")}>{i.impact}</p>}
                {i.reasons.length > 0 && (
                  <div className="mt-1.5 flex flex-wrap gap-1">{i.reasons.map((r) => (
                    <span key={r} className="rounded-md bg-slate-900/[0.04] px-1.5 py-0.5 text-[11px] text-slate-600 dark:bg-white/[0.05] dark:text-slate-300">{r}</span>))}</div>
                )}
              </div>
              <div className="relative flex shrink-0 items-center gap-2">
                <Button variant={aiAction ? "primary" : "secondary"} loading={busy === i.key} onClick={() => act(i)}
                  icon={aiAction ? <Sparkles className="size-4" /> : <ArrowRight className="size-4" />}>{i.action.label}</Button>
                <button aria-label="見送る" title="見送る（理由を選ぶ）" onClick={() => setDismissFor(dismissFor === i.key ? null : i.key)}
                  className="rounded-lg p-2 text-slate-400 transition hover:bg-slate-900/5 hover:text-slate-600 dark:hover:bg-white/10"><X className="size-4" /></button>
                {dismissFor === i.key && (
                  <div className="popover absolute right-0 top-11 z-20 w-56 rounded-2xl p-1.5 text-sm shadow-xl">
                    <p className="px-2.5 py-1.5 text-[11px] text-slate-500">見送る理由（AI の改善に使います）</p>
                    {q?.dismiss_reasons.map((r) => (
                      <button key={r} onClick={() => dismiss(i, r)} className="block w-full rounded-lg px-2.5 py-1.5 text-left hover:bg-slate-900/5 dark:hover:bg-white/10">{r}</button>
                    ))}
                  </div>
                )}
              </div>
            </Card>
          );
        })}
      </div>

      {reply && reply.action.deal_id && (
        <ReplyDraft dealId={reply.action.deal_id} deal={{ version: reply.action.version ?? 1, stage: "new" }}
          onClose={() => { setReply(null); load(); }} onContacted={() => finish(reply.key, "連絡済にしました")} />
      )}
      {reprice && <RepriceDialog a={reprice.action} title={reprice.title} onClose={() => setReprice(null)} onDone={() => { const k = reprice.key; setReprice(null); finish(k); }} />}
      {dunning && <DunningDialog a={dunning.action} title={dunning.title} itemKey={dunning.key} onClose={() => setDunning(null)}
        onDone={() => { setDunning(null); toast("success", "督促文をコピーしました。送付後に入金を確認してください"); }} />}
    </>
  );
}
