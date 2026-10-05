"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { IDEMPOTENCY_HEADER, api, unwrap, type Schemas } from "./client";

export type Ingredient = Schemas["Ingredient"];
export type IngredientDetail = Schemas["IngredientDetail"];
export type IngredientWrite = Schemas["IngredientWriteRequest"];
export type IngredientCategory = Ingredient["category"];
export type BaseUnit = Ingredient["base_unit"];
export type PurchaseUnit = Schemas["PurchaseUnit"];
export type StockMovement = Schemas["Movement"];
export type MovementKind = StockMovement["kind"];
export type Zone = Schemas["Zone"];
export type Supplier = Schemas["Supplier"];
export type SupplierWrite = Schemas["SupplierWriteRequest"];
export type Recipe = Schemas["Recipe"];
export type RecipeLineWrite = Schemas["RecipeLineRequest"];
export type PurchaseOrder = Schemas["PO"];
export type PurchaseOrderStatus = PurchaseOrder["status"];
export type PurchaseOrderWrite = Schemas["POWriteRequest"];
export type ReceiptWrite = Schemas["ReceiptWriteRequest"];
export type StockCount = Schemas["Count"];
export type StockCountDetail = Schemas["CountDetail"];
export type PrepTask = Schemas["PrepTask"];

export const INGREDIENT_CATEGORIES: readonly IngredientCategory[] = [
  "produce",
  "protein",
  "dairy",
  "dry",
  "beverage",
  "packaging",
  "prep",
  "other",
];
export const BASE_UNITS: readonly BaseUnit[] = ["g", "ml", "each"];
export const MOVEMENT_KINDS: readonly MovementKind[] = [
  "receive",
  "sale",
  "sale_reversal",
  "waste",
  "transfer_in",
  "transfer_out",
  "count",
  "prep_produced",
  "prep_used",
];

export const inventoryKeys = {
  all: (locationId: string) => ["locations", locationId, "inventory"] as const,
  ingredients: (locationId: string) => ["locations", locationId, "inventory", "ingredients"] as const,
  ingredient: (locationId: string, id: string) => ["locations", locationId, "inventory", "ingredients", id] as const,
  zones: (locationId: string) => ["locations", locationId, "inventory", "zones"] as const,
  suppliers: (locationId: string) => ["locations", locationId, "inventory", "suppliers"] as const,
  itemRecipe: (locationId: string, itemId: string) =>
    ["locations", locationId, "inventory", "recipes", "item", itemId] as const,
  prepRecipe: (locationId: string, ingredientId: string) =>
    ["locations", locationId, "inventory", "recipes", "prep", ingredientId] as const,
  plateCosts: (locationId: string) => ["locations", locationId, "inventory", "plate-costs"] as const,
  orders: (locationId: string) => ["locations", locationId, "inventory", "purchase-orders"] as const,
  order: (locationId: string, id: string) => ["locations", locationId, "inventory", "purchase-orders", id] as const,
  counts: (locationId: string) => ["locations", locationId, "inventory", "counts"] as const,
  count: (locationId: string, id: string) => ["locations", locationId, "inventory", "counts", id] as const,
  prepTasks: (locationId: string, day: string) => ["locations", locationId, "inventory", "prep-tasks", day] as const,
  adjustments: (locationId: string, optionId: string) =>
    ["locations", locationId, "inventory", "adjustments", optionId] as const,
};

const path = (locationId: string) => ({ params: { path: { location_id: locationId } } });

function useInvalidateInventory(locationId: string) {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: inventoryKeys.all(locationId) });
}

// --- Zones and suppliers ------------------------------------------------------------------------

export function useZones(locationId: string) {
  return useQuery({
    queryKey: inventoryKeys.zones(locationId),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/inventory/zones", path(locationId))),
  });
}

