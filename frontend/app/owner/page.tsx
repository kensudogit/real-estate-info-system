"use client";

import { Building2, Wallet } from "lucide-react";
import { useEffect, useState } from "react";
import { Card, CardHeader, CountUp, Empty, PageHeader, Skeleton, StatusChip } from "@/components/ui";
import { ApiError, api, yen } from "@/lib/api";

type Summary = { owner: string; fee_rate: number;
  remittances: { id: string; month: string; income_yen: number; fee_yen: number; remit_yen: number; detail: { invoice_no: string; building: string; unit: string; amount_yen: number }[] }[];
  units: { property: string; layout: string | null; status: string; rent_yen: number; ends_on: string }[] };

export default function OwnerPage() {
  const [s, setS] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<Summary>("/owner/summary").then(setS).catch((e) => setError(e instanceof ApiError ? e.message : String(e))); }, []);
  const latest = s?.remittances[0];
  return (
    <>
      <PageHeader eyebrow="Owner" title={s ? `${s.owner} 様` : "オーナー様向け"} sub="管理物件の状況と、承認済みの送金明細です（ご自身の物件だけが表示されます）。" />
      {error && <p className="mb-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">{error}（オーナーのユーザーに切り替えてください）</p>}
      {!s && !error && <Skeleton className="h-40 rounded-3xl" />}
      {s && (
        <div className="grid gap-4 xl:grid-cols-3">
          <Card className="relative overflow-hidden p-6">
            <div className="absolute -top-16 -right-16 size-48 rounded-full bg-emerald-400/30 blur-3xl" />
            <p className="relative text-xs text-slate-500">最新の送金額 {latest && `（${latest.month}）`}</p>
            <p className="relative mt-2 text-4xl font-semibold tracking-tight">{latest ? <>¥<CountUp value={latest.remit_yen} /></> : "-"}</p>
            {latest && <p className="relative mt-2 text-xs text-slate-500">入金 {yen(latest.income_yen)} − 管理手数料 {s.fee_rate}%（{yen(latest.fee_yen)}）</p>}
          </Card>
          <Card className="xl:col-span-2">
            <CardHeader icon={<Building2 className="size-4" />} title="管理物件" />
            <ul className="divide-y divide-slate-200/60 px-6 pb-4 dark:divide-white/[0.05]">
              {s.units.map((u) => (
                <li key={u.property} className="flex items-center gap-3 py-3 text-sm">
                  <span className="flex-1 font-medium">{u.property}<span className="ml-2 text-xs text-slate-500">{u.layout}</span></span>
                  <span className="tabular-nums">{yen(u.rent_yen)}/月</span>
                  <StatusChip status={u.status} />
                </li>
              ))}
            </ul>
          </Card>
          <Card className="xl:col-span-3">
            <CardHeader icon={<Wallet className="size-4" />} title="送金明細" />
            {s.remittances.length === 0 ? <Empty icon={<Wallet className="size-6" />} title="承認済みの送金はまだありません" /> : (
              <div className="grid gap-3 px-4 pb-4 md:grid-cols-2">
                {s.remittances.map((r) => (
                  <div key={r.id} className="popover rounded-2xl p-5">
                    <div className="flex justify-between"><p className="font-semibold">{r.month}</p><p className="text-xl font-semibold tabular-nums">{yen(r.remit_yen)}</p></div>
                    <ul className="mt-3 space-y-1 text-xs">{r.detail.map((d) => <li key={d.invoice_no} className="flex justify-between"><span className="text-slate-500">{d.building} {d.unit}</span><span className="tabular-nums">{yen(d.amount_yen)}</span></li>)}</ul>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}
    </>
  );
}
