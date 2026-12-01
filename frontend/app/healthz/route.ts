// 死活監視（Railway のヘルスチェック）。画面に加えて API まで応答できるかを確かめる。
const API = process.env.API_BASE_URL ?? "http://127.0.0.1:8400";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const r = await fetch(`${API}/healthz`, { cache: "no-store", signal: AbortSignal.timeout(3000) });
    if (r.ok) return Response.json({ ok: true, web: true, api: true });
  } catch {
    // API がまだ起動中（DB 待ちなど）
  }
  return Response.json({ ok: false, web: true, api: false }, { status: 503 });
}
