"use client";

import { Building2, Check, ChevronDown, Footprints, Layers, Pencil, Search, Train, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useToast } from "@/components/Toast";
import { Button, Card, Chip, Empty, PageHeader, Skeleton, StatusChip, cx } from "@/components/ui";
import { ApiError, LISTING_NEXT, PORTAL_LABEL, STATUS, api, yen } from "@/lib/api";

type Posting = { portal: string; desired: string; actual: string; error: string | null };
type ListingT = { id: string; listing_no: string; kind: string; status: string; rent_yen: number | null; price_yen: number | null;
  common_fee_yen: number; deposit_yen: number; key_money_yen: number; version: number; postings: Posting[] };
type UnitT = { id: string; unit_no: string; floor: number | null; area_sqm: number; layout: string | null; listings: ListingT[] };
type BuildingT = { id: string; building_no: string; name: string; address: string; structure: string | null; built_ym: string | null;
  station: string | null; station_road_m: number | null; walk_minutes: number | null; units: UnitT[] };

const FILTERS = [{ key: "", label: "すべて" }, { key: "open", label: "募集中" }, { key: "applied", label: "申込あり" }, { key: "paused", label: "停止中" }, { key: "contracted", label: "成約" }];

function PortalBadge({ p }: { p: Posting }) {
  const ok = p.desired === p.actual;
  const tone = p.actual === "error" ? "bg-status-critical text-white" : !ok ? "bg-amber-400/90 text-amber-950 animate-pulse"
    : p.actual === "published" ? "bg-emerald-500/15 text-emerald-700 ring-1 ring-emerald-500/30 dark:text-emerald-300" : "bg-slate-500/10 text-slate-500 line-through";
  const state = p.actual === "error" ? "失敗" : !ok ? (p.desired === "withdrawn" ? "取り下げ中" : "掲載中") : p.actual === "published" ? "掲載" : "取り下げ済";
  return <span title={`${PORTAL_LABEL[p.portal]}: ${state}${p.error ? `（${p.error}）` : ""}`} className={cx("rounded-md px-1.5 py-0.5 text-[10px] font-semibold whitespace-nowrap", tone)}>{PORTAL_LABEL[p.portal]}</span>;
}

