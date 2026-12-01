"use client";

import { ScrollText, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Card, CardHeader, PageHeader, Skeleton, cx } from "@/components/ui";
import { ApiError, api, fmtDate } from "@/lib/api";

type Log = { id: number; at: string; actor: string; action: string; target: string | null; detail: unknown };
const SENSITIVE = ["allocation.voided", "remittance.approved", "portal.sync_failed", "customer.merged", "owner.viewed_summary"];

export default function AuditPage() {
  const [logs, setLogs] = useState<Log[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  useEffect(() => { api<{ items: Log[] }>("/audit").then((r) => setLogs(r.items)).catch((e) => { setError(e instanceof ApiError ? e.message : String(e)); setLogs([]); }); }, []);
  const shown = useMemo(() => (logs ?? []).filter((l) => !q || [l.action, l.actor, l.target].some((x) => x?.includes(q))), [logs, q]);
  return (
    <>
      <PageHeader eyebrow="Audit" title="監査ログ" sub="追記専用（DB のトリガーで更新・削除を禁止）。氏名・口座番号は記録しません。" />
      {error && <p className="mb-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">{error}（管理者 admin1 に切り替えてください）</p>}
      <Card>
        <CardHeader icon={<ScrollText className="size-4" />} title="操作の記録" sub={`最新 ${logs?.length ?? 0} 件`}
          actions={<label className="relative"><Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-400" />
            <input type="search" aria-label="絞り込み" placeholder="操作・操作者で絞り込み" value={q} onChange={(e) => setQ(e.target.value)} className="pl-9" /></label>} />
        <div className="overflow-x-auto px-3 pb-4">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-slate-500"><tr>{["ID", "日時", "操作者", "操作", "対象", "詳細"].map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr></thead>
            <tbody>
              {logs === null && <tr><td colSpan={6}><Skeleton className="m-3 h-24" /></td></tr>}
              {shown.map((l) => (
                <tr key={l.id} className={cx("border-t border-slate-200/60 dark:border-white/[0.05]", SENSITIVE.includes(l.action) && "bg-rose-50/40 dark:bg-rose-500/[0.04]")}>
                  <td className="px-3 py-2 text-slate-500 tabular-nums">{l.id}</td>
                  <td className="px-3 py-2 text-xs whitespace-nowrap tabular-nums">{fmtDate(l.at, true)}</td>
                  <td className="px-3 py-2">{l.actor}</td>
                  <td className="px-3 py-2"><span className="rounded-md bg-slate-900/[0.05] px-2 py-0.5 font-mono text-xs dark:bg-white/[0.06]">{l.action}</span></td>
                  <td className="px-3 py-2 font-mono text-xs text-slate-500">{l.target?.slice(0, 20)}</td>
                  <td className="max-w-[340px] truncate px-3 py-2 font-mono text-xs text-slate-500" title={l.detail ? JSON.stringify(l.detail) : ""}>{l.detail ? JSON.stringify(l.detail) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}
