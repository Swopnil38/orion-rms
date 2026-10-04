"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";

export type Menu = Schemas["Menu"];
export type MenuWindow = Schemas["MenuWindow"];
export type MenuCategory = Schemas["Category"];
export type MenuItem = Schemas["Item"];
export type MenuItemWrite = Schemas["ItemWriteRequest"];
export type ModifierGroup = Schemas["ModifierGroup"];
export type ModifierGroupWrite = Schemas["ModifierGroupWriteRequest"];
export type EightySixEntry = Schemas["EightySixEntry"];
export type Allergen = MenuItem["allergens"][number];
export type DietaryTag = MenuItem["dietary_tags"][number];
export type StationKey = MenuItem["station"];
export type Course = MenuItem["course"];

/** The 14 major allergens, in the order the PRD lists them (MNU-02). */
export const ALLERGENS: readonly Allergen[] = [
  "celery",
  "gluten",
  "crustaceans",
  "eggs",
  "fish",
  "lupin",
  "milk",
  "molluscs",
  "mustard",
  "tree_nuts",
  "peanuts",
  "sesame",
  "soy",
  "sulphites",
];
export const DIETARY_TAGS: readonly DietaryTag[] = [
  "vegan",
  "vegetarian",
  "gluten_free",
  "dairy_free",
  "halal",
  "kosher",
  "nut_free",
];
export const STATION_KEYS: readonly StationKey[] = ["grill", "fry", "saute", "cold", "pastry", "bar", "none"];
export const COURSES: readonly Course[] = ["starter", "main", "dessert", "drink"];

export const menuKeys = {
  all: (locationId: string) => ["locations", locationId, "menu"] as const,
  menus: (locationId: string) => ["locations", locationId, "menu", "menus"] as const,
  categories: (locationId: string) => ["locations", locationId, "menu", "categories"] as const,
  items: (locationId: string) => ["locations", locationId, "menu", "items"] as const,
  item: (locationId: string, itemId: string) => ["locations", locationId, "menu", "items", itemId] as const,
  modifierGroups: (locationId: string) => ["locations", locationId, "menu", "modifier-groups"] as const,
  eightySix: (locationId: string) => ["locations", locationId, "menu", "eighty-six"] as const,
};

const path = (locationId: string) => ({ params: { path: { location_id: locationId } } });

function useInvalidateMenu(locationId: string) {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: menuKeys.all(locationId) });
}

// --- Menus and availability (MNU-01) ------------------------------------------------------------

export function useMenus(locationId: string) {
  return useQuery({
    queryKey: menuKeys.menus(locationId),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/menu/menus", path(locationId))),
  });
}