function ListingRow({ l, onChanged, focus }: { l: ListingT; onChanged: () => void; focus: boolean }) {
  const toast = useToast();
  const [menu, setMenu] = useState(false);
  const [edit, setEdit] = useState(false);
  const [price, setPrice] = useState(String(l.rent_yen ?? l.price_yen ?? ""));
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setMenu(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  useEffect(() => { if (focus) ref.current?.scrollIntoView({ behavior: "smooth", block: "center" }); }, [focus]);

  async function move(to: string) {
    setMenu(false);
    try {
      await api(`/listings/${l.id}/transition`, { method: "POST", body: JSON.stringify({ status: to, version: l.version }) });
      toast("success", to === "open" ? "募集を開始しました。ポータルへ掲載します" : `${STATUS[to].label}にしました。${["applied", "contracted", "paused", "withdrawn"].includes(to) ? "全ポータルから自動で取り下げます" : ""}`);
      onChanged();
    } catch (e) { toast("error", e instanceof ApiError ? e.message : String(e)); }
  }
  async function save() {
    const v = Number(price.replace(/[,，]/g, ""));
    if (!Number.isInteger(v) || v < 0) { toast("error", "金額は 0 以上の整数で入力してください"); return; }
    try {
      await api(`/listings/${l.id}`, { method: "PATCH", body: JSON.stringify({ version: l.version, [l.kind === "rent" ? "rent_yen" : "price_yen"]: v }) });
      toast("success", "条件を更新しました。掲載中のポータルへ再送します");
      setEdit(false);
      onChanged();
    } catch (e) { toast("error", e instanceof ApiError ? e.message : String(e)); }
  }

  return (
    <div ref={ref} className={cx("relative flex flex-wrap items-center gap-3 rounded-xl px-3 py-2 transition", focus && "ring-2 ring-brand-400")}>
      <StatusChip status={l.status} />
      <span className="font-mono text-[11px] text-slate-500">{l.listing_no}</span>
      {edit ? (
        <span className="flex items-center gap-1">
          <input type="text" aria-label="金額" value={price} onChange={(e) => setPrice(e.target.value)} className="w-28 !py-1 text-sm" autoFocus
            onKeyDown={(e) => { if (e.key === "Enter") save(); if (e.key === "Escape") setEdit(false); }} />
          <button aria-label="保存" onClick={save} className="rounded-lg p-1 text-emerald-600 hover:bg-emerald-500/10"><Check className="size-4" /></button>
          <button aria-label="取消" onClick={() => setEdit(false)} className="rounded-lg p-1 text-slate-400 hover:bg-slate-500/10"><X className="size-4" /></button>
        </span>
      ) : (
        <button onClick={() => setEdit(true)} className="group inline-flex items-baseline gap-1 text-sm font-semibold tabular-nums" title="金額を変更">
          {l.kind === "rent" ? <>{yen(l.rent_yen)}<span className="text-[10px] font-normal text-slate-500">/月</span></> : yen(l.price_yen)}
          {l.kind === "rent" && l.common_fee_yen > 0 && <span className="text-[10px] font-normal text-slate-500">＋共益費 {yen(l.common_fee_yen)}</span>}
          <Pencil className="size-3 self-center text-slate-400 opacity-0 transition group-hover:opacity-100" />
        </button>
      )}
      <span className="flex gap-1">{l.postings.map((p) => <PortalBadge key={p.portal} p={p} />)}</span>
      <div className="relative ml-auto">
        <Button variant="secondary" className="!py-1 text-xs" disabled={!LISTING_NEXT[l.status].length} onClick={() => setMenu((v) => !v)}
          aria-haspopup="menu" aria-expanded={menu}>状態を変更<ChevronDown className="size-3" /></Button>
        {menu && (
          <div role="menu" className="popover absolute right-0 z-30 mt-1.5 w-48 rounded-2xl p-1.5 animate-toast-in">
            {LISTING_NEXT[l.status].map((to) => (
              <button key={to} role="menuitem" onClick={() => move(to)} className="flex w-full items-center justify-between rounded-xl px-3 py-2 text-left text-sm hover:bg-brand-500/10">
                {STATUS[to].label}
                {["applied", "contracted", "paused", "withdrawn"].includes(to) && <span className="text-[10px] text-rose-500">掲載停止</span>}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function PropertiesInner() {
  const params = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const [filter, setFilter] = useState("");
  const [items, setItems] = useState<BuildingT[] | null>(null);
  const focus = params.get("focus");
  const load = useCallback(() => api<{ items: BuildingT[] }>(`/properties${q ? `?q=${encodeURIComponent(q)}` : ""}`).then((r) => setItems(r.items)).catch(() => setItems([])), [q]);
  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [load]);

  const visible = (items ?? []).map((b) => ({ ...b, units: b.units.filter((u) => !filter || u.listings.some((l) => l.status === filter)) }))
    .filter((b) => b.units.length > 0);

  return (
    <>
      <PageHeader eyebrow="Inventory" title="物件・募集" sub="建物 → 部屋 → 募集の 3 層で管理します。募集中以外になった物件は、全ポータルから自動で取り下げます。"
        actions={<label className="relative"><Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-400" />
          <input type="search" aria-label="建物名・住所で検索" placeholder="建物名・住所で検索" value={q} onChange={(e) => setQ(e.target.value)} className="w-64 pl-9" /></label>} />
      <div role="tablist" className="glass mb-5 inline-flex rounded-2xl p-1">
        {FILTERS.map((f) => (
          <button key={f.key} role="tab" aria-selected={filter === f.key} onClick={() => setFilter(f.key)}
            className={cx("rounded-xl px-3.5 py-1.5 text-sm font-medium transition", filter === f.key ? "bg-white text-slate-900 shadow dark:bg-white/15 dark:text-white" : "text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200")}>
            {f.label}
          </button>
        ))}
      </div>
      {items === null && <div className="grid gap-4 xl:grid-cols-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-64 rounded-3xl" />)}</div>}
      {items && visible.length === 0 && <Card><Empty icon={<Building2 className="size-6" />} title="該当する物件がありません" /></Card>}
      <div className="grid gap-4 xl:grid-cols-2">
        {visible.map((b, i) => (
          <Card key={b.id} className="overflow-visible" style={{ animationDelay: `${i * 60}ms` }}>
            <div className="relative overflow-hidden rounded-t-3xl border-b border-slate-200/60 px-6 py-5 dark:border-white/[0.06]">
              <div className="absolute inset-0 bg-gradient-to-br from-brand-500/15 via-cyan-400/10 to-emerald-400/10" />
              <div className="absolute -right-6 -bottom-8 text-brand-500/10 dark:text-white/[0.04]"><Building2 className="size-40" /></div>
              <div className="relative">
                <p className="font-mono text-[11px] text-slate-500">{b.building_no}</p>
                <h2 className="text-lg font-semibold tracking-tight">{b.name}</h2>
                <p className="text-xs text-slate-500 dark:text-slate-400">{b.address}</p>
                <div className="mt-3 flex flex-wrap gap-2 text-xs">
                  {b.station && <Chip tone="info"><span className="inline-flex items-center gap-1"><Train className="size-3" />{b.station}</span></Chip>}
                  {b.walk_minutes !== null && <Chip tone="good"><span className="inline-flex items-center gap-1" title={`道路距離 ${b.station_road_m}m（80m=1分・切上げ）`}><Footprints className="size-3" />徒歩 {b.walk_minutes} 分</span></Chip>}
                  {b.structure && <Chip><span className="inline-flex items-center gap-1"><Layers className="size-3" />{b.structure}</span></Chip>}
                  {b.built_ym && <Chip>築 {b.built_ym.replace("-", "年")}月</Chip>}
                </div>
              </div>
            </div>
            <ul className="divide-y divide-slate-200/60 px-3 py-2 dark:divide-white/[0.05]">
              {b.units.map((u) => (
                <li key={u.id} className="py-2">
                  <div className="flex items-baseline gap-2 px-3">
                    <span className="font-semibold">{u.unit_no}</span>
                    <span className="text-xs text-slate-500 dark:text-slate-400">{u.layout}・{u.area_sqm.toFixed(2)}㎡{u.floor ? `・${u.floor}階` : ""}</span>
                  </div>
                  {u.listings.length === 0 ? <p className="px-3 pt-1 text-xs text-slate-400">募集なし</p>
                    : u.listings.slice(0, 1).map((l) => <ListingRow key={l.id} l={l} onChanged={load} focus={focus === l.listing_no} />)}
                </li>
              ))}
            </ul>
          </Card>
        ))}
      </div>
    </>
  );
}

export default function PropertiesPage() {
  return <Suspense><PropertiesInner /></Suspense>;
}