export function useSaveZone(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async ({ id, name, sort_order }: { id?: string; name: string; sort_order?: number }) =>
      id
        ? unwrap(
            await api.PUT("/api/v1/locations/{location_id}/inventory/zones/{zone_id}", {
              params: { path: { location_id: locationId, zone_id: id } },
              body: { name, sort_order: sort_order ?? 0 },
            }),
          )
        : unwrap(
            await api.POST("/api/v1/locations/{location_id}/inventory/zones", {
              ...path(locationId),
              body: { name, sort_order: sort_order ?? 0 },
            }),
          ),
    onSuccess: invalidate,
  });
}

export function useArchiveZone(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async (zoneId: string) =>
      unwrap(
        await api.DELETE("/api/v1/locations/{location_id}/inventory/zones/{zone_id}", {
          params: { path: { location_id: locationId, zone_id: zoneId } },
        }),
      ),
    onSuccess: invalidate,
  });
}

export function useSuppliers(locationId: string) {
  return useQuery({
    queryKey: inventoryKeys.suppliers(locationId),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/inventory/suppliers", path(locationId))),
  });
}

export function useSaveSupplier(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: SupplierWrite }) =>
      id
        ? unwrap(
            await api.PATCH("/api/v1/locations/{location_id}/inventory/suppliers/{supplier_id}", {
              params: { path: { location_id: locationId, supplier_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/inventory/suppliers", { ...path(locationId), body })),
    onSuccess: invalidate,
  });
}

// --- Ingredients and stock (INV-01, INV-02) -----------------------------------------------------

export function useIngredients(locationId: string, { enabled = true }: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: inventoryKeys.ingredients(locationId),
    enabled,
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/inventory/ingredients", path(locationId))),
  });
}

export function useIngredient(locationId: string, ingredientId: string) {
  return useQuery({
    queryKey: inventoryKeys.ingredient(locationId, ingredientId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/inventory/ingredients/{ingredient_id}", {
          params: { path: { location_id: locationId, ingredient_id: ingredientId } },
        }),
      ),
  });
}

export function useSaveIngredient(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: IngredientWrite }) =>
      id
        ? unwrap(
            await api.PATCH("/api/v1/locations/{location_id}/inventory/ingredients/{ingredient_id}", {
              params: { path: { location_id: locationId, ingredient_id: id } },
              body,
            }),
          )
        : unwrap(
            await api.POST("/api/v1/locations/{location_id}/inventory/ingredients", { ...path(locationId), body }),
          ),
    onSuccess: invalidate,
  });
}

export function useSetStockSettings(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async ({
      ingredientId,
      ...body
    }: {
      ingredientId: string;
      storage_zone_id: string | null;
      par_level: string;
      reorder_point: string;
    }) =>
      unwrap(
        await api.PUT("/api/v1/locations/{location_id}/inventory/ingredients/{ingredient_id}/stock", {
          params: { path: { location_id: locationId, ingredient_id: ingredientId } },
          body,
        }),
      ),
    onSuccess: invalidate,
  });
}

// --- Recipes and plate cost (MNU-04) ------------------------------------------------------------

export type RecipeOwner = { kind: "item"; id: string } | { kind: "prep"; id: string };

export function useRecipe(locationId: string, owner: RecipeOwner | null) {
  return useQuery({
    queryKey:
      owner?.kind === "prep"
        ? inventoryKeys.prepRecipe(locationId, owner.id)
        : inventoryKeys.itemRecipe(locationId, owner?.id ?? "none"),
    enabled: owner !== null,
    queryFn: async () => {
      if (owner?.kind === "prep") {
        return unwrap(
          await api.GET("/api/v1/locations/{location_id}/inventory/ingredients/{ingredient_id}/recipe", {
            params: { path: { location_id: locationId, ingredient_id: owner.id } },
          }),
        );
      }
      return unwrap(
        await api.GET("/api/v1/locations/{location_id}/inventory/items/{item_id}/recipe", {
          params: { path: { location_id: locationId, item_id: owner?.id ?? "" } },
        }),
      );
    },
  });
}

