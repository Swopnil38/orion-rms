/**
 * Browser-to-printer drivers (INT-04, Architecture §8). The server renders each job to ESC/POS
 * bytes; a driver wraps those bytes in the printer's own HTTP print API and posts them from the
 * POS/KDS browser over the restaurant LAN. Raw port 9100 is not reachable from a browser, which
 * is what the on-site bridge is for.
 */

/** Matches the server's `PrinterDriver` values; "bridge" means the browser does not print. */
export type PrintDriverId = "bridge" | "epson_epos" | "star_webprnt";

/** Where one printer lives, from its settings (never typed in at the till). */
export interface PrinterTarget {
  host: string;
  useHttps: boolean;
}

export interface PrintPayload {
  /** Exact ESC/POS byte stream the server rendered (initialise, text, optional kick, cut). */
  bytes: Uint8Array;
}

/** Why the browser could not deliver a job. The job then goes to the server's bridge queue. */
export type PrintFailureReason =
  | "mixed_content" // https page, http printer: the browser would block it, so we do not try
  | "offline" // the device has no network
  | "unreachable" // refused, CORS, DNS or any other network-level failure
  | "timeout"
  | "rejected" // the printer answered but did not print (cover open, paper out, bad request)
  | "unsupported"; // no browser driver for this printer

export class PrintDeliveryError extends Error {
  readonly reason: PrintFailureReason;

  constructor(reason: PrintFailureReason, message?: string) {
    super(message ?? reason);
    this.name = "PrintDeliveryError";
    this.reason = reason;
  }
}

export interface PrintOptions {
  signal?: AbortSignal;
  /** Give up after this long; default {@link DEFAULT_TIMEOUT_MS}. */
  timeoutMs?: number;
}

export const DEFAULT_TIMEOUT_MS = 8_000;

/** A printer's HTTP print API. Resolves when the printer accepted and printed the job. */
export interface PrintDriver {
  readonly id: PrintDriverId;
  print(target: PrinterTarget, payload: PrintPayload, options?: PrintOptions): Promise<void>;
}

export type FetchLike = (input: string, init: RequestInit) => Promise<Pick<Response, "ok" | "status" | "text">>;
