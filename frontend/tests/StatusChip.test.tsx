import { render, screen } from "@testing-library/react";
import { StatusChip } from "@/components/ui";

describe("StatusChip", () => {
  it("色だけでなく文字で状態を示す", () => {
    render(<StatusChip status="review" />);
    expect(screen.getByText("要確認")).toBeInTheDocument();
  });
  it("未知の状態はそのまま表示", () => {
    render(<StatusChip status="xyz" />);
    expect(screen.getByText("xyz")).toBeInTheDocument();
  });
});
