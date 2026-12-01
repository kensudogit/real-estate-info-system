import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import * as apiMod from "@/lib/api";
import { ReplyDraft } from "@/components/ReplyDraft";

const draft = {
  subject: "【桜町ハイツ】お問い合わせありがとうございます", body: "高橋 美咲 様\n内見の候補日をお知らせください。", issues: [], blocking: false,
  generator: "template", customer: "高橋 美咲", note: "下書きです。自動では送信しません",
  recommendations: [{ listing_id: "x", listing_no: "R-B003-B", property: "若葉レジデンス B", layout: "1LDK", area_sqm: 35, walk_minutes: 6,
    station: "桜町駅", rent_yen: 82000, match: 87, reasons: ["同じ駅", "賃料 +3,000円"] }],
};

describe("ReplyDraft", () => {
  it("下書き・規約チェック結果・おすすめ物件を表示し、送信はしない", async () => {
    const spy = vi.spyOn(apiMod, "api").mockResolvedValue(draft as never);
    render(<ReplyDraft dealId="d1" onClose={() => {}} />);
    expect(await screen.findByDisplayValue(draft.subject)).toBeTruthy();
    expect(screen.getByText(/指摘なし/)).toBeTruthy();
    expect(screen.getByText("若葉レジデンス B")).toBeTruthy();
    expect(screen.getByText("87%")).toBeTruthy();
    expect(screen.getByText(/自動では送信しません/)).toBeTruthy();
    expect(spy).toHaveBeenCalledWith("/ai/deals/d1/reply-draft", { method: "POST" });
  });
});

describe("ReplyDraft の判断データ", () => {
  it("使わずに閉じると「不採用」として記録する（本文の保存はサーバー側で行わない）", async () => {
    const spy = vi.spyOn(apiMod, "api").mockImplementation(async (path: string) => (path.endsWith("/reply-draft") ? draft : { outcome: "rejected" }) as never);
    const onClose = vi.fn();
    render(<ReplyDraft dealId="d2" onClose={onClose} />);
    await screen.findByDisplayValue(draft.subject);
    screen.getAllByRole("button", { name: "閉じる" })[0].click();
    expect(onClose).toHaveBeenCalled();
    const call = spy.mock.calls.find(([p]) => p === "/ai/decisions");
    expect(call).toBeTruthy();
    const body = JSON.parse(String((call![1] as RequestInit).body));
    expect(body).toMatchObject({ kind: "reply", ref: "d2", used: false });
  });
});
