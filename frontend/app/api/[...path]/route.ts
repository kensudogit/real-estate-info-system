// FastAPI への中継（BFF）。ブラウザは同一オリジンの /api だけを叩く。
// PoC は開発用ヘッダ X-User をそのまま渡す（本番は Entra ID のセッションから付与。OPEN）。
import { NextRequest } from "next/server";

const API = process.env.API_BASE_URL ?? "http://127.0.0.1:8400";
const PASS_REQ = ["content-type", "x-user"];
const PASS_RES = ["content-type", "content-disposition", "x-request-id"];

async function forward(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const url = `${API}/api/${path.map(encodeURIComponent).join("/")}${req.nextUrl.search}`;
  const headers = new Headers();
  for (const h of PASS_REQ) {
    const v = req.headers.get(h);
    if (v) headers.set(h, v);
  }
  // ダウンロード用リンク（<a href>）はヘッダを付けられないので、クッキーの開発用ユーザーを使う
  if (!headers.has("x-user")) {
    const u = req.cookies.get("dev_user")?.value;
    if (u) headers.set("x-user", u);
  }
  const body = ["GET", "HEAD"].includes(req.method) ? undefined : await req.arrayBuffer();
  const res = await fetch(url, { method: req.method, headers, body, cache: "no-store" });
  const out = new Headers({ "cache-control": "no-store" });
  for (const h of PASS_RES) {
    const v = res.headers.get(h);
    if (v) out.set(h, v);
  }
  return new Response(await res.arrayBuffer(), { status: res.status, headers: out });
}

export const GET = forward;
export const POST = forward;
export const PATCH = forward;
export const dynamic = "force-dynamic";
