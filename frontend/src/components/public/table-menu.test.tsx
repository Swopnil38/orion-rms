import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { MenuGroup, MenuItem, PublicMenu } from "@/lib/api/public";

import { ItemSheet } from "./item-sheet";
import { renderPublic } from "./test-utils";
import { MenuFilterPanel, MenuList } from "./table-menu";

const usd = (amount: number) => ({ amount, currency: "USD" });

const item = (over: Partial<MenuItem>): MenuItem => ({
  id: "i1",
  category_id: "c1",
  name: "Burger",
  description: "Beef and a bun",
  price: usd(1500),
  available: true,
  allergens: [],
  dietary_tags: [],
  image_url: "",
  modifier_group_ids: [],
  ...over,
});

const menu = (items: MenuItem[]): PublicMenu => ({
  location_name: "Demo Bistro",
  currency: "USD",
  menus: [{ id: "m1", name: "Dinner" }],
  categories: [{ id: "c1", menu_id: "m1", name: "Mains" }],
  items,
  modifier_groups: [],
});

describe("MenuList (FOH-06)", () => {
  it("lists dishes with their allergens and dietary tags, and picks one to add", () => {
    const onPick = vi.fn();
    const burger = item({ allergens: ["gluten", "milk"], dietary_tags: ["halal"] });
    renderPublic(<MenuList menu={menu([burger])} canOrder filtered={false} onPick={onPick} />);
    expect(screen.getByRole("heading", { name: "Mains" })).toBeInTheDocument();
    expect(screen.getByText("$15.00")).toBeInTheDocument();
    expect(screen.getByText("Contains Gluten")).toBeInTheDocument();
    expect(screen.getByText("Contains Milk")).toBeInTheDocument();
    expect(screen.getByText("Halal")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add Burger" }));
    expect(onPick).toHaveBeenCalledWith(burger);
  });

  it("does not let an 86'd dish be ordered", () => {
    renderPublic(<MenuList menu={menu([item({ available: false })])} canOrder filtered={false} onPick={() => {}} />);
    expect(screen.getByRole("button", { name: "Burger is unavailable" })).toBeDisabled();
  });

  it("is read-only when ordering is off", () => {
    renderPublic(<MenuList menu={menu([item({})])} canOrder={false} filtered={false} onPick={() => {}} />);
    expect(screen.queryByRole("button", { name: /Add/ })).not.toBeInTheDocument();
  });

  it("explains an empty menu, and an empty result under filters", () => {
    const { unmount } = renderPublic(<MenuList menu={menu([])} canOrder filtered={false} onPick={() => {}} />);
    expect(screen.getByText("The menu is not available")).toBeInTheDocument();
    unmount();
    renderPublic(<MenuList menu={menu([])} canOrder filtered onPick={() => {}} />);
    expect(screen.getByText("Nothing matches your filters")).toBeInTheDocument();
  });
});

describe("MenuFilterPanel", () => {
  it("adds and clears allergen and dietary filters", () => {
    const onChange = vi.fn();
    renderPublic(<MenuFilterPanel value={{ allergens: ["milk"], dietary: [] }} onChange={onChange} />);
    expect(screen.getByText("Allergies and diets (1 chosen)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: "Peanuts" }));
    expect(onChange).toHaveBeenLastCalledWith({ allergens: ["milk", "peanuts"], dietary: [] });
    fireEvent.click(screen.getByRole("checkbox", { name: "Vegan" }));
    expect(onChange).toHaveBeenLastCalledWith({ allergens: ["milk"], dietary: ["vegan"] });
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(onChange).toHaveBeenLastCalledWith({ allergens: [], dietary: [] });
  });
});

describe("ItemSheet", () => {
  const sauce: MenuGroup = {
    id: "g1",
    name: "Sauce",
    min_select: 1,
    max_select: 1,
    options: [
      { id: "o1", name: "BBQ", price_delta: usd(0), child_group_ids: [] },
      { id: "o2", name: "Truffle", price_delta: usd(250), child_group_ids: [] },
    ],
  };

  it("blocks adding until a required choice is made, then reports the choice with the live price", () => {
    const onAdd = vi.fn();
    const burger = item({ modifier_group_ids: ["g1"] });
    renderPublic(<ItemSheet item={burger} groups={[sauce]} currency="USD" onClose={() => {}} onAdd={onAdd} />);
    fireEvent.click(screen.getByRole("button", { name: "Add to order ($15.00)" }));
    expect(onAdd).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("Make a choice for Sauce.");

    fireEvent.click(screen.getByRole("radio", { name: /Truffle/ }));
    fireEvent.change(screen.getByLabelText("Allergy or dietary note"), { target: { value: "No nuts" } });
    fireEvent.click(screen.getByRole("button", { name: "Add to order ($17.50)" }));
    expect(onAdd).toHaveBeenCalledWith(burger, {
      quantity: 1,
      selection: { g1: ["o2"] },
      notes: "",
      allergy: "No nuts",
    });
  });
});
