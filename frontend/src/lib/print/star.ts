import { toBase64 } from "./bytes";
import { postXml, printerOrigin } from "./http";
import {
  PrintDeliveryError,
  type FetchLike,
  type PrintDriver,
  type PrinterTarget,
  type PrintOptions,
  type PrintPayload,
} from "./types";

/**
 * Star WebPRNT request: the server's ESC/POS bytes as one raw-data element. The wire format is
 * kept in these three small functions so it can be corrected against a real printer without
 * touching callers (docs/print-bridge.md, "Verifying a browser driver").
 */
export function buildWebPrntXml(payload: PrintPayload): string {
  return `<root><StarWebPrint><Request><RawData encoding="base64">${toBase64(payload.bytes)}</RawData></Request></StarWebPrint></root>`;
}

export function webPrntUrl(target: PrinterTarget): string {
  return `${printerOrigin(target)}/StarWebPRNT/SendMessage`;
}

/** WebPRNT answers `<StarWebPrint><Response><Result>OK</Result>...`; anything else is a refusal. */
export function parseWebPrntResponse(xml: string): { ok: boolean; code: string } {
  const result = /<Result>\s*([^<]*?)\s*<\/Result>/i.exec(xml)?.[1] ?? "";
  return { ok: result.toUpperCase() === "OK", code: result };
}

export function createStarDriver(fetchImpl?: FetchLike): PrintDriver {
  return {
    id: "star_webprnt",
    async print(target: PrinterTarget, payload: PrintPayload, options?: PrintOptions) {
      const text = await postXml(webPrntUrl(target), buildWebPrntXml(payload), target, options, fetchImpl);
      const result = parseWebPrntResponse(text);
      if (!result.ok) throw new PrintDeliveryError("rejected", result.code || "The printer did not print.");
    },
  };
}