export function useSaveRecipe(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async ({
      owner,
      yield_quantity,
      lines,
    }: {
      owner: RecipeOwner;
      yield_quantity: string;
      lines: RecipeLineWrite[];
    }) => {
      const body = { yield_quantity, lines };
      if (owner.kind === "prep") {
        return unwrap(
          await api.PUT("/api/v1/locations/{location_id}/inventory/ingredients/{ingredient_id}/recipe", {
            params: { path: { location_id: locationId, ingredient_id: owner.id } },
            body,
          }),
        );
      }
      return unwrap(
        await api.PUT("/api/v1/locations/{location_id}/inventory/items/{item_id}/recipe", {
          params: { path: { location_id: locationId, item_id: owner.id } },
          body,
        }),
      );
    },
    onSuccess: invalidate,
  });
}

/** Plate cost per item with a recipe; needs inventory.edit (the menu hides the column otherwise). */
export function usePlateCosts(locationId: string, { enabled = true }: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: inventoryKeys.plateCosts(locationId),
    enabled,
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/inventory/plate-costs", path(locationId))),
  });
}

/** MNU-03: a modifier option's stock adjustments ("add bacon" depletes 30 g bacon). */
export function useModifierAdjustments(locationId: string, optionId: string | null) {
  return useQuery({
    queryKey: inventoryKeys.adjustments(locationId, optionId ?? "none"),
    enabled: optionId !== null,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/inventory/modifier-options/{option_id}/adjustments", {
          params: { path: { location_id: locationId, option_id: optionId ?? "" } },
        }),
      ),
  });
}

export function useSaveModifierAdjustments(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async ({
      optionId,
      adjustments,
    }: {
      optionId: string;
      adjustments: { ingredient_id: string; quantity: string }[];
    }) =>
      unwrap(
        await api.PUT("/api/v1/locations/{location_id}/inventory/modifier-options/{option_id}/adjustments", {
          params: { path: { location_id: locationId, option_id: optionId } },
          body: { adjustments },
        }),
      ),
    onSuccess: invalidate,
  });
}

// --- Purchasing and receiving (INV-04, J-07) ----------------------------------------------------

export function usePurchaseOrders(locationId: string) {
  return useQuery({
    queryKey: inventoryKeys.orders(locationId),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/inventory/purchase-orders", path(locationId))),
  });
}

export function usePurchaseOrder(locationId: string, orderId: string) {
  return useQuery({
    queryKey: inventoryKeys.order(locationId, orderId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/inventory/purchase-orders/{order_id}", {
          params: { path: { location_id: locationId, order_id: orderId } },
        }),
      ),
  });
}

export function useCreatePurchaseOrder(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async (body: PurchaseOrderWrite) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/inventory/purchase-orders", { ...path(locationId), body }),
      ),
    onSuccess: invalidate,
  });
}

/** Marks the PO sent and emails the supplier the PDF (when the supplier has an email). */
export function useSendPurchaseOrder(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async (orderId: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/inventory/purchase-orders/{order_id}/send", {
          params: { path: { location_id: locationId, order_id: orderId } },
        }),
      ),
    onSuccess: invalidate,
  });
}

export function useCancelPurchaseOrder(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async (orderId: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/inventory/purchase-orders/{order_id}/cancel", {
          params: { path: { location_id: locationId, order_id: orderId } },
        }),
      ),
    onSuccess: invalidate,
  });
}

