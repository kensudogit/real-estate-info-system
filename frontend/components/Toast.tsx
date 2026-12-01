"use client";

import { CircleAlert, CircleCheck, X } from "lucide-react";
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { cx } from "@/components/ui";

type Toast = { id: number; kind: "success" | "error"; text: string };
const Ctx = createContext<(kind: Toast["kind"], text: string) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((kind: Toast["kind"], text: string) => {
    const id = Date.now() + Math.random();
    setItems((s) => [...s, { id, kind, text }]);
    setTimeout(() => setItems((s) => s.filter((t) => t.id !== id)), 4200);
  }, []);
  return (
    <Ctx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed right-5 bottom-5 z-[60] flex w-[min(380px,calc(100vw-2.5rem))] flex-col gap-2" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} role="status"
            className="popover pointer-events-auto flex items-start gap-3 rounded-2xl px-4 py-3 text-sm animate-toast-in">
            {t.kind === "success"
              ? <CircleCheck className="mt-0.5 size-4 shrink-0 text-status-good" />
              : <CircleAlert className="mt-0.5 size-4 shrink-0 text-status-critical" />}
            <p className="flex-1">{t.text}</p>
            <button aria-label="閉じる" onClick={() => setItems((s) => s.filter((x) => x.id !== t.id))}
              className={cx("rounded-md p-0.5 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200")}>
              <X className="size-3.5" />
            </button>
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}

export const useToast = () => useContext(Ctx);
