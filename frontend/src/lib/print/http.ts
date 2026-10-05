import { DEFAULT_TIMEOUT_MS, PrintDeliveryError, type FetchLike, type PrinterTarget, type PrintOptions } from "./types";

/** `host` as the settings store it: "192.168.1.50" or "192.168.1.50:8080"; no scheme, no path. */
export function printerOrigin(target: PrinterTarget): string {
  return `${target.useHttps ? "https" : "http"}://${target.host}`;
}

/**
 * True when the browser would refuse the request as mixed content: an https page (the normal way
 * ORION is served) calling a plain-http printer. Loopback is exempt, as browsers treat it as secure.
 * We refuse up front so the fallback is instant instead of waiting for an opaque network error.
 */
export function isMixedContent(
  target: PrinterTarget,
  pageProtocol: string | undefined = globalThis.location?.protocol,
): boolean {
  if (target.useHttps || pageProtocol !== "https:") return false;
  return !/^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$/.test(target.host);
}

/** POST an XML document to the printer and return its response text, mapping every failure to a
 * {@link PrintDeliveryError} the caller can fall back on. */
export async function postXml(
  url: string,
  body: string,
  target: PrinterTarget,
  options: PrintOptions = {},
  fetchImpl: FetchLike = (u, i) => fetch(u, i),
): Promise<string> {
  if (isMixedContent(target)) {
    throw new PrintDeliveryError("mixed_content", "An https page cannot call a plain-http printer.");
  }
  if (globalThis.navigator?.onLine === false) throw new PrintDeliveryError("offline");

  const controller = new AbortController();
  const onAbort = () => controller.abort();
  options.signal?.addEventListener("abort", onAbort);
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, options.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  try {
    const response = await fetchImpl(url, {
      method: "POST",
      headers: { "Content-Type": "text/xml; charset=utf-8" },
      body,
      signal: controller.signal,
      cache: "no-store",
      credentials: "omit",
    });
    const text = await response.text();
    if (!response.ok) throw new PrintDeliveryError("rejected", `Printer answered ${response.status}.`);
    return text;
  } catch (error) {
    if (error instanceof PrintDeliveryError) throw error;
    throw new PrintDeliveryError(
      timedOut ? "timeout" : "unreachable",
      error instanceof Error ? error.message : undefined,
    );
  } finally {
    clearTimeout(timer);
    options.signal?.removeEventListener("abort", onAbort);
  }
}
