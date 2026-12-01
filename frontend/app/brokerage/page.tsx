"use client";

import { CalendarCheck2, FileSignature, Send } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useToast } from "@/components/Toast";
import { Button, Card, CardHeader, Chip, Empty, PageHeader, Skeleton, cx } from "@/components/ui";
import { ApiError, api } from "@/lib/api";

type Ag = { id: string; listing_no: string; client_name: string; kind: string; signed_on: string; expires_on: string; reins_due_on: string | null;
  reins_registered_on: string | null; last_reported_on: string | null; next_report_due_on: string | null; alerts: string[] };
const KIND: Record<string, string> = { general: "一般", exclusive: "専任", exclusive_dedicated: "専属専任" };

function Timeline({ a, today }: { a: Ag; today: string }) {
  const s = Date.parse(a.signed_on), e = Date.parse(a.expires_on), t = Date.parse(today);
  const pos = (d: string) => `${Math.min(100, Math.max(0, ((Date.parse(d) - s) / (e - s)) * 100))}%`;
  return (
    <div className="relative mt-3 h-8">
      <div className="absolute top-3.5 right-0 left-0 h-1 rounded-full bg-slate-200 dark:bg-white/10" />
      <div className="absolute top-3.5 left-0 h-1 rounded-full bg-gradient-to-r from-brand-500 to-emerald-500" style={{ width: pos(today) }} />
      {a.reins_due_on && (
        <span className={cx("absolute top-1.5 size-4 -translate-x-1/2 rotate-45 rounded-[3px] border-2", a.reins_registered_on ? "border-emerald-500 bg-emerald-500" : t > Date.parse(a.reins_due_on) ? "border-rose-500 bg-rose-500" : "border-amber-500 bg-white dark:bg-ink-950")}
          style={{ left: pos(a.reins_due_on) }} title={`レインズ登録期限 ${a.reins_due_on}`} />
      )}
      {a.next_report_due_on && <span className="absolute top-1.5 size-4 -translate-x-1/2 rounded-full border-2 border-sky-500 bg-white dark:bg-ink-950" style={{ left: pos(a.next_report_due_on) }} title={`次回業務報告 ${a.next_report_due_on}`} />}
      <span className="absolute top-0 h-8 w-0.5 -translate-x-1/2 bg-brand-500" style={{ left: pos(today) }} title="今日" />
    </div>
  );
}

export default function BrokeragePage() {
  const toast = useToast();
  const [data, setData] = useState<{ today: string; items: Ag[] } | null>(null);
  const load = useCallback(() => api<{ today: string; items: Ag[] }>("/brokerage").then(setData).catch(() => setData({ today: "", items: [] })), []);
  useEffect(() => { load(); }, [load]);

  async function act(path: string, ok: string) {
    try {
      await api(path, { method: "POST", body: JSON.stringify({ on: data!.today, method: "email" }) });
      toast("success", ok);
      await load();
    } catch (e) { toast("error", e instanceof ApiError ? e.message : String(e)); }
  }

  return (
    <>
      <PageHeader eyebrow="Compliance" title="媒介契約" sub="レインズ登録期限（専任 7 日・専属専任 5 日、休業日を除く）と業務報告（2 週間・1 週間ごと）を自動で計算します。数値は目安のため、最新の法令と宅建士に確認してください。" />
      <div className="mb-4 flex flex-wrap gap-4 text-xs text-slate-500 dark:text-slate-400">
        <span className="inline-flex items-center gap-1.5"><span className="size-3 rotate-45 rounded-[2px] border-2 border-amber-500" />レインズ登録期限</span>
        <span className="inline-flex items-center gap-1.5"><span className="size-3 rounded-full border-2 border-sky-500" />次回の業務報告</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-3 w-0.5 bg-brand-500" />今日</span>
      </div>
      {data === null && <Skeleton className="h-48 rounded-3xl" />}
      {data && data.items.length === 0 && <Card><Empty icon={<FileSignature className="size-6" />} title="媒介契約はまだありません" /></Card>}
      <div className="grid gap-4 xl:grid-cols-2">
        {data?.items.map((a, i) => (
          <Card key={a.id} className={cx("p-6", a.alerts.some((x) => x.includes("過ぎ")) && "ring-2 ring-status-critical/50")} style={{ animationDelay: `${i * 60}ms` }}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="font-mono text-[11px] text-slate-500">{a.listing_no}</p>
                <p className="text-lg font-semibold">{a.client_name}</p>
                <p className="text-xs text-slate-500 dark:text-slate-400">{a.signed_on} 〜 {a.expires_on}</p>
              </div>
              <Chip tone={a.kind === "general" ? "neutral" : "violet"}>{KIND[a.kind]}媒介</Chip>
            </div>
            <Timeline a={a} today={data.today} />
            <dl className="mt-3 grid grid-cols-2 gap-3 text-sm">
              <div className="rounded-2xl bg-slate-900/[0.03] p-3 dark:bg-white/[0.04]">
                <dt className="text-xs text-slate-500">レインズ登録</dt>
                <dd className="mt-1 font-semibold">{a.reins_registered_on ? `登録済 ${a.reins_registered_on}` : a.reins_due_on ? `期限 ${a.reins_due_on}` : "義務なし"}</dd>
              </div>
              <div className="rounded-2xl bg-slate-900/[0.03] p-3 dark:bg-white/[0.04]">
                <dt className="text-xs text-slate-500">次回の業務報告</dt>
                <dd className="mt-1 font-semibold">{a.next_report_due_on ?? "定めなし"}</dd>
              </div>
            </dl>
            {a.alerts.length > 0 && <div className="mt-3 flex flex-wrap gap-1.5">{a.alerts.map((x) => <Chip key={x} tone={x.includes("過ぎ") ? "critical" : "warning"}>{x}</Chip>)}</div>}
            {a.kind !== "general" && (
              <div className="mt-4 flex flex-wrap gap-2">
                {!a.reins_registered_on && <Button className="!py-1.5 text-xs" icon={<CalendarCheck2 className="size-3.5" />} onClick={() => act(`/brokerage/${a.id}/reins`, "レインズ登録を記録しました")}>今日レインズに登録した</Button>}
                <Button variant="secondary" className="!py-1.5 text-xs" icon={<Send className="size-3.5" />} onClick={() => act(`/brokerage/${a.id}/reports`, "業務報告を記録しました")}>今日業務報告をした</Button>
              </div>
            )}
          </Card>
        ))}
      </div>
    </>
  );
}
