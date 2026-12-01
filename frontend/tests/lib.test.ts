import { DEAL_NEXT, LISTING_NEXT, STATUS, man, yen } from "@/lib/api";

describe("表示用の関数", () => {
  it("円の表示", () => {
    expect(yen(79000)).toBe("¥79,000");
    expect(yen(null)).toBe("-");
    expect(man(1_280_000)).toBe("128万円");
    expect(man(9000)).toBe("9,000円");
  });
  it("状態遷移の表はバックエンドと同じ（成約・募集終了からは動かせない）", () => {
    expect(LISTING_NEXT.contracted).toEqual([]);
    expect(LISTING_NEXT.applied).toContain("open");
    expect(DEAL_NEXT.new).toEqual(["contacted", "lost"]);
  });
  it("すべての遷移先に表示名がある", () => {
    for (const to of [...Object.values(LISTING_NEXT).flat(), ...Object.values(DEAL_NEXT).flat()]) expect(STATUS[to]?.label).toBeTruthy();
  });
});
