"use client";

import { CalendarClock, Clock, GripVertical, Inbox, Merge, Sparkles, Users } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ReplyDraft } from "@/components/ReplyDraft";
import { useToast } from "@/components/Toast";
import { Button, Card, CardHeader, Chip, PageHeader, Skeleton, cx } from "@/components/ui";
import { ApiError, DEAL_NEXT, STATUS, api, fmtDate } from "@/lib/api";

type DealT = { id: string; stage: string; version: number; assignee: string | null; customer: { id: string; name: string; kana: string | null };
  listing_no: string | null; received_at: string; first_contacted_at: string | null; next_contact_on: string | null; lost_reason: string | null };
type Dup = { id: string; name: string; kana: string | null; created_at: string }[];

const COLUMNS = ["new", "contacted", "viewing", "applying", "won", "lost"];
const COL_TONE: Record<string, string> = {
  new: "from-rose-500/20", contacted: "from-sky-500/20", viewing: "from-violet-500/20", applying: "from-amber-500/20", won: "from-emerald-500/20", lost: "from-slate-500/15",
};
const LOST_REASONS = ["他社で決定", "条件不一致", "連絡不通", "検討中止", "その他"];

function elapsed(iso: string): string {
  const m = Math.floor((Date.now() - new Date(iso).getTime()) / 60000);
  if (m < 60) return `${m}分前`;
  if (m < 1440) return `${Math.floor(m / 60)}時間前`;
  return `${Math.floor(m / 1440)}日前`;
}

