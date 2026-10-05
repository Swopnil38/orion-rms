"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { enqueue } from "@/lib/offline/outbox";
import type { DeliveryApi } from "@/lib/print";

import { api, unwrap, type Schemas } from "./client";

export type Printer = Schemas["Printer"];
export type PrinterWithToken = Schemas["PrinterWithToken"];
export type PrinterCreate = Schemas["PrinterCreateRequest"];
export type PrinterPatch = Schemas["PatchedPrinterUpdateRequest"];
export type PrinterKind = Schemas["PrinterKindEnum"];
export type PrintJob = Schemas["PrintJob"];
export type PrintJobStatus = Schemas["PrintJobStatusEnum"];
export type PrintJobKind = Schemas["PrintJobKindEnum"];

/** Characters per line the server can render for (Architecture §8). */
export const PAPER_WIDTHS = [32, 42, 48] as const;
export type PrinterDriver = Schemas["DriverEnum"];
export const PRINTER_DRIVERS: readonly PrinterDriver[] = ["bridge", "epson_epos", "star_webprnt"];
export const PRINTER_KINDS: readonly PrinterKind[] = ["receipt", "kitchen"];
export const JOB_STATUSES: readonly PrintJobStatus[] = ["queued", "claimed", "done", "dead"];

export const printKeys = {
  printers: (loc: string) => ["locations", loc, "print", "printers"] as const,
  jobs: (loc: string, status: string) => ["locations", loc, "print", "jobs", status] as const,
  allJobs: (loc: string) => ["locations", loc, "print", "jobs"] as const,
};

const path = (loc: string) => ({ params: { path: { location_id: loc } } });

export function usePrinters(loc: string, { enabled = true }: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: printKeys.printers(loc),
    enabled,
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/print/printers", path(loc))),
  });
}

/** Add (create) or edit (id + patch) a printer. Create answers with the one-time bridge token. */
export function useSavePrinter(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (v: { id?: string; create?: PrinterCreate; patch?: PrinterPatch }): Promise<Printer> => {
      if (v.id) {
        return unwrap(
          await api.PATCH("/api/v1/locations/{location_id}/print/printers/{printer_id}", {
            params: { path: { location_id: loc, printer_id: v.id } },
            body: v.patch ?? {},
          }),
        );
      }
      return unwrap(
        await api.POST("/api/v1/locations/{location_id}/print/printers", {
          ...path(loc),
          body: v.create as PrinterCreate,
        }),
      );
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: printKeys.printers(loc) }),
  });
}

/** Issue a new bridge token; the old one stops working at once. */
export function useRotateToken(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (printerId: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/print/printers/{printer_id}/token", {
          params: { path: { location_id: loc, printer_id: printerId } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: printKeys.printers(loc) }),
  });
}

export function useTestPrint(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (printerId: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/print/printers/{printer_id}/test", {
          params: { path: { location_id: loc, printer_id: printerId } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: printKeys.allJobs(loc) }),
  });
}

/** The print queue, newest first; `status` "" means all. Polls so a manager sees the bridge work. */
export function usePrintJobs(loc: string, status: PrintJobStatus | "") {
  return useQuery({
    queryKey: printKeys.jobs(loc, status),
    refetchInterval: 5_000,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/print/jobs", {
          params: { path: { location_id: loc }, query: status ? { status } : {} },
        }),
      ),
  });
}

export function useRetryJob(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (jobId: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/print/jobs/{job_id}/retry", {
          params: { path: { location_id: loc, job_id: jobId } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: printKeys.allJobs(loc) }),
  });
}

// --- Receipts and chits from the POS / KDS (POS-07), through the offline outbox ---------------

export const printUrls = {
  receipts: (loc: string) => `/api/v1/locations/${loc}/print/receipts`,
  chits: (loc: string) => `/api/v1/locations/${loc}/print/chits`,
};

/** Outbox group for one document, so a button can show the state of its own print request. */
export const printGroup = (kind: "receipt" | "chit", id: string) => `print:${kind}:${id}`;

/**
 * Queue a print request. Every call gets its own Idempotency-Key from the outbox, kept across
 * retries and reloads, so a flaky network never prints twice; a deliberate reprint is a new call.
 * The entry is independent: a refused print never blocks check or kitchen writes behind it.
 */
export function queuePrint(loc: string, kind: "receipt" | "chit", id: string, label: string) {
  return enqueue({
    method: "POST",
    url: kind === "receipt" ? printUrls.receipts(loc) : printUrls.chits(loc),
    body: kind === "receipt" ? { check_id: id } : { ticket_id: id },
    label,
    group: printGroup(kind, id),
    independent: true,
  });
}

// --- Printing from the browser over the printer's HTTP API (lib/print) ----------------------

/** The calls `lib/print`'s `deliverJob` makes: lease the job, then report how it went. A failure
 * report hands the job straight to the server's bridge queue. */
export function browserDeliveryApi(loc: string): DeliveryApi {
  const path = (jobId: string) => ({ params: { path: { location_id: loc, job_id: jobId } } });
  return {
    claim: async (jobId) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/print/jobs/{job_id}/browser-claim", path(jobId))),
    report: async (jobId, result) => {
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/print/jobs/{job_id}/browser-result", {
          ...path(jobId),
          body: { ok: result.ok, error: result.ok ? "" : result.error.slice(0, 300) },
        }),
      );
    },
  };
}
