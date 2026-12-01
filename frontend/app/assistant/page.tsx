"use client";

import { BadgeCheck, Bot, CircleAlert, FileCheck2, Home, PenLine, ShieldCheck, Sparkles, TriangleAlert, Wand2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useToast } from "@/components/Toast";
import { Button, Card, CardHeader, Chip, Empty, PageHeader, Skeleton, StatusChip, cx } from "@/components/ui";
import { ApiError, api, yen } from "@/lib/api";

type Issue = { severity: "high" | "medium"; code: string; message: string; excerpt: string | null };
type Copy = { id: string; generator: string; title: string; catch_copy: string; body: string; highlights: string[]; issues: Issue[];
  status: string; edited_by: string | null; approved_by: string | null; created_at: string; blocking: boolean };
type Facts = Record<string, string | number | null>;
type Lite = { id: string; listing_no: string; status: string; label: string; price: number | null; kind: string };

function IssueList({ issues }: { issues: Issue[] }) {
  if (!issues.length) {
    return <p className="flex items-center gap-2 rounded-2xl bg-emerald-500/10 px-4 py-3 text-sm text-emerald-700 dark:text-emerald-300"><ShieldCheck className="size-4" />表示規約の機械チェックで問題は見つかりませんでした（最終確認は宅建士）</p>;
  }
  return (
    <ul className="space-y-2">
      {issues.map((i, k) => (
        <li key={k} className={cx("flex items-start gap-2 rounded-2xl px-4 py-2.5 text-sm", i.severity === "high" ? "bg-rose-500/10 text-rose-800 dark:text-rose-200" : "bg-amber-400/12 text-amber-900 dark:text-amber-200")}>
          {i.severity === "high" ? <CircleAlert className="mt-0.5 size-4 shrink-0" /> : <TriangleAlert className="mt-0.5 size-4 shrink-0" />}
          <span className="flex-1">{i.message}{i.excerpt && <span className="ml-2 rounded-md bg-white/60 px-1.5 font-mono text-xs dark:bg-black/20">…{i.excerpt}…</span>}</span>
          <Chip tone={i.severity === "high" ? "critical" : "warning"}>{i.severity === "high" ? "要修正" : "確認"}</Chip>
        </li>
      ))}
    </ul>
  );
}

function Typewriter({ text }: { text: string }) {
  const [n, setN] = useState(0);
  useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setN(text.length); return; }
    setN(0);
    const t = setInterval(() => setN((v) => (v >= text.length ? (clearInterval(t), v) : v + 3)), 12);
    return () => clearInterval(t);
  }, [text]);
  return <>{text.slice(0, n)}{n < text.length && <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse bg-brand-400 align-middle" />}</>;
}

