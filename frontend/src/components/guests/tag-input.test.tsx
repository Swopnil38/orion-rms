import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { addTag, TagInput } from "./tag-input";

describe("addTag", () => {
  it("trims, drops trailing commas and ignores duplicates", () => {
    expect(addTag([], "  peanuts, ")).toEqual(["peanuts"]);
    expect(addTag(["Peanuts"], "peanuts")).toEqual(["Peanuts"]);
    expect(addTag(["a"], "   ")).toEqual(["a"]);
    expect(addTag([], "x".repeat(50))[0]).toHaveLength(40);
  });
});

function Harness() {
  const [tags, setTags] = useState<string[]>(["shellfish"]);
  return <TagInput label="Allergies" value={tags} onChange={setTags} removeLabel={(t) => `Remove ${t}`} />;
}

describe("TagInput (GST-01 allergies and tags)", () => {
  it("adds with Enter and removes with the chip button or Backspace", () => {
    render(<Harness />);
    const input = screen.getByLabelText("Allergies");
    fireEvent.change(input, { target: { value: "peanuts" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.getByText("peanuts")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove shellfish" }));
    expect(screen.queryByText("shellfish")).not.toBeInTheDocument();
    fireEvent.keyDown(input, { key: "Backspace" });
    expect(screen.queryByText("peanuts")).not.toBeInTheDocument();
  });
});
