"use client";

import { AlertTriangle, Check, Copy, Home, PhoneOutgoing, Sparkles, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Card, Skeleton, cx } from "@/components/ui";
import { ApiError, api, yen } from "@/lib/api";

type Issue = { severity: string; code: string; message: string; excerpt?: string | null };
type Rec = { listing_id: string; listing_no: string; property: string; layout: string; area_sqm: number; walk_minutes: number;
  station: string; rent_yen: number; match: number; reasons: string[] };
type Draft = { subject: string; body: string; issues: Issue[]; blocking: boolean; generator: string; recommendations: Rec[]; customer: string; note: string };

/** 反響への最初の返信を AI が下書きし、条件の近い募集中物件をすすめる。送信はしない（コピーして使う）。
 *  使ったか・どれだけ直したかを判断データとして残す（本文はサーバーに保存しない）。 */
export function ReplyDraft({ dealId, onClose: close, deal, onContacted }: {
  dealId: string; onClose: () => void; deal?: { version: number; stage: string }; onContacted?: () => void;
}) {
  const [d, setD] = useState<Draft | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [copied, setCopied] = useState(false);
  const [used, setUsed] = useState(false);
  const [contacting, setContacting] = useState(false);
  const logged = useRef(false);

  const log = useCallback((wasUsed: boolean, finalText = "") => {
    if (!d || logged.current) return;
    logged.current = true;
    api("/ai/decisions", { method: "POST", body: JSON.stringify({ kind: "reply", ref: dealId, used: wasUsed, original: `${d.subject}\n${d.body}`,
      final: finalText, reason: wasUsed ? null : "下書きを使わずに閉じた" }) }).catch(() => { logged.current = false; });
  }, [d, dealId]);
  const onClose = useCallback(() => { if (!used) log(false); close(); }, [used, log, close]);

  useEffect(() => {
    api<Draft>(`/ai/deals/${dealId}/reply-draft`, { method: "POST" })
      .then((r) => { setD(r); setSubject(r.subject); setBody(r.body); })
      .catch((e) => setErr(e instanceof ApiError ? e.message : String(e)));
  }, [dealId]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function copy() {
    await navigator.clipboard.writeText(`件名：${subject}\n\n${body}`);
    setUsed(true);
    log(true, `${subject}\n${body}`);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4 backdrop-blur-sm" onClick={onClose}>
      <Card className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true" aria-label="AI 返信下書き">
        <div className="flex items-center gap-3 border-b border-slate-200/70 px-6 py-4 dark:border-white/[0.06]">
          <span className="grid size-9 place-items-center rounded-xl bg-gradient-to-br from-brand-500 to-violet-500 text-white"><Sparkles className="size-4" /></span>
          <div className="min-w-0 flex-1">
            <p className="font-semibold">AI 返信下書き</p>
            <p className="truncate text-xs text-slate-500">{d ? `${d.customer} 様への最初の返信 ・ 生成: ${d.generator}` : "下書きを作成しています…"}</p>
          </div>
          <button aria-label="閉じる" onClick={onClose} className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-900/5 dark:hover:bg-white/10"><X className="size-4" /></button>
        </div>
        <div className="grid flex-1 gap-5 overflow-y-auto p-6 md:grid-cols-5">
          <div className="space-y-3 md:col-span-3">
            {err && <p className="rounded-xl bg-rose-500/10 px-3 py-2 text-sm text-rose-700 dark:text-rose-300">{err}</p>}
            {!d && !err && <><Skeleton className="h-9" /><Skeleton className="h-64" /></>}
            {d && (
              <>
                <label className="block text-xs font-medium text-slate-500">件名
                  <input className="mt-1 w-full" value={subject} onChange={(e) => setSubject(e.target.value)} />
                </label>
                <label className="block text-xs font-medium text-slate-500">本文
                  <textarea className="mt-1 h-72 w-full font-[inherit] text-sm leading-relaxed" value={body} onChange={(e) => setBody(e.target.value)} />
                </label>
                {d.issues.length > 0 ? (
                  <ul className="space-y-1">
                    {d.issues.map((i, k) => (
                      <li key={k} className={cx("flex items-start gap-2 rounded-lg px-3 py-1.5 text-xs",
                        i.severity === "high" ? "bg-rose-500/10 text-rose-700 dark:text-rose-300" : "bg-amber-500/10 text-amber-700 dark:text-amber-300")}>
                        <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />{i.message}{i.excerpt && <span className="opacity-70">「{i.excerpt}」</span>}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="flex items-center gap-1.5 text-xs text-emerald-700 dark:text-emerald-300"><Check className="size-3.5" />表示規約チェック：指摘なし（金額・根拠のない用語を確認済み）</p>
                )}
              </>
            )}
          </div>
          <div className="space-y-2 md:col-span-2">
            <p className="flex items-center gap-1.5 text-sm font-semibold"><Home className="size-4 text-brand-500" />条件の近い募集中物件</p>
            {!d && !err && <Skeleton className="h-40" />}
            {d && d.recommendations.length === 0 && <p className="text-xs text-slate-500">おすすめできる募集中の物件はありません。</p>}
            {d?.recommendations.map((r) => (
              <div key={r.listing_id} className="rounded-2xl border border-slate-200/70 p-3 text-sm dark:border-white/[0.08]">
                <div className="flex items-center gap-2">
                  <p className="min-w-0 flex-1 truncate font-medium">{r.property}</p>
                  <span className="rounded-full bg-brand-500/15 px-2 py-0.5 text-[11px] font-semibold tabular-nums text-brand-700 dark:text-brand-200" title="条件の近さ">{r.match}%</span>
                </div>
                <p className="mt-0.5 text-xs text-slate-500">{r.layout}・{r.area_sqm}㎡・{r.station} 徒歩{r.walk_minutes}分</p>
                <p className="mt-1 font-semibold tabular-nums">{yen(r.rent_yen)}</p>
                <div className="mt-1.5 flex flex-wrap gap-1">{r.reasons.map((x) => <span key={x} className="rounded-md bg-slate-900/[0.05] px-1.5 py-0.5 text-[11px] text-slate-600 dark:bg-white/[0.06] dark:text-slate-300">{x}</span>)}</div>
              </div>
            ))}
            <p className="pt-1 text-[11px] text-slate-500">面積・駅徒歩・築年数・階数・賃料・駅・間取りの近さで選んでいます（k 近傍法）。</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3 border-t border-slate-200/70 px-6 py-3 dark:border-white/[0.06]">
          <p className="flex-1 text-xs text-slate-500">{d?.note ?? "自動では送信しません"}</p>
          <Button variant="ghost" onClick={onClose}>閉じる</Button>
          {used && deal?.stage === "new" && (
            <Button variant="secondary" loading={contacting} icon={<PhoneOutgoing className="size-4" />} onClick={async () => {
              setContacting(true);
              try {
                await api(`/deals/${dealId}`, { method: "PATCH", body: JSON.stringify({ stage: "contacted", version: deal.version }) });
                onContacted?.();
                close();
              } finally { setContacting(false); }
            }}>送信したので「連絡済」にする</Button>
          )}
          <Button disabled={!d} onClick={copy} icon={copied ? <Check className="size-4" /> : <Copy className="size-4" />}>{copied ? "コピーしました" : "件名と本文をコピー"}</Button>
        </div>
      </Card>
    </div>
  );
}
