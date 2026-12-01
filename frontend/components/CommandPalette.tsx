"use client";

import { Building2, CornerDownLeft, Home, Search, UserRound } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { cx, Kbd } from "@/components/ui";
import { api } from "@/lib/api";

export type Command = { id: string; label: string; hint?: string; icon: React.ReactNode; run: () => void; group: string };

type SearchResult = { buildings: { id: string; name: string; no: string }[]; listings: { id: string; listing_no: string; status: string }[]; customers: { id: string; name: string }[] };

/** Ctrl/⌘+K で開く。画面移動・操作・建物/募集/顧客の横断検索。 */
export function CommandPalette({ open, onClose, commands, searchable }: {
  open: boolean; onClose: () => void; commands: Command[]; searchable: boolean;
}) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [idx, setIdx] = useState(0);
  const [remote, setRemote] = useState<SearchResult>({ buildings: [], listings: [], customers: [] });
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) { setQ(""); setIdx(0); setTimeout(() => input.current?.focus(), 10); }
  }, [open]);

  useEffect(() => {
    if (!searchable || q.trim().length < 1) { setRemote({ buildings: [], listings: [], customers: [] }); return; }
    const t = setTimeout(() => {
      api<SearchResult>(`/search?q=${encodeURIComponent(q.trim())}`).then(setRemote).catch(() => {});
    }, 150);
    return () => clearTimeout(t);
  }, [q, searchable]);

  const items = useMemo<Command[]>(() => {
    const ql = q.trim().toLowerCase();
    const local = commands.filter((c) => !ql || c.label.toLowerCase().includes(ql) || c.hint?.toLowerCase().includes(ql));
    const bs = remote.buildings.map<Command>((b) => ({
      id: `b-${b.id}`, group: "建物", label: b.name, hint: b.no, icon: <Building2 className="size-4" />,
      run: () => router.push(`/properties?q=${encodeURIComponent(b.name)}`),
    }));
    const ls = remote.listings.map<Command>((l) => ({
      id: `l-${l.id}`, group: "募集", label: l.listing_no, hint: l.status, icon: <Home className="size-4" />,
      run: () => router.push(`/properties?focus=${encodeURIComponent(l.listing_no)}`),
    }));
    const cs = remote.customers.map<Command>((c) => ({
      id: `c-${c.id}`, group: "顧客", label: c.name, icon: <UserRound className="size-4" />, run: () => router.push("/deals"),
    }));
    return [...local, ...bs, ...ls, ...cs];
  }, [q, commands, remote, router]);

  useEffect(() => { setIdx(0); }, [q]);

  if (!open) return null;
  const run = (c: Command) => { onClose(); c.run(); };
  let lastGroup = "";

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-slate-950/40 px-4 pt-[12vh] backdrop-blur-sm animate-toast-in"
      onMouseDown={onClose} role="dialog" aria-modal="true" aria-label="コマンドパレット">
      <div className="popover w-full max-w-xl overflow-hidden rounded-2xl" onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-3 border-b border-slate-200/70 px-4 dark:border-white/10">
          <Search className="size-4 text-slate-400" />
          <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} aria-label="検索"
            placeholder="画面・操作・顧問先・書類を検索…"
            className="h-14 flex-1 !border-0 !bg-transparent !px-0 text-[15px] !shadow-none !ring-0 !outline-none"
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(items.length - 1, i + 1)); }
              if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(0, i - 1)); }
              if (e.key === "Enter" && items[idx]) { e.preventDefault(); run(items[idx]); }
              if (e.key === "Escape") onClose();
            }} />
          <Kbd>Esc</Kbd>
        </div>
        <ul className="max-h-[52vh] overflow-y-auto p-2" role="listbox">
          {items.length === 0 && <li className="px-3 py-8 text-center text-sm text-slate-500">見つかりませんでした</li>}
          {items.map((c, i) => {
            const header = c.group !== lastGroup ? c.group : null;
            lastGroup = c.group;
            return (
              <li key={c.id}>
                {header && <p className="px-3 pt-2 pb-1 text-[11px] font-semibold tracking-wider text-slate-400 uppercase">{header}</p>}
                <button role="option" aria-selected={i === idx} onMouseEnter={() => setIdx(i)} onClick={() => run(c)}
                  className={cx("flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm transition",
                    i === idx ? "bg-brand-500/12 text-brand-700 dark:bg-brand-400/15 dark:text-brand-100" : "text-slate-700 dark:text-slate-200")}>
                  <span className="text-slate-400">{c.icon}</span>
                  <span className="flex-1 truncate">{c.label}</span>
                  {c.hint && <span className="font-mono text-[11px] text-slate-400">{c.hint}</span>}
                  {i === idx && <CornerDownLeft className="size-3.5 text-slate-400" />}
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
