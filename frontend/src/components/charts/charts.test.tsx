import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { BarList } from "./bar-list";
import { ChartFrame } from "./chart-frame";
import { MixBar } from "./mix-bar";
import { Sparkline } from "./sparkline";

describe("charts", () => {
  it("draws nothing for a single point", () => {
    const { container } = render(<Sparkline values={[4]} label="Sales trend" />);
    expect(container.querySelector("svg")).toBeNull();
  });

  it("describes a sparkline as an image", () => {
    render(<Sparkline values={[1, 3, 2, 5]} label="Sales trend, up" />);
    expect(screen.getByRole("img", { name: "Sales trend, up" })).toBeInTheDocument();
  });

  it("scales bar widths to the largest value and keeps rank order", () => {
    render(
      <BarList
        label="Top items"
        rows={[
          { key: "a", name: "Burger", amount: 10, display: "$10" },
          { key: "b", name: "Salad", amount: 5, display: "$5" },
          { key: "c", name: "Water", amount: 0, display: "$0" },
        ]}
      />,
    );
    const items = within(screen.getByRole("list", { name: "Top items" })).getAllByRole("listitem");
    expect(items).toHaveLength(3);
    const widths = items.map((li) => (li.querySelector("[style]") as HTMLElement).style.width);
    expect(widths).toEqual(["100%", "50%", "4%"]);
  });

  it("shows shares of the whole in the mix legend", () => {
    render(
      <MixBar
        label="Sales by channel"
        parts={[
          { key: "dine", name: "Dine-in", amount: 75, display: "$75" },
          { key: "counter", name: "Counter", amount: 25, display: "$25" },
        ]}
      />,
    );
    expect(screen.getByText("75%")).toBeInTheDocument();
    expect(screen.getByText("25%")).toBeInTheDocument();
  });

  it("offers the same figures as a table for assistive tech", () => {
    render(
      <ChartFrame
        height={100}
        summary="Net sales rose"
        caption="Day"
        columns={["Day", "Net sales"]}
        rows={[{ label: "Mon", values: ["$10"] }]}
      >
        <svg />
      </ChartFrame>,
    );
    expect(screen.getByRole("img", { name: "Net sales rose" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Mon.*\$10/ })).toBeInTheDocument();
  });
});
