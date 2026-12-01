"use client";

export const USER_KEY = "re.devUser";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details: Record<string, unknown> = {}) {
    super(message);
  }
}

export function currentUser(): string {
  if (typeof window === "undefined") return "";
  return window.localStorage.getItem(USER_KEY) ?? "staff1";
}

export function setUser(login: string) {
  window.localStorage.setItem(USER_KEY, login);
  // ダウンロードリンク（ヘッダを付けられない）用。開発用の切替のみ
  document.cookie = `dev_user=${encodeURIComponent(login)}; path=/; SameSite=Strict`;
}

export async function api<T = unknown>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("X-User", currentUser());
  if (init.body && !(init.body instanceof FormData) && !headers.has("content-type")) headers.set("content-type", "application/json");
  const res = await fetch(`/api${path}`, { ...init, headers, cache: "no-store" });
  const text = await res.text();
  const json = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const e = json?.error ?? {};
    throw new ApiError(res.status, e.code ?? "UNKNOWN", e.message ?? `HTTP ${res.status}`, e.details ?? {});
  }
  return json as T;
}

export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function fmtDate(iso: string, withTime = false): string {
  const d = new Date(iso);
  return withTime
    ? d.toLocaleString("ja-JP", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString("ja-JP", { month: "numeric", day: "numeric" });
}

export const yen = (n: number | null | undefined) => (n === null || n === undefined ? "-" : `¥${n.toLocaleString("ja-JP")}`);
export const man = (n: number) => (n >= 10000 ? `${(n / 10000).toLocaleString("ja-JP", { maximumFractionDigits: 1 })}万円` : `${n.toLocaleString("ja-JP")}円`);

// 状態の表示（色だけでなく文字でも示す）
export const STATUS: Record<string, { label: string; tone: string }> = {
  draft: { label: "下書き", tone: "neutral" }, open: { label: "募集中", tone: "good" }, paused: { label: "一時停止", tone: "warning" },
  applied: { label: "申込あり", tone: "violet" }, contracted: { label: "成約", tone: "info" }, withdrawn: { label: "募集終了", tone: "neutral" },
  new: { label: "反響", tone: "critical" }, contacted: { label: "連絡済", tone: "info" }, viewing: { label: "内見", tone: "violet" },
  applying: { label: "申込", tone: "warning" }, won: { label: "成約", tone: "good" }, lost: { label: "失注", tone: "neutral" },
  partially_paid: { label: "一部入金", tone: "warning" }, paid: { label: "入金済", tone: "good" }, void: { label: "取消", tone: "neutral" },
  unmatched: { label: "未処理", tone: "neutral" }, matched: { label: "消込済", tone: "good" }, review: { label: "要確認", tone: "critical" },
  signed: { label: "契約済", tone: "info" }, active: { label: "入居中", tone: "good" }, approved: { label: "承認済", tone: "good" },
};
// 募集の状態遷移（バックエンドの LISTING_TRANSITIONS と同じ）
export const LISTING_NEXT: Record<string, string[]> = {
  draft: ["open", "withdrawn"], open: ["paused", "applied", "withdrawn"], paused: ["open", "withdrawn"],
  applied: ["contracted", "open"], contracted: [], withdrawn: [],
};
export const DEAL_NEXT: Record<string, string[]> = {
  new: ["contacted", "lost"], contacted: ["viewing", "applying", "lost"], viewing: ["applying", "contacted", "lost"],
  applying: ["won", "viewing", "lost"], won: [], lost: ["contacted"],
};
export const PORTAL_LABEL: Record<string, string> = { suumo: "SUUMO", homes: "HOME'S", athome: "at home" };
