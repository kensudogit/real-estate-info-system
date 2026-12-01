"use client";

import { BadgeCheck, CalendarRange, Landmark, ReceiptText, RotateCcw, Sparkles, Wallet, Wand2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Fragment, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useMe } from "@/components/AppShell";
import { DropZone } from "@/components/DropZone";
import { useToast } from "@/components/Toast";
import { Button, Card, CardHeader, Empty, PageHeader, Skeleton, StatusChip, cx } from "@/components/ui";
import { ApiError, api, yen } from "@/lib/api";

type Inv = { id: string; invoice_no: string; lease_no: string; tenant: string; property: string; billing_month: string; due_on: string;
  total_yen: number; paid_yen: number; status: string; overdue: boolean; lines: { item: string; amount_yen: number; tax_category: string; tax_yen: number }[] };
type Txn = { id: string; txn_date: string; amount_yen: number; payer_name: string; status: string; review_reason: string | null;
  allocations: { id: number; invoice_no: string; amount_yen: number; method: string; voided: boolean }[] };
type Rem = { id: string; owner: string; month: string; income_yen: number; fee_yen: number; remit_yen: number; status: string; approved_by: string | null;
  fee_rate: number; detail: { invoice_no: string; building: string; unit: string; amount_yen: number }[] };

const TABS = [
  { key: "invoices", label: "請求", icon: ReceiptText },
  { key: "bank", label: "入金消込", icon: Landmark },
  { key: "remit", label: "オーナー送金", icon: Wallet },
];
const thisMonth = () => new Date().toISOString().slice(0, 7);

