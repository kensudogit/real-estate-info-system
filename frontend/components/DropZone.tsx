"use client";

import { CloudUpload } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { cx } from "@/components/ui";

/** ドラッグ＆ドロップ / クリックでファイルを選ぶ。 */
export function DropZone({ onFiles, busy, title, sub, multiple = true, children }: {
  onFiles: (files: File[]) => void; busy?: boolean; title: string; sub?: string; multiple?: boolean; children?: ReactNode;
}) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  return (
    <div
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files.length) onFiles(Array.from(e.dataTransfer.files)); }}
      className={cx("relative flex flex-col items-center justify-center gap-3 overflow-hidden rounded-2xl border-2 border-dashed px-6 py-9 text-center transition",
        over ? "scale-[1.01] border-brand-400 bg-brand-500/10" : "border-slate-300/80 hover:border-brand-300 dark:border-white/15 dark:hover:border-brand-400/50",
        busy && "pointer-events-none opacity-60")}>
      {over && <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_center,rgb(129_140_248/0.25),transparent_70%)]" />}
      <div className={cx("grid size-12 place-items-center rounded-2xl bg-gradient-to-br from-brand-500 to-fuchsia-500 text-white shadow-lg shadow-brand-600/30 transition", over && "-translate-y-1")}>
        <CloudUpload className="size-5" />
      </div>
      <div>
        <p className="font-medium">{title}</p>
        {sub && <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{sub}</p>}
      </div>
      <button type="button" onClick={() => input.current?.click()}
        className="rounded-lg px-3 py-1.5 text-sm font-medium text-brand-600 hover:bg-brand-500/10 dark:text-brand-300">
        ファイルを選択
      </button>
      {children}
      <input ref={input} type="file" multiple={multiple} hidden aria-label="ファイルを選択"
        onChange={(e) => { if (e.target.files?.length) onFiles(Array.from(e.target.files)); e.target.value = ""; }} />
    </div>
  );
}