export default function AssistantPage() {
  const toast = useToast();
  const [list, setList] = useState<Lite[] | null>(null);
  const [sel, setSel] = useState<string | null>(null);
  const [facts, setFacts] = useState<Facts | null>(null);
  const [copies, setCopies] = useState<Copy[]>([]);
  const [draft, setDraft] = useState<{ title: string; catch_copy: string; body: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [fresh, setFresh] = useState<string | null>(null);
  const [status, setStatus] = useState<{ provider: string; model: string } | null>(null);
  const [free, setFree] = useState("駅徒歩3分の日本一便利な新築マンション！");
  const [freeIssues, setFreeIssues] = useState<Issue[] | null>(null);

  useEffect(() => {
    api<{ provider: string; model: string }>("/ai/status").then(setStatus).catch(() => {});
    api<{ items: { name: string; units: { unit_no: string; listings: { id: string; listing_no: string; status: string; kind: string; rent_yen: number | null; price_yen: number | null }[] }[] }[] }>("/properties")
      .then((r) => {
        const items: Lite[] = r.items.flatMap((b) => b.units.flatMap((u) => u.listings.slice(0, 1).map((l) => ({
          id: l.id, listing_no: l.listing_no, status: l.status, kind: l.kind, label: `${b.name} ${u.unit_no}`, price: l.rent_yen ?? l.price_yen }))));
        setList(items);
        setSel(items.find((i) => i.status === "open")?.id ?? items[0]?.id ?? null);
      });
  }, []);

  const load = useCallback(async (id: string) => {
    const r = await api<{ facts: Facts; items: Copy[] }>(`/ai/listings/${id}/copies`);
    setFacts(r.facts);
    setCopies(r.items);
    const d = r.items.find((c) => c.status === "draft");
    setDraft(d ? { title: d.title, catch_copy: d.catch_copy, body: d.body } : null);
  }, []);
  useEffect(() => { if (sel) { setFacts(null); load(sel); } }, [sel, load]);

  useEffect(() => {
    const t = setTimeout(() => {
      if (!free.trim()) { setFreeIssues([]); return; }
      api<{ issues: Issue[] }>("/ai/compliance-check", { method: "POST", body: JSON.stringify({ text: free, listing_id: sel }) }).then((r) => setFreeIssues(r.issues)).catch(() => {});
    }, 350);
    return () => clearTimeout(t);
  }, [free, sel]);

  const current = copies.find((c) => c.status === "draft") ?? null;
  const approved = copies.find((c) => c.status === "approved") ?? null;
  const dirty = useMemo(() => !!(current && draft && (draft.title !== current.title || draft.catch_copy !== current.catch_copy || draft.body !== current.body)), [current, draft]);

  async function act(fn: () => Promise<unknown>, ok: string) {
    setBusy(true);
    try { await fn(); toast("success", ok); if (sel) await load(sel); }
    catch (e) { toast("error", e instanceof ApiError ? e.message : String(e)); }
    finally { setBusy(false); }
  }

  return (
    <>
      <PageHeader eyebrow="AI Assistant" title={<>不動産特化 <span className="text-gradient">AI アシスタント</span></>}
        sub="物件データだけを根拠に紹介文を作り、表示規約の機械チェック（特定用語・数値の矛盾・必須表示）を通してから、人が承認してポータルへ送ります。"
        actions={status && <Chip tone={status.provider === "claude" ? "violet" : "neutral"}><span className="inline-flex items-center gap-1"><Bot className="size-3" />{status.provider === "claude" ? "Claude（claude-opus-5-5）" : "テンプレート生成（外部 API なし）"}</span></Chip>} />

      <div className="grid gap-4 xl:grid-cols-[280px_1fr]">
        <Card className="h-fit p-2">
          <p className="px-3 pt-2 pb-1 text-xs font-semibold text-slate-500">募集を選ぶ</p>
          {list === null && <Skeleton className="m-2 h-40" />}
          <ul className="space-y-1">
            {list?.map((l) => (
              <li key={l.id}>
                <button onClick={() => setSel(l.id)} className={cx("w-full rounded-xl px-3 py-2 text-left transition", sel === l.id ? "bg-brand-500/12 ring-1 ring-brand-400/40" : "hover:bg-slate-900/[0.04] dark:hover:bg-white/[0.04]")}>
                  <p className="flex items-center gap-2 text-sm font-medium"><Home className="size-3.5 text-slate-400" />{l.label}</p>
                  <p className="mt-0.5 flex items-center gap-2 text-[11px] text-slate-500"><StatusChip status={l.status} />{yen(l.price)}</p>
                </button>
              </li>
            ))}
          </ul>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader icon={<Sparkles className="size-4" />} title="物件紹介文" sub={facts ? `${facts.building}・${facts.layout}・${facts.area_sqm}㎡・${facts.station} 徒歩${facts.walk_minutes}分・築${facts.age_years}年` : ""}
              actions={<Button loading={busy} onClick={() => act(async () => { const c = await api<Copy>(`/ai/listings/${sel}/copies`, { method: "POST" }); setFresh(c.id); }, "紹介文を生成しました")} icon={<Wand2 className="size-4" />}>AI で生成</Button>} />
            <div className="px-6 pb-6">
              {!facts && <Skeleton className="h-40" />}
              {facts && !current && !approved && <Empty icon={<Sparkles className="size-6" />} title="まだ下書きがありません" sub="「AI で生成」を押すと、物件データだけを根拠に紹介文を作ります。" />}
              {facts && !current && approved && (
                <div className="popover rounded-2xl p-5">
                  <p className="text-[11px] font-semibold tracking-wider text-emerald-600 uppercase dark:text-emerald-300">掲載中の紹介文（承認済み）</p>
                  <p className="mt-2 text-lg font-semibold">{approved.title}</p>
                  <p className="mt-1 text-sm text-emerald-700 dark:text-emerald-300">{approved.catch_copy}</p>
                  <p className="mt-3 text-sm leading-relaxed whitespace-pre-wrap text-slate-700 dark:text-slate-200">{approved.body}</p>
                  <p className="mt-3 text-xs text-slate-500">書き直すときは「AI で生成」で新しい下書きを作ります（承認すると今の文と入れ替わります）。</p>
                </div>
              )}
              {current && draft && (
                <div className="grid gap-5 lg:grid-cols-2">
                  <div className="space-y-3">
                    <label className="block text-xs text-slate-500">タイトル<input type="text" className="mt-1 w-full" value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} /></label>
                    <label className="block text-xs text-slate-500">キャッチコピー<input type="text" className="mt-1 w-full" value={draft.catch_copy} onChange={(e) => setDraft({ ...draft, catch_copy: e.target.value })} /></label>
                    <label className="block text-xs text-slate-500">本文<textarea rows={8} className="mt-1 w-full" value={draft.body} onChange={(e) => setDraft({ ...draft, body: e.target.value })} /></label>
                    <div className="flex flex-wrap gap-2">
                      <Button variant="secondary" disabled={!dirty} loading={busy} icon={<PenLine className="size-4" />}
                        onClick={() => act(() => api(`/ai/copies/${current.id}`, { method: "PATCH", body: JSON.stringify(draft) }), "修正を保存し、もう一度チェックしました")}>修正を保存して再チェック</Button>
                      <Button disabled={current.blocking || dirty} loading={busy} icon={<BadgeCheck className="size-4" />}
                        title={current.blocking ? "要修正の指摘を直してください" : dirty ? "先に修正を保存してください" : ""}
                        onClick={() => act(() => api(`/ai/copies/${current.id}/approve`, { method: "POST" }), "承認しました。掲載中のポータルへ反映します")}>承認してポータルへ反映</Button>
                    </div>
                  </div>
                  <div className="space-y-3">
                    <div className="popover rounded-2xl p-5">
                      <p className="text-[11px] font-semibold tracking-wider text-brand-600 uppercase dark:text-brand-300">ポータル掲載イメージ</p>
                      <p className="mt-2 text-lg font-semibold">{fresh === current.id ? <Typewriter text={current.title} /> : current.title}</p>
                      <p className="mt-1 text-sm text-emerald-700 dark:text-emerald-300">{current.catch_copy}</p>
                      <p className="mt-3 text-sm leading-relaxed whitespace-pre-wrap text-slate-700 dark:text-slate-200">{fresh === current.id ? <Typewriter text={current.body} /> : current.body}</p>
                      <div className="mt-3 flex flex-wrap gap-1.5">{current.highlights.map((h) => <Chip key={h} tone="info">{h}</Chip>)}</div>
                      <p className="mt-3 text-[10px] text-slate-400">生成: {current.generator}{current.edited_by && `・修正: ${current.edited_by}`}</p>
                    </div>
                    <IssueList issues={current.issues} />
                  </div>
                </div>
              )}
              {approved && (
                <p className="mt-4 flex items-center gap-2 rounded-2xl border border-emerald-400/30 px-4 py-2.5 text-sm"><FileCheck2 className="size-4 text-emerald-500" />
                  承認済みの紹介文：<b className="truncate">{approved.title}</b><span className="ml-auto text-xs text-slate-500">承認 {approved.approved_by}</span></p>
              )}
            </div>
          </Card>

          <Card>
            <CardHeader icon={<ShieldCheck className="size-4" />} title="広告文の表示規約チェック" sub="入力するとすぐに判定します（選んだ募集のデータと照合）" />
            <div className="grid gap-4 px-6 pb-6 lg:grid-cols-2">
              <textarea rows={5} aria-label="チェックする広告文" value={free} onChange={(e) => setFree(e.target.value)} />
              <div>{freeIssues === null ? <Skeleton className="h-24" /> : <IssueList issues={freeIssues} />}</div>
            </div>
          </Card>
        </div>
      </div>
    </>
  );
}
