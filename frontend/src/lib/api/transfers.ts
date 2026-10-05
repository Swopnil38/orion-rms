"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";
import { inventoryKeys } from "./inventory";

export type Transfer = Schemas["Transfer"];
export type TransferLine = Schemas["TransferLine"];
export type TransferStatus = Schemas["TransferStatusEnum"];
export type TransferLocation = Schemas["TransferLocation"];
export type TransferWrite = Schemas["TransferWriteRequest"];
export type TransferReceive = Schemas["TransferReceiveRequest"];

export const TRANSFER_STATUSES: readonly TransferStatus[] = ["draft", "sent", "received", "cancelled"];

export const transferKeys = {
  all: (loc: string) => ["locations", loc, "inventory", "transfers"] as const,
  destinations: (loc: string) => ["locations", loc, "inventory", "transfers", "destinations"] as const,
  outgoing: (loc: string) => ["locations", loc, "inventory", "transfers", "outgoing"] as const,
  incoming: (loc: string) => ["locations", loc, "inventory", "transfers", "incoming"] as const,
};

const path = (loc: string) => ({ path: { location_id: loc } });
const withTransfer = (loc: string, transferId: string) => ({
  params: { path: { location_id: loc, transfer_id: transferId } },
});

export function useTransferDestinations(loc: string, enabled = true) {
  return useQuery({
    queryKey: transferKeys.destinations(loc),
    enabled,
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/inventory/transfer-destinations", { params: path(loc) })),
  });
}

export function useOutgoingTransfers(loc: string) {
  return useQuery({
    queryKey: transferKeys.outgoing(loc),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/inventory/transfers/outgoing", { params: path(loc) })),
  });
}

export function useIncomingTransfers(loc: string) {
  return useQuery({
    queryKey: transferKeys.incoming(loc),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/inventory/transfers/incoming", { params: path(loc) })),
  });
}

/** Every transfer action changes stock on one or both sides, so stock lists refresh too. */
function useInvalidateTransfers(loc: string) {
  const qc = useQueryClient();
  return () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: transferKeys.all(loc) }),
      qc.invalidateQueries({ queryKey: inventoryKeys.ingredients(loc) }),
    ]);
}

/** Creates a draft (no ``id``) or replaces a draft's notes and lines. */
export function useSaveTransfer(loc: string) {
  const invalidate = useInvalidateTransfers(loc);
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: TransferWrite }) =>
      id
        ? unwrap(
            await api.PATCH("/api/v1/locations/{location_id}/inventory/transfers/{transfer_id}", {
              ...withTransfer(loc, id),
              body: { notes: body.notes, lines: body.lines },
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/inventory/transfers", { params: path(loc), body })),
    onSuccess: invalidate,
  });
}

/** Stock leaves the sender now. */
export function useSendTransfer(loc: string) {
  const invalidate = useInvalidateTransfers(loc);
  return useMutation({
    mutationFn: async (transferId: string) =>
      unwrap(
        await api.POST(
          "/api/v1/locations/{location_id}/inventory/transfers/{transfer_id}/send",
          withTransfer(loc, transferId),
        ),
      ),
    onSuccess: invalidate,
  });
}

export function useCancelTransfer(loc: string) {
  const invalidate = useInvalidateTransfers(loc);
  return useMutation({
    mutationFn: async (transferId: string) =>
      unwrap(
        await api.POST(
          "/api/v1/locations/{location_id}/inventory/transfers/{transfer_id}/cancel",
          withTransfer(loc, transferId),
        ),
      ),
    onSuccess: invalidate,
  });
}

/** Checks in what arrived; any difference from what was sent is kept as variance. */
export function useReceiveTransfer(loc: string) {
  const invalidate = useInvalidateTransfers(loc);
  return useMutation({
    mutationFn: async ({ transferId, body }: { transferId: string; body: TransferReceive }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/inventory/transfers/{transfer_id}/receive", {
          ...withTransfer(loc, transferId),
          body,
        }),
      ),
    onSuccess: invalidate,
  });
}