export default function DealsPage() {
  const toast = useToast();
  const [deals, setDeals] = useState<DealT[] | null>(null);
  const [dups, setDups] = useState<Dup[]>([]);
  const [drag, setDrag] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const [lostFor, setLostFor] = useState<DealT | null>(null);
  const [reason, setReason] = useState(LOST_REASONS[0]);
  const [replyFor, setReplyFor] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [d, g] = await Promise.all([api<{ items: DealT[] }>("/deals"), api<{ groups: Dup[] }>("/customers/duplicates")]);
    setDeals(d.items);
    setDups(g.groups);
  }, []);
  useEffect(() => { load().catch(() => setDeals([])); }, [load]);

  const byCol = useMemo(() => Object.fromEntries(COLUMNS.map((c) => [c, (deals ?? []).filter((d) => d.stage === c)])), [deals]);

  async function move(d: DealT, to: string, lost_reason?: string) {
    if (d.stage === to) return;
    if (!DEAL_NEXT[d.stage].includes(to)) { toast("error", `${STATUS[d.stage].label}から${STATUS[to].label}には移せません`); return; }
    if (to === "lost" && !lost_reason) { setLostFor(d); return; }
    const prev = deals;
    setDeals((ds) => ds && ds.map((x) => (x.id === d.id ? { ...x, stage: to } : x)));  // 先に画面へ反映
    try {
      await api(`/deals/${d.id}`, { method: "PATCH", body: JSON.stringify({ stage: to, version: d.version, lost_reason }) });
      await load();
    } catch (e) {
      setDeals(prev);
      toast("error", e instanceof ApiError ? e.message : String(e));
    }
  }

  async function intakeDemo() {
    const r = await api<{ created: number; duplicates: number }>("/inquiries/demo", { method: "POST" });
    toast("success", r.created ? `反響 ${r.created} 件を取り込みました` : "同じ反響メールは取り込み済みです（二重に登録しません）");
    await load();
  }

  async function merge(g: Dup) {
    await api("/customers/merge", { method: "POST", body: JSON.stringify({ keep_id: g[0].id, merge_ids: g.slice(1).map((c) => c.id) }) });
    toast("success", `${g[0].name} に統合しました`);
    await load();
  }

  return (
    <>
      <PageHeader eyebrow="Pipeline" title="反響・追客" sub="カードをドラッグして段階を進めます。許可された段階にだけ移動でき、失注には理由が必要です。"
        actions={<Button onClick={intakeDemo} icon={<Inbox className="size-4" />}>反響メールを取り込む（デモ）</Button>} />

      {dups.length > 0 && (
        <Card className="mb-4 p-5">
          <p className="mb-3 flex items-center gap-2 text-sm font-semibold"><Users className="size-4 text-brand-500" />同一人物の可能性がある顧客（電話番号・メールが一致）</p>
          <div className="flex flex-wrap gap-3">
            {dups.map((g) => (
              <div key={g.map((c) => c.id).join()} className="flex items-center gap-3 rounded-2xl border border-slate-200/70 px-4 py-2.5 dark:border-white/10">
                <span className="text-sm">{g.map((c) => c.name).join(" ／ ")}</span>
                <Button variant="secondary" className="!py-1 text-xs" onClick={() => merge(g)} icon={<Merge className="size-3.5" />}>統合する</Button>
              </div>
            ))}
          </div>
          <p className="mt-2 text-xs text-slate-500">自動では統合しません。内容を確認してから統合してください。</p>
        </Card>
      )}

      <div className="grid gap-3 overflow-x-auto pb-2 md:grid-cols-3 xl:grid-cols-6">
        {COLUMNS.map((col) => (
          <div key={col}
            onDragOver={(e) => { e.preventDefault(); setOver(col); }}
            onDragLeave={() => setOver((o) => (o === col ? null : o))}
            onDrop={(e) => { e.preventDefault(); setOver(null); const d = deals?.find((x) => x.id === drag); if (d) move(d, col); }}
            className={cx("glass flex min-h-[420px] min-w-[220px] flex-col rounded-3xl bg-gradient-to-b to-transparent p-3 transition", COL_TONE[col],
              over === col && "scale-[1.01] ring-2 ring-brand-400")}>
            <div className="mb-3 flex items-center justify-between px-1">
              <p className="text-sm font-semibold">{STATUS[col].label}</p>
              <span className="rounded-full bg-slate-900/[0.06] px-2 text-xs font-semibold tabular-nums dark:bg-white/10">{byCol[col]?.length ?? 0}</span>
            </div>
            <div className="flex flex-1 flex-col gap-2">
              {deals === null && <Skeleton className="h-24" />}
              {byCol[col]?.map((d) => {
                const late = d.stage === "new" && Date.now() - new Date(d.received_at).getTime() > 30 * 60000;
                return (
                  <article key={d.id} draggable onDragStart={() => setDrag(d.id)} onDragEnd={() => setDrag(null)}
                    className={cx("popover group cursor-grab rounded-2xl p-3 text-sm transition hover:-translate-y-0.5 active:cursor-grabbing",
                      drag === d.id && "opacity-40", late && "ring-2 ring-status-critical/60")}>
                    <div className="flex items-start gap-2">
                      <GripVertical className="mt-0.5 size-4 shrink-0 text-slate-300 group-hover:text-slate-500" />
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-medium">{d.customer.name}</p>
                        {d.listing_no && <p className="font-mono text-[10px] text-slate-500">{d.listing_no}</p>}
                      </div>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
                      <span className={cx("inline-flex items-center gap-1", late ? "font-semibold text-rose-600 dark:text-rose-300" : "text-slate-500")}>
                        <Clock className="size-3" />{late ? `未対応 ${elapsed(d.received_at)}` : elapsed(d.received_at)}
                      </span>
                      {d.next_contact_on && d.stage !== "won" && d.stage !== "lost" && (
                        <span className="inline-flex items-center gap-1 text-slate-500"><CalendarClock className="size-3" />次回 {fmtDate(d.next_contact_on)}</span>
                      )}
                      {d.lost_reason && <Chip>{d.lost_reason}</Chip>}
                    </div>
                    {(d.stage === "new" || d.stage === "contacted") && (
                      <button onClick={() => setReplyFor(d.id)} draggable={false}
                        className="mt-2 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-gradient-to-r from-brand-500/15 to-violet-500/15 px-2 py-1 text-xs font-medium text-brand-700 transition hover:from-brand-500/25 hover:to-violet-500/25 dark:text-brand-200">
                        <Sparkles className="size-3.5" />AI 返信下書き
                      </button>
                    )}
                    <select aria-label="段階を変更" className="mt-2 w-full !py-1 text-xs md:hidden" value={d.stage} onChange={(e) => move(d, e.target.value)}>
                      {[d.stage, ...DEAL_NEXT[d.stage]].map((s) => <option key={s} value={s}>{STATUS[s].label}</option>)}
                    </select>
                  </article>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      {replyFor && (() => { const rd = deals?.find((x) => x.id === replyFor); return (
        <ReplyDraft dealId={replyFor} deal={rd ? { version: rd.version, stage: rd.stage } : undefined}
          onClose={() => setReplyFor(null)} onContacted={() => { toast("success", "連絡済にしました"); load(); }} />); })()}

      {lostFor && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4 backdrop-blur-sm" onClick={() => setLostFor(null)}>
          <Card className="w-full max-w-sm p-6" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true" aria-label="失注の理由">
            <CardHeader title="失注の理由" sub={lostFor.customer.name} />
            <div className="space-y-2 px-6">
              {LOST_REASONS.map((r) => (
                <label key={r} className="flex items-center gap-2 text-sm"><input type="radio" name="reason" checked={reason === r} onChange={() => setReason(r)} />{r}</label>
              ))}
            </div>
            <div className="mt-5 flex justify-end gap-2 px-6 pb-2">
              <Button variant="ghost" onClick={() => setLostFor(null)}>やめる</Button>
              <Button variant="danger" onClick={() => { const d = lostFor; setLostFor(null); move(d, "lost", reason); }}>失注にする</Button>
            </div>
          </Card>
        </div>
      )}
    </>
  );
}
