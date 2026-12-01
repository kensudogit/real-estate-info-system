"use client";

import {
  Building2, ChevronsUpDown, FileSignature, KanbanSquare, LayoutDashboard, Menu, Moon, RefreshCw, ScrollText, Search,
  Sun, Wallet, X, Landmark, Inbox, BrainCircuit, Bot, BookOpen, ListChecks, Activity,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { CommandPalette, type Command } from "@/components/CommandPalette";
import { GUIDE_WIDTH, UsageGuide } from "@/components/UsageGuide";
import { useToast } from "@/components/Toast";
import { cx, Kbd } from "@/components/ui";
import { api, currentUser, setUser } from "@/lib/api";

type Me = { login: string; display_name: string; role: string; owner_id: string | null };
type DevUser = { login: string; display_name: string; role: string };

const MeCtx = createContext<Me | null>(null);
export const useMe = () => useContext(MeCtx);

const NAV = [
  { href: "/", label: "ダッシュボード", icon: LayoutDashboard },
  { href: "/today", label: "今日の仕事", icon: ListChecks },
  { href: "/properties", label: "物件・募集", icon: Building2 },
  { href: "/deals", label: "反響・追客", icon: KanbanSquare },
  { href: "/brokerage", label: "媒介契約", icon: FileSignature },
  { href: "/money", label: "請求・入金・送金", icon: Wallet },
  { href: "/insights", label: "データ分析", icon: BrainCircuit },
  { href: "/assistant", label: "AI アシスタント", icon: Bot },
  { href: "/ai-ops", label: "AI 運用・判断データ", icon: Activity },
  { href: "/audit", label: "監査ログ", icon: ScrollText, admin: true },
];
const ROLE_LABEL: Record<string, string> = { admin: "管理者", staff: "社員", owner: "オーナー" };

function Backdrop() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="absolute -top-48 -left-40 size-[640px] rounded-full bg-brand-500/25 blur-[130px] animate-aurora dark:bg-brand-600/25" />
      <div className="absolute top-1/4 -right-52 size-[600px] rounded-full bg-emerald-400/20 blur-[140px] animate-aurora [animation-delay:-7s] dark:bg-emerald-600/15" />
      <div className="absolute -bottom-64 left-1/4 size-[680px] rounded-full bg-sky-400/20 blur-[150px] animate-aurora [animation-delay:-13s] dark:bg-indigo-600/15" />
      {/* 建築図面のような方眼 */}
      <div className="absolute inset-0 bg-[linear-gradient(rgb(100_116_139/0.07)_1px,transparent_1px),linear-gradient(90deg,rgb(100_116_139/0.07)_1px,transparent_1px)] [background-size:40px_40px] [mask-image:radial-gradient(ellipse_at_top,black,transparent_70%)] dark:bg-[linear-gradient(rgb(255_255_255/0.04)_1px,transparent_1px),linear-gradient(90deg,rgb(255_255_255/0.04)_1px,transparent_1px)]" />
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const toast = useToast();
  const [me, setMe] = useState<Me | null>(null);
  const [users, setUsers] = useState<DevUser[]>([]);
  const [palette, setPalette] = useState(false);
  const [mobile, setMobile] = useState(false);
  const [dark, setDark] = useState(true);
  const [guide, setGuide] = useState(false);
  const [guideDocked, setGuideDocked] = useState(false);

  useEffect(() => {
    setUser(currentUser());
    setDark(document.documentElement.classList.contains("dark"));
    api<Me>("/me").then(setMe).catch(() => setMe(null));
    api<{ items: DevUser[] }>("/dev/users").then((r) => setUsers(r.items)).catch(() => {});
  }, []);

  const staff = me ? me.role !== "owner" : false;
  useEffect(() => {
    if (me?.role === "owner" && path !== "/owner") router.replace("/owner");
  }, [me, path, router]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((v) => !v); }
      // 入力中でなければ ? で利用手順を開閉
      const typing = e.target instanceof Element && !!e.target.closest("input,textarea,select,[contenteditable=true]");
      if (e.key === "?" && !e.ctrlKey && !e.metaKey && !typing) { e.preventDefault(); setGuide((v) => !v); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => { setMobile(false); }, [path]);

  const toggleTheme = useCallback(() => {
    const next = !document.documentElement.classList.contains("dark");
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("re.theme", next ? "dark" : "light");
    setDark(next);
  }, []);

  const switchUser = (login: string) => { setUser(login); window.location.href = "/"; };

  const commands = useMemo<Command[]>(() => {
    const nav = NAV.filter((n) => staff && (!n.admin || me?.role === "admin")).map<Command>((n) => ({
      id: n.href, group: "移動", label: n.label, icon: <n.icon className="size-4" />, run: () => router.push(n.href),
    }));
    const acts: Command[] = staff ? [
      { id: "inq", group: "操作", label: "反響メールを取り込む（デモ）", icon: <Inbox className="size-4" />,
        run: () => api<{ created: number }>("/inquiries/demo", { method: "POST" }).then((r) => { toast("success", `反響 ${r.created} 件を取り込みました`); router.push("/deals"); }) },
      { id: "sync", group: "操作", label: "ポータル掲載を今すぐ同期", icon: <RefreshCw className="size-4" />,
        run: () => api<{ processed: number }>("/portal/sync", { method: "POST" }).then((r) => toast("success", `同期ジョブ ${r.processed} 件を処理しました`)) },
      { id: "copy", group: "操作", label: "AI で物件紹介文を作る", icon: <Bot className="size-4" />, run: () => router.push("/assistant") },
      { id: "price", group: "操作", label: "AI 賃料査定を開く", icon: <BrainCircuit className="size-4" />, run: () => router.push("/insights") },
      { id: "bank", group: "操作", label: "入金明細を取り込んで消込（デモ）", icon: <Landmark className="size-4" />, run: () => router.push("/money?tab=bank") },
    ] : [];
    const help: Command = { id: "guide", group: "表示", label: "利用手順を開く", icon: <BookOpen className="size-4" />, run: () => setGuide(true) };
    const theme: Command = { id: "theme", group: "表示", label: dark ? "ライトモードに切り替え" : "ダークモードに切り替え",
      icon: dark ? <Sun className="size-4" /> : <Moon className="size-4" />, run: toggleTheme };
    const who = users.filter((u) => u.login !== me?.login).map<Command>((u) => ({
      id: `u-${u.login}`, group: "ユーザー切替（開発用）", label: `${u.display_name} に切り替え`, hint: ROLE_LABEL[u.role],
      icon: <ChevronsUpDown className="size-4" />, run: () => switchUser(u.login),
    }));
    return [...nav, ...acts, help, theme, ...who];
  }, [staff, me, users, dark, router, toast, toggleTheme]);

  const mainRef = useRef<HTMLElement>(null);
  useEffect(() => { mainRef.current?.scrollTo({ top: 0 }); }, [path]);

  const sidebar = (
    <aside className="glass flex h-full flex-col overflow-hidden rounded-none border-y-0 border-l-0 px-3 py-5 lg:rounded-3xl lg:border">
      <Link href={staff ? "/" : "/owner"} className="mb-7 flex shrink-0 items-center gap-3 px-3">
        {/* eslint-disable-next-line @next/next/no-img-element -- 小さな固定ロゴなので最適化は不要 */}
        <img src="/PC.png" alt="EstateOS ロゴ" width={40} height={40}
          className="size-10 shrink-0 rounded-2xl object-cover shadow-lg ring-1 shadow-brand-600/30 ring-white/20" />
        <div className="leading-tight">
          <p className="text-[15px] font-semibold tracking-tight">Estate<span className="text-gradient">OS</span></p>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">不動産情報システム</p>
        </div>
      </Link>
      <nav className="-mx-1 flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto overscroll-contain px-1" aria-label="メイン">
        {staff ? NAV.filter((n) => !n.admin || me?.role === "admin").map((n) => {
          const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
          return (
            <Link key={n.href} href={n.href}
              className={cx("group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition",
                active ? "bg-gradient-to-r from-brand-500/15 via-violet-500/10 to-transparent text-brand-700 shadow-[inset_0_0_0_1px_rgb(56_189_248/0.18),0_8px_24px_-12px_rgb(56_189_248/0.45)] dark:from-brand-400/20 dark:via-violet-400/10 dark:text-white"
                  : "text-slate-600 hover:bg-slate-900/[0.04] hover:text-slate-900 dark:text-slate-400 dark:hover:bg-white/[0.05] dark:hover:text-slate-100")}>
              {active && <span className="absolute top-2 bottom-2 left-0 w-[3px] rounded-full bg-gradient-to-b from-brand-400 to-emerald-400" />}
              <n.icon className={cx("size-[18px] transition group-hover:scale-110", active && "text-brand-500 drop-shadow-[0_0_6px_rgb(56_189_248/0.6)] dark:text-brand-300")} />
              <span className="flex-1">{n.label}</span>
            </Link>
          );
        }) : (
          <Link href="/owner" className="flex items-center gap-3 rounded-xl bg-brand-500/12 px-3 py-2.5 text-sm font-medium text-brand-700 dark:bg-white/[0.08] dark:text-white">
            <Wallet className="size-[18px]" /> 収支・送金
          </Link>
        )}
      </nav>
      <div className="mt-4 shrink-0 rounded-2xl border border-slate-200/70 bg-white/50 p-3 dark:border-white/10 dark:bg-white/[0.03]">
        <p className="mb-1.5 text-[11px] font-medium text-slate-500 dark:text-slate-400">操作ユーザー（開発用）</p>
        <select aria-label="操作ユーザー" className="w-full" value={me?.login ?? ""} onChange={(e) => switchUser(e.target.value)}>
          {users.map((u) => <option key={u.login} value={u.login}>{u.display_name}（{ROLE_LABEL[u.role]}）</option>)}
        </select>
      </div>
    </aside>
  );

  return (
    <MeCtx.Provider value={me}>
      <Backdrop />
      <div className="mx-auto flex h-dvh max-w-[1680px] gap-6 overflow-hidden transition-[padding] duration-300 lg:p-4"
        style={guideDocked ? { paddingRight: GUIDE_WIDTH + 32 } : undefined}>
        <div className="hidden h-full w-64 shrink-0 lg:block">{sidebar}</div>
        {mobile && (
          <div className="fixed inset-0 z-40 bg-slate-950/40 backdrop-blur-sm lg:hidden" onClick={() => setMobile(false)}>
            <div className="h-full w-72" onClick={(e) => e.stopPropagation()}>{sidebar}</div>
          </div>
        )}
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          <header className="z-30 flex shrink-0 items-center gap-3 px-4 py-3 lg:px-0 lg:pt-0">
            <button className="rounded-xl p-2 hover:bg-slate-900/5 lg:hidden dark:hover:bg-white/10" aria-label="メニュー" onClick={() => setMobile((v) => !v)}>
              {mobile ? <X className="size-5" /> : <Menu className="size-5" />}
            </button>
            <button onClick={() => setPalette(true)}
              className="glass flex h-11 flex-1 items-center gap-3 rounded-2xl px-4 text-left text-sm text-slate-500 transition hover:text-slate-700 md:max-w-md dark:text-slate-400 dark:hover:text-slate-200">
              <Search className="size-4" />
              <span className="flex-1">{staff ? "建物・募集番号・顧客・操作を検索…" : "操作を検索…"}</span>
              <span className="hidden items-center gap-1 sm:flex"><Kbd>Ctrl</Kbd><Kbd>K</Kbd></span>
            </button>
            <div className="ml-auto flex items-center gap-2">
              <button onClick={() => setGuide((v) => !v)} aria-label="利用手順" aria-pressed={guide}
                className={cx("glass flex h-11 items-center gap-2 rounded-2xl px-3.5 text-sm font-medium transition", guide ? "text-violet-600 ring-2 ring-violet-400/40 dark:text-violet-300" : "text-slate-600 hover:text-violet-600 dark:text-slate-300 dark:hover:text-violet-300")}>
                <BookOpen className="size-4.5" /><span className="hidden md:inline">利用手順</span><span className="hidden lg:inline"><Kbd>?</Kbd></span>
              </button>
              <button onClick={toggleTheme} aria-label={dark ? "ライトモード" : "ダークモード"}
                className="glass grid size-11 place-items-center rounded-2xl text-slate-600 transition hover:text-brand-600 dark:text-slate-300 dark:hover:text-brand-300">
                {dark ? <Sun className="size-4.5" /> : <Moon className="size-4.5" />}
              </button>
              {me && (
                <div className="glass hidden h-11 items-center gap-2.5 rounded-2xl pr-4 pl-1.5 sm:flex">
                  <div className="grid size-8 place-items-center rounded-xl bg-gradient-to-br from-brand-400 to-emerald-400 text-xs font-bold text-white">
                    {me.display_name.slice(0, 1)}
                  </div>
                  <div className="leading-tight">
                    <p className="text-[13px] font-medium">{me.display_name}</p>
                    <p className="text-[10px] text-slate-500 dark:text-slate-400">{ROLE_LABEL[me.role]}</p>
                  </div>
                </div>
              )}
            </div>
          </header>
          {/* メインはこの中だけでスクロール（影・フォーカス枠が切れないよう左右に余白をとる） */}
          <main ref={mainRef} id="main-scroll" tabIndex={-1}
            className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pt-4 pb-16 outline-none lg:-mx-3 lg:px-3 lg:pt-8">{children}</main>
        </div>
      </div>
      <UsageGuide open={guide} onClose={() => setGuide(false)} path={path} onModeChange={setGuideDocked} />
      <CommandPalette open={palette} onClose={() => setPalette(false)} commands={commands} searchable={staff} />
    </MeCtx.Provider>
  );
}
