import { fromBase64 } from "./bytes";
import { selectDriver } from "./drivers";
import { PrintDeliveryError, type PrintDriver, type PrintFailureReason } from "./types";

/** What the server hands the browser to print one job (`print_jobs_browser_claim`). */
export interface BrowserJob {
  id: string;
  driver: string;
  host: string;
  use_https: boolean;
  escpos_b64: string;
}

/** Server calls, injected so the flow is testable without a network. */
export interface DeliveryApi {
  claim(jobId: string): Promise<BrowserJob>;
  report(jobId: string, result: { ok: true } | { ok: false; error: string }): Promise<void>;
}

export type DeliveryOutcome =
  { via: "browser" } | { via: "bridge"; reason: PrintFailureReason | "not_browser" | "claim_failed" };

/**
 * The queued job from the print request's response, if the browser should print it: the response
 * names a driver this build has. A bridge printer, an older server or a driver we do not know
 * gives `null` and the bridge prints it.
 */
export function asBrowserJob(result: unknown): { id: string; driver: string } | null {
  if (typeof result !== "object" || result === null) return null;
  const { id, driver } = result as { id?: unknown; driver?: unknown };
  if (typeof id !== "string" || typeof driver !== "string") return null;
  return selectDriver(driver) ? { id, driver } : null;
}

/**
 * Print one queued job from the browser, falling back to the server's bridge queue.
 *
 * 1. The job's printer has no browser driver: nothing to do, the bridge prints it.
 * 2. Claim the job (a short lease keeps the bridge away while we print).
 * 3. Send it to the printer over the LAN. Success is reported and final.
 * 4. Any failure (mixed content, CORS, offline, timeout, printer error) is reported, which puts the
 *    job straight back in the bridge queue. If even the report is lost, the lease expires and the
 *    bridge takes it, so a job is never dropped (at least once; see docs/print-bridge.md).
 *
 * Never throws: the caller only needs to know where the paper will come from.
 */
export async function deliverJob(
  job: { id: string; driver: string },
  api: DeliveryApi,
  driverFor: (id: string) => PrintDriver | null = selectDriver,
): Promise<DeliveryOutcome> {
  const driver = driverFor(job.driver);
  if (!driver) return { via: "bridge", reason: "not_browser" };

  let claimed: BrowserJob;
  try {
    claimed = await api.claim(job.id);
  } catch {
    // Offline, refused or already being printed: leave it to the queue and the bridge.
    return { via: "bridge", reason: "claim_failed" };
  }

  try {
    await driver.print({ host: claimed.host, useHttps: claimed.use_https }, { bytes: fromBase64(claimed.escpos_b64) });
  } catch (error) {
    const reason = error instanceof PrintDeliveryError ? error.reason : "unreachable";
    const message = error instanceof Error ? error.message : reason;
    await api.report(job.id, { ok: false, error: `${reason}: ${message}` }).catch(() => undefined);
    return { via: "bridge", reason };
  }
  await api.report(job.id, { ok: true }).catch(() => undefined);
  return { via: "browser" };
}