export function useSaveMenu(locationId: string) {
  const invalidate = useInvalidateMenu(locationId);
  return useMutation({
    mutationFn: async ({ id, ...body }: { id?: string; name: string; sort_order?: number }) =>
      id
        ? unwrap(
            await api.PATCH("/api/v1/locations/{location_id}/menu/menus/{menu_id}", {
              params: { path: { location_id: locationId, menu_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/menu/menus", { ...path(locationId), body })),
    onSuccess: invalidate,
  });
}

export function useArchiveMenu(locationId: string) {
  const invalidate = useInvalidateMenu(locationId);
  return useMutation({
    mutationFn: async (menuId: string) =>
      unwrap(
        await api.DELETE("/api/v1/locations/{location_id}/menu/menus/{menu_id}", {
          params: { path: { location_id: locationId, menu_id: menuId } },
        }),
      ),
    onSuccess: invalidate,
  });
}

export function useSetMenuAvailability(locationId: string) {
  const invalidate = useInvalidateMenu(locationId);
  return useMutation({
    mutationFn: async ({ menuId, offered, windows }: { menuId: string; offered: boolean; windows: MenuWindow[] }) =>
      unwrap(
        await api.PUT("/api/v1/locations/{location_id}/menu/menus/{menu_id}/availability", {
          params: { path: { location_id: locationId, menu_id: menuId } },
          body: { offered, windows },
        }),
      ),
    onSuccess: invalidate,
  });
}

// --- Categories ---------------------------------------------------------------------------------

export function useCategories(locationId: string) {
  return useQuery({
    queryKey: menuKeys.categories(locationId),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/menu/categories", path(locationId))),
  });
}

export function useSaveCategory(locationId: string) {
  const invalidate = useInvalidateMenu(locationId);
  return useMutation({
    mutationFn: async ({ id, ...body }: { id?: string; menu_id: string; name: string; color_index?: number }) =>
      id
        ? unwrap(
            await api.PATCH("/api/v1/locations/{location_id}/menu/categories/{category_id}", {
              params: { path: { location_id: locationId, category_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/menu/categories", { ...path(locationId), body })),
    onSuccess: invalidate,
  });
}

export function useArchiveCategory(locationId: string) {
  const invalidate = useInvalidateMenu(locationId);
  return useMutation({
    mutationFn: async (categoryId: string) =>
      unwrap(
        await api.DELETE("/api/v1/locations/{location_id}/menu/categories/{category_id}", {
          params: { path: { location_id: locationId, category_id: categoryId } },
        }),
      ),
    onSuccess: invalidate,
  });
}

// --- Items (MNU-02) -----------------------------------------------------------------------------

export function useMenuItems(locationId: string) {
  return useQuery({
    queryKey: menuKeys.items(locationId),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/menu/items", path(locationId))),
  });
}

export function useMenuItem(locationId: string, itemId: string | null) {
  return useQuery({
    queryKey: menuKeys.item(locationId, itemId ?? "new"),
    enabled: itemId !== null,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/menu/items/{item_id}", {
          params: { path: { location_id: locationId, item_id: itemId ?? "" } },
        }),
      ),
  });
}

export function useSaveMenuItem(locationId: string) {
  const invalidate = useInvalidateMenu(locationId);
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: MenuItemWrite }) =>
      id
        ? unwrap(
            await api.PATCH("/api/v1/locations/{location_id}/menu/items/{item_id}", {
              params: { path: { location_id: locationId, item_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/menu/items", { ...path(locationId), body })),
    onSuccess: invalidate,
  });
}

export function useArchiveMenuItem(locationId: string) {
  const invalidate = useInvalidateMenu(locationId);
  return useMutation({
    mutationFn: async (itemId: string) =>
      unwrap(
        await api.DELETE("/api/v1/locations/{location_id}/menu/items/{item_id}", {
          params: { path: { location_id: locationId, item_id: itemId } },
        }),
      ),
    onSuccess: invalidate,
  });
}

/** Per-location price override (null clears it and falls back to the base price). */
export function useSetItemPriceOverride(locationId: string) {
  const invalidate = useInvalidateMenu(locationId);
  return useMutation({
    mutationFn: async ({ itemId, amount, currency }: { itemId: string; amount: number | null; currency: string }) =>
      unwrap(
        await api.PUT("/api/v1/locations/{location_id}/menu/items/{item_id}/price", {
          params: { path: { location_id: locationId, item_id: itemId } },
          body: { price_override: amount === null ? null : { amount, currency } },
        }),
      ),
    onSuccess: invalidate,
  });
}

// --- 86 list (MNU-05) ---------------------------------------------------------------------------

export function useEightySixList(locationId: string) {
  return useQuery({
    queryKey: menuKeys.eightySix(locationId),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/menu/eighty-six", path(locationId))),
  });
}

export function useSetEightySix(locationId: string) {
  const invalidate = useInvalidateMenu(locationId);
  return useMutation({
    mutationFn: async ({ itemId, is86d }: { itemId: string; is86d: boolean }) =>
      unwrap(
        await api.PUT("/api/v1/locations/{location_id}/menu/items/{item_id}/eighty-six", {
          params: { path: { location_id: locationId, item_id: itemId } },
          body: { is_86d: is86d },
        }),
      ),
    onSuccess: invalidate,
  });
}

// --- Modifier groups (MNU-03) -------------------------------------------------------------------

export function useModifierGroups(locationId: string) {
  return useQuery({
    queryKey: menuKeys.modifierGroups(locationId),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/menu/modifier-groups", path(locationId))),
  });
}

export function useSaveModifierGroup(locationId: string) {
  const invalidate = useInvalidateMenu(locationId);
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: ModifierGroupWrite }) =>
      id
        ? unwrap(
            await api.PUT("/api/v1/locations/{location_id}/menu/modifier-groups/{group_id}", {
              params: { path: { location_id: locationId, group_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/menu/modifier-groups", { ...path(locationId), body })),
    onSuccess: invalidate,
  });
}

export function useArchiveModifierGroup(locationId: string) {
  const invalidate = useInvalidateMenu(locationId);
  return useMutation({
    mutationFn: async (groupId: string) =>
      unwrap(
        await api.DELETE("/api/v1/locations/{location_id}/menu/modifier-groups/{group_id}", {
          params: { path: { location_id: locationId, group_id: groupId } },
        }),
      ),
    onSuccess: invalidate,
  });
}
