import { toHex } from "./bytes";
import { postXml, printerOrigin } from "./http";
import {
  PrintDeliveryError,
  type FetchLike,
  type PrintDriver,
  type PrinterTarget,
  type PrintOptions,
  type PrintPayload,
} from "./types";

const NS = "http://www.epson-pos.com/schemas/2011/03/epos-print";
const DEVICE_ID = "local_printer";
const TIMEOUT_PARAM_MS = 10_000;

/** Epson ePOS-Print XML: the server's ESC/POS bytes as one hex `<command>` in a SOAP envelope. */
export function buildEposXml(payload: PrintPayload): string {
  return (
    `<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>` +
    `<epos-print xmlns="${NS}"><command>${toHex(payload.bytes)}</command></epos-print>` +
    `</s:Body></s:Envelope>`
  );
}

export function eposUrl(target: PrinterTarget): string {
  return `${printerOrigin(target)}/cgi-bin/epos/service.cgi?devid=${DEVICE_ID}&timeout=${TIMEOUT_PARAM_MS}`;
}

/** The printer answers `<response success="true" code="" status="..."/>`; a failure carries a code. */
export function parseEposResponse(xml: string): { ok: boolean; code: string } {
  const tag = /<response\b[^>]*>/i.exec(xml)?.[0] ?? "";
  const ok = /\bsuccess\s*=\s*["']true["']/i.test(tag);
  const code = /\bcode\s*=\s*["']([^"']*)["']/i.exec(tag)?.[1] ?? "";
  return { ok, code };
}

export function createEpsonDriver(fetchImpl?: FetchLike): PrintDriver {
  return {
    id: "epson_epos",
    async print(target: PrinterTarget, payload: PrintPayload, options?: PrintOptions) {
      const text = await postXml(eposUrl(target), buildEposXml(payload), target, options, fetchImpl);
      const result = parseEposResponse(text);
      if (!result.ok) throw new PrintDeliveryError("rejected", result.code || "The printer did not print.");
    },
  };
}