/** Downloads the PO PDF through the typed client and hands it to the browser as a file. */
export function useDownloadPurchaseOrderPdf(locationId: string) {
  return useMutation({
    mutationFn: async ({ orderId, number }: { orderId: string; number: number }) => {
      const blob = unwrap(
        await api.GET("/api/v1/locations/{location_id}/inventory/purchase-orders/{order_id}/pdf", {
          params: { path: { location_id: locationId, order_id: orderId } },
          parseAs: "blob",
        }),
      ) as Blob;
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `PO-${number}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      return blob;
    },
  });
}

/**
 * J-07: receive a delivery against a PO (or ad hoc). The form keeps one Idempotency-Key for its
 * lifetime, so a retry after a lost response can never receive the same delivery twice.
 */
export function useReceive(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async ({ body, idempotencyKey }: { body: ReceiptWrite; idempotencyKey: string }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/inventory/receipts", {
          ...path(locationId),
          body,
          headers: { [IDEMPOTENCY_HEADER]: idempotencyKey },
        }),
      ),
    onSuccess: invalidate,
  });
}

// --- Counts (INV-05) ----------------------------------------------------------------------------

export function useCounts(locationId: string) {
  return useQuery({
    queryKey: inventoryKeys.counts(locationId),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/inventory/counts", path(locationId))),
  });
}

export function useCount(locationId: string, countId: string) {
  return useQuery({
    queryKey: inventoryKeys.count(locationId, countId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/inventory/counts/{count_id}", {
          params: { path: { location_id: locationId, count_id: countId } },
        }),
      ),
  });
}

export function useStartCount(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async (storageZoneId: string | null) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/inventory/counts", {
          ...path(locationId),
          body: { storage_zone_id: storageZoneId },
        }),
      ),
    onSuccess: invalidate,
  });
}

export function useRecordCounts(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      countId,
      lines,
    }: {
      countId: string;
      lines: { ingredient_id: string; counted_quantity: string }[];
    }) =>
      unwrap(
        await api.PUT("/api/v1/locations/{location_id}/inventory/counts/{count_id}", {
          params: { path: { location_id: locationId, count_id: countId } },
          body: { lines },
        }),
      ),
    onSuccess: (count) => queryClient.setQueryData(inventoryKeys.count(locationId, count.id), count),
  });
}

export type CountAction = "submit" | "approve" | "discard";

export function useCountAction(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async ({ countId, action }: { countId: string; action: CountAction }) => {
      const params = { params: { path: { location_id: locationId, count_id: countId } } };
      if (action === "submit")
        return unwrap(await api.POST("/api/v1/locations/{location_id}/inventory/counts/{count_id}/submit", params));
      if (action === "approve")
        return unwrap(await api.POST("/api/v1/locations/{location_id}/inventory/counts/{count_id}/approve", params));
      return unwrap(await api.POST("/api/v1/locations/{location_id}/inventory/counts/{count_id}/discard", params));
    },
    onSuccess: invalidate,
  });
}

// --- Prep production (INV-06) -------------------------------------------------------------------

export function usePrepTasks(locationId: string, day: string) {
  return useQuery({
    queryKey: inventoryKeys.prepTasks(locationId, day),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/inventory/prep-tasks", {
          params: { path: { location_id: locationId }, query: { day } },
        }),
      ),
  });
}

export function useAddPrepTask(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async (body: { business_day: string; ingredient_id: string; quantity: string; note?: string }) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/inventory/prep-tasks", { ...path(locationId), body })),
    onSuccess: invalidate,
  });
}

export function useSetPrepTaskDone(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async ({ taskId, done }: { taskId: string; done: boolean }) =>
      unwrap(
        await api.PATCH("/api/v1/locations/{location_id}/inventory/prep-tasks/{task_id}", {
          params: { path: { location_id: locationId, task_id: taskId } },
          body: { done },
        }),
      ),
    onSuccess: invalidate,
  });
}

export function useProduceBatch(locationId: string) {
  const invalidate = useInvalidateInventory(locationId);
  return useMutation({
    mutationFn: async (body: { ingredient_id: string; quantity: string; task_id?: string | null }) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/inventory/prep-batches", { ...path(locationId), body })),
    onSuccess: invalidate,
  });
}