function Invoices() {
  const toast = useToast();
  const [month, setMonth] = useState(thisMonth());
  const [items, setItems] = useState<Inv[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const load = useCallback(() => api<{ items: Inv[] }>(`/invoices?month=${month}`).then((r) => setItems(r.items)), [month]);
  useEffect(() => { setItems(null); load(); }, [load]);
  const total = items?.reduce((s, i) => s + i.total_yen, 0) ?? 0;
  const paid = items?.reduce((s, i) => s + i.paid_yen, 0) ?? 0;
  return (
    <Card>
      <CardHeader icon={<ReceiptText className="size-4" />} title="請求" sub={`請求 ${yen(total)} ／ 入金 ${yen(paid)}`}
        actions={<>
          <input type="month" aria-label="対象月" value={month} onChange={(e) => setMonth(e.target.value)} />
          <Button variant="secondary" icon={<CalendarRange className="size-4" />} onClick={async () => {
            const r = await api<{ created: number }>(`/billing/run?month=${month}`, { method: "POST" });
            toast("success", r.created ? `${r.created} 件の請求を作成しました` : "この月の請求は作成済みです（二重に作りません）");
            load();
          }}>月次請求を作成</Button>
        </>} />
      <div className="overflow-x-auto px-3 pb-4">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-slate-500"><tr>{["請求番号", "物件", "契約者", "支払期日", "請求額", "入金", "状態"].map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr></thead>
          <tbody>
            {items === null && <tr><td colSpan={7}><Skeleton className="m-3 h-24" /></td></tr>}
            {items?.length === 0 && <tr><td colSpan={7} className="px-3 py-8 text-center text-slate-500">この月の請求はありません</td></tr>}
            {items?.map((i) => (
              <Fragment key={i.id}>
                <tr onClick={() => setOpen(open === i.id ? null : i.id)} className="cursor-pointer border-t border-slate-200/60 transition hover:bg-slate-900/[0.02] dark:border-white/[0.05] dark:hover:bg-white/[0.03]">
                  <td className="px-3 py-2.5 font-mono text-xs">{i.invoice_no}</td>
                  <td className="px-3 py-2.5">{i.property}</td>
                  <td className="px-3 py-2.5 text-slate-500">{i.tenant}</td>
                  <td className={cx("px-3 py-2.5 tabular-nums", i.overdue && "font-semibold text-rose-600 dark:text-rose-300")}>{i.due_on}{i.overdue && " 超過"}</td>
                  <td className="px-3 py-2.5 text-right font-semibold tabular-nums">{yen(i.total_yen)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{yen(i.paid_yen)}</td>
                  <td className="px-3 py-2.5"><StatusChip status={i.status} /></td>
                </tr>
                {open === i.id && (
                  <tr><td colSpan={7} className="px-6 pb-3">
                    <div className="flex flex-wrap gap-2">{i.lines.map((l) => (
                      <span key={l.item} className="rounded-xl bg-slate-900/[0.04] px-3 py-1.5 text-xs dark:bg-white/[0.05]">
                        {l.item} <b className="tabular-nums">{yen(l.amount_yen)}</b> <span className="text-slate-500">{l.tax_category === "non_taxable" ? "非課税" : `10%（内税 ${yen(l.tax_yen)}）`}</span>
                      </span>))}</div>
                  </td></tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

type Suggestion = { invoice_id: string; invoice_no: string; lease_no: string; tenant: string; property: string; billing_month: string;
  remaining_yen: number; suggest_amount_yen: number; score: number; reasons: string[] };

/** 要確認の入金に、当てはまりそうな請求を点数と理由つきで出す。消し込むかは担当者が決める。 */
function AiSuggest({ txn, busy, onAllocate }: { txn: Txn; busy: boolean; onAllocate: (invoiceId: string, amount: number, label: string) => void }) {
  const [items, setItems] = useState<Suggestion[] | null>(null);
  const [learned, setLearned] = useState(false);
  const [loading, setLoading] = useState(false);
  async function load() {
    setLoading(true);
    try {
      const r = await api<{ items: Suggestion[]; learned: boolean }>(`/bank/transactions/${txn.id}/suggestions`);
      setItems(r.items);
      setLearned(r.learned);
    } finally { setLoading(false); }
  }
  if (items === null) {
    return (
      <button onClick={load} disabled={loading}
        className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-brand-500/15 to-violet-500/15 px-2.5 py-1 text-xs font-medium text-brand-700 transition hover:from-brand-500/25 hover:to-violet-500/25 dark:text-brand-200">
        <Sparkles className={cx("size-3.5", loading && "animate-spin")} />{loading ? "候補を探しています…" : "AI 候補を表示"}
      </button>
    );
  }
  if (items.length === 0) return <p className="mt-2 text-xs text-slate-500">当てはまりそうな請求は見つかりませんでした。名義・金額を確認して手動で消し込んでください。</p>;
  return (
    <div className="mt-2 space-y-1.5" aria-label="AI 消込候補">
      {items.map((s, i) => (
        <div key={s.invoice_id} className={cx("flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border px-3 py-2 text-xs",
          i === 0 ? "border-brand-400/50 bg-brand-500/[0.06]" : "border-slate-200/70 dark:border-white/[0.08]")}>
          <span className="inline-flex items-center gap-1.5 font-semibold tabular-nums" title="名義・金額・期日の近さから計算した点数">
            <span className="relative h-1.5 w-12 overflow-hidden rounded-full bg-slate-900/10 dark:bg-white/10">
              <span className="absolute inset-y-0 left-0 rounded-full bg-brand-500" style={{ width: `${s.score}%` }} />
            </span>{s.score}
          </span>
          <span className="font-mono">{s.invoice_no}</span>
          <span>{s.tenant}</span>
          <span className="text-slate-500">{s.property}・{s.billing_month}</span>
          <span className="tabular-nums">残 {yen(s.remaining_yen)}</span>
          <span className="flex flex-wrap gap-1">{s.reasons.map((r) => <span key={r} className="rounded-md bg-slate-900/[0.05] px-1.5 py-0.5 text-[11px] text-slate-600 dark:bg-white/[0.06] dark:text-slate-300">{r}</span>)}</span>
          <Button className="ml-auto !py-1 text-xs" variant={i === 0 ? "primary" : "secondary"} disabled={busy}
            onClick={() => onAllocate(s.invoice_id, s.suggest_amount_yen, s.invoice_no)}>{yen(s.suggest_amount_yen)} を消し込む</Button>
        </div>
      ))}
      <p className="text-[11px] text-slate-500">{learned ? "担当者の過去の判断から学んだ重みで採点" : "名義・金額・期日の近さで採点"}した候補です。自動では消し込みません。選んだ結果は次の学習に使われます。</p>
    </div>
  );
}

function Bank() {
  const toast = useToast();
  const [txns, setTxns] = useState<Txn[] | null>(null);
  const [invoices, setInvoices] = useState<Inv[]>([]);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState("all");
  const [pick, setPick] = useState<Record<string, { invoice: string; amount: string }>>({});
  const load = useCallback(async () => {
    const [t, i] = await Promise.all([api<{ items: Txn[] }>("/bank/transactions"), api<{ items: Inv[] }>("/invoices")]);
    setTxns(t.items);
    setInvoices(i.items.filter((x) => x.status === "open" || x.status === "partially_paid"));
  }, []);
  useEffect(() => { load(); }, [load]);

  async function run(fn: () => Promise<string>) {
    setBusy(true);
    try { toast("success", await fn()); await load(); } catch (e) { toast("error", e instanceof ApiError ? e.message : String(e)); } finally { setBusy(false); }
  }
  const importFiles = (files: File[]) => run(async () => {
    const fd = new FormData(); fd.append("file", files[0]);
    const r = await api<{ imported: number; duplicates: number }>("/bank/import", { method: "POST", body: fd });
    return `明細 ${r.imported} 件を取り込みました（重複 ${r.duplicates} 件は除外）`;
  });
  const counts = useMemo(() => ({
    all: txns?.length ?? 0, review: txns?.filter((t) => t.status === "review").length ?? 0,
    matched: txns?.filter((t) => t.status === "matched").length ?? 0, unmatched: txns?.filter((t) => t.status === "unmatched").length ?? 0,
  }), [txns]);
  const shown = (txns ?? []).filter((t) => tab === "all" || t.status === tab);

  return (
    <div className="grid gap-4 xl:grid-cols-3">
      <div className="space-y-4">
        <Card>
          <DropZone onFiles={importFiles} busy={busy} multiple={false} title="銀行の入金明細 CSV をドロップ"
            sub="列: txn_date, amount_yen, payer_name, ref（UTF-8 / Shift_JIS）。同じ明細は二重に取り込みません" />
        </Card>
        <Card className="space-y-3 p-5">
          <Button className="w-full" variant="secondary" loading={busy} icon={<Sparkles className="size-4" />}
            onClick={() => run(async () => { const r = await api<{ imported: number; duplicates: number }>("/bank/import-demo", { method: "POST" }); return `デモ明細 ${r.imported} 件（重複 ${r.duplicates} 件は除外）`; })}>
            デモ明細を取り込む</Button>
          <Button className="w-full" loading={busy} icon={<Wand2 className="size-4" />}
            onClick={() => run(async () => { const r = await api<{ matched: number; review: number }>("/reconcile/run", { method: "POST" }); return `自動消込 ${r.matched} 件 ／ 要確認 ${r.review} 件`; })}>
            自動消込を実行</Button>
          <ul className="space-y-1.5 text-xs text-slate-500 dark:text-slate-400">
            <li>・振込名義（半角カナ・法人略記を正規化）と金額が一致 → 自動消込</li>
            <li>・同じ契約の複数月分のまとめ払いにも対応</li>
            <li>・金額の過不足・名義不明は推測せず「要確認」へ</li>
          </ul>
        </Card>
      </div>
      <Card className="xl:col-span-2">
        <CardHeader icon={<Landmark className="size-4" />} title="入金明細"
          actions={<div role="tablist" className="flex rounded-xl bg-slate-900/[0.04] p-1 dark:bg-white/[0.05]">
            {[["all", "すべて"], ["review", "要確認"], ["matched", "消込済"], ["unmatched", "未処理"]].map(([k, l]) => (
              <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                className={cx("rounded-lg px-3 py-1.5 text-xs font-medium transition", tab === k ? "bg-white shadow-sm dark:bg-white/15" : "text-slate-500")}>
                {l}<span className="ml-1 opacity-60">{counts[k as keyof typeof counts]}</span></button>))}
          </div>} />
        <ul className="space-y-2 px-4 pb-4">
          {txns === null && <Skeleton className="h-32" />}
          {txns && shown.length === 0 && <Empty icon={<Landmark className="size-6" />} title="明細はありません" sub="CSV をドロップするか、デモ明細を取り込んでください" />}
          {shown.map((t) => (
            <li key={t.id} className={cx("rounded-2xl border px-4 py-3", t.status === "review" ? "border-rose-300/60 bg-rose-50/50 dark:border-rose-500/25 dark:bg-rose-500/[0.05]" : "border-slate-200/70 dark:border-white/[0.06]")}>
              <div className="flex flex-wrap items-center gap-3">
                <span className="text-xs text-slate-500 tabular-nums">{t.txn_date}</span>
                <span className="font-medium">{t.payer_name}</span>
                <span className="ml-auto text-base font-semibold tabular-nums">{yen(t.amount_yen)}</span>
                <StatusChip status={t.status} />
              </div>
              {t.review_reason && <p className="mt-1 text-xs text-rose-600 dark:text-rose-300">{t.review_reason}</p>}
              {t.allocations.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {t.allocations.map((a) => (
                    <span key={a.id} className={cx("inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-xs", a.voided ? "bg-slate-500/10 text-slate-400 line-through" : "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300")}>
                      {a.invoice_no} {yen(a.amount_yen)} {a.method === "manual" && "（手動）"}
                      {!a.voided && <button aria-label="消込を取り消す" title="取り消す" onClick={() => run(async () => { await api(`/allocations/${a.id}/void`, { method: "POST" }); return "消込を取り消しました"; })}
                        className="rounded p-0.5 hover:bg-rose-500/15 hover:text-rose-600"><RotateCcw className="size-3" /></button>}
                    </span>))}
                </div>
              )}
              {t.status === "review" && <AiSuggest txn={t} busy={busy} onAllocate={(invoiceId, amount, label) => run(async () => {
                await api(`/bank/transactions/${t.id}/allocate`, { method: "POST", body: JSON.stringify({ invoice_id: invoiceId, amount_yen: amount }) });
                return `AI 候補（${label}）で消し込みました`;
              })} />}
              {t.status === "review" && (
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <select aria-label="消し込む請求" className="!py-1 text-xs" value={pick[t.id]?.invoice ?? ""}
                    onChange={(e) => { const inv = invoices.find((x) => x.id === e.target.value); setPick((p) => ({ ...p, [t.id]: { invoice: e.target.value, amount: String(inv ? Math.min(inv.total_yen - inv.paid_yen, t.amount_yen) : "") } })); }}>
                    <option value="">請求を選ぶ…</option>
                    {invoices.map((i) => <option key={i.id} value={i.id}>{i.invoice_no} {i.tenant} 残 {yen(i.total_yen - i.paid_yen)}</option>)}
                  </select>
                  <input type="number" aria-label="消込金額" className="w-28 !py-1 text-xs" value={pick[t.id]?.amount ?? ""}
                    onChange={(e) => setPick((p) => ({ ...p, [t.id]: { ...p[t.id], amount: e.target.value } }))} />
                  <Button className="!py-1 text-xs" disabled={!pick[t.id]?.invoice} onClick={() => run(async () => {
                    await api(`/bank/transactions/${t.id}/allocate`, { method: "POST", body: JSON.stringify({ invoice_id: pick[t.id].invoice, amount_yen: Number(pick[t.id].amount) }) });
                    return "手動で消し込みました";
                  })}>消し込む</Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

function Remittances() {
  const toast = useToast();
  const me = useMe();
  const [month, setMonth] = useState(thisMonth());
  const [items, setItems] = useState<Rem[] | null>(null);
  const load = useCallback(() => api<{ items: Rem[] }>(`/remittances?month=${month}`).then((r) => setItems(r.items)), [month]);
  useEffect(() => { setItems(null); load(); }, [load]);
  async function approve(r: Rem) {
    try { await api(`/remittances/${r.id}/approve`, { method: "POST" }); toast("success", `${r.owner} の送金を承認しました`); load(); }
    catch (e) { toast("error", e instanceof ApiError ? e.message : String(e)); }
  }
  return (
    <Card>
      <CardHeader icon={<Wallet className="size-4" />} title="オーナー送金" sub="入金済みの賃料から管理手数料を差し引いて計算。承認後は変更できません（訂正は翌月の調整）"
        actions={<>
          <input type="month" aria-label="対象月" value={month} onChange={(e) => setMonth(e.target.value)} />
          <Button variant="secondary" onClick={async () => { await api(`/remittances/run?month=${month}`, { method: "POST" }); toast("success", "送金額を計算しました"); load(); }}>送金額を計算</Button>
        </>} />
      <div className="grid gap-3 px-4 pb-4 md:grid-cols-2 xl:grid-cols-3">
        {items === null && <Skeleton className="h-40" />}
        {items?.length === 0 && <p className="px-3 py-8 text-sm text-slate-500">まだ計算していません。「送金額を計算」を押してください。</p>}
        {items?.map((r) => (
          <div key={r.id} className="popover rounded-2xl p-5">
            <div className="flex items-start justify-between gap-2">
              <p className="font-semibold">{r.owner}</p>
              <StatusChip status={r.status === "approved" ? "approved" : "draft"} />
            </div>
            <p className="mt-3 text-3xl font-semibold tracking-tight tabular-nums">{yen(r.remit_yen)}</p>
            <p className="text-xs text-slate-500">入金 {yen(r.income_yen)} − 管理手数料 {r.fee_rate}%（{yen(r.fee_yen)}）</p>
            <ul className="mt-3 space-y-1 text-xs">
              {r.detail.map((d) => <li key={d.invoice_no} className="flex justify-between"><span className="text-slate-500">{d.building} {d.unit}</span><span className="tabular-nums">{yen(d.amount_yen)}</span></li>)}
            </ul>
            {r.status === "approved" ? <p className="mt-4 inline-flex items-center gap-1 text-xs text-emerald-600 dark:text-emerald-300"><BadgeCheck className="size-4" />承認：{r.approved_by}</p>
              : me?.role === "admin" ? <Button className="mt-4 w-full" onClick={() => approve(r)}>承認する</Button>
                : <p className="mt-4 text-xs text-slate-500">承認は管理者が行います</p>}
          </div>
        ))}
      </div>
    </Card>
  );
}

function MoneyInner() {
  const params = useSearchParams();
  const [tab, setTab] = useState(params.get("tab") ?? "invoices");
  return (
    <>
      <PageHeader eyebrow="Accounting" title="請求・入金・送金" sub="金額は円単位の整数で扱い、確定した消込・送金は書き換えずに取消として記録します。" />
      <div role="tablist" className="glass mb-5 inline-flex rounded-2xl p-1">
        {TABS.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => setTab(t.key)}
            className={cx("inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-medium transition", tab === t.key ? "bg-white text-slate-900 shadow dark:bg-white/15 dark:text-white" : "text-slate-500 hover:text-slate-800 dark:text-slate-400")}>
            <t.icon className="size-4" />{t.label}
          </button>
        ))}
      </div>
      {tab === "invoices" && <Invoices />}
      {tab === "bank" && <Bank />}
      {tab === "remit" && <Remittances />}
    </>
  );
}

export default function MoneyPage() {
  return <Suspense><MoneyInner /></Suspense>;
}
