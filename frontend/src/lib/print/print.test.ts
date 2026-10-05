import { afterEach, describe, expect, it, vi } from "vitest";

import { toBase64 } from "./bytes";
import { asBrowserJob, deliverJob, type BrowserJob, type DeliveryApi } from "./deliver";
import { selectDriver, setDriverOverrides } from "./drivers";
import { buildEposXml, createEpsonDriver, eposUrl, parseEposResponse } from "./epson";
import { FakePrintDriver } from "./fake";
import { isMixedContent } from "./http";
import { buildWebPrntXml, createStarDriver, parseWebPrntResponse, webPrntUrl } from "./star";
import { PrintDeliveryError, type FetchLike } from "./types";

// ESC @ (init), "Hi", LF, GS V 0 (cut): the shape of a server-rendered job.
const BYTES = new Uint8Array([0x1b, 0x40, 0x48, 0x69, 0x0a, 0x1d, 0x56, 0x00]);
const LAN = { host: "192.168.1.50", useHttps: false };

function reply(body: string, status = 200): FetchLike {
  return vi.fn(async () => ({ ok: status < 400, status, text: async () => body }));
}

afterEach(() => {
  setDriverOverrides({});
  vi.restoreAllMocks();
});

describe("payload building (INT-04)", () => {
  it("wraps the ESC/POS bytes as one hex command in an ePOS-Print envelope", () => {
    const xml = buildEposXml({ bytes: BYTES });
    expect(xml).toContain('<epos-print xmlns="http://www.epson-pos.com/schemas/2011/03/epos-print">');
    expect(xml).toContain("<command>1b404869" + "0a1d5600</command>");
    expect(xml.startsWith("<s:Envelope")).toBe(true);
  });

  it("addresses the Epson service endpoint on the printer's host and scheme", () => {
    expect(eposUrl(LAN)).toBe("http://192.168.1.50/cgi-bin/epos/service.cgi?devid=local_printer&timeout=10000");
    expect(eposUrl({ host: "printer.lan:8043", useHttps: true })).toMatch(/^https:\/\/printer\.lan:8043\/cgi-bin/);
  });

  it("wraps the bytes as base64 raw data for Star WebPRNT", () => {
    expect(buildWebPrntXml({ bytes: BYTES })).toContain(`>${toBase64(BYTES)}</RawData>`);
    expect(webPrntUrl(LAN)).toBe("http://192.168.1.50/StarWebPRNT/SendMessage");
  });

  it("reads the printers' answers", () => {
    expect(parseEposResponse('<response success="true" code="" status="123"/>')).toEqual({ ok: true, code: "" });
    expect(parseEposResponse('<response success="false" code="EPTR_COVER_OPEN"/>')).toEqual({
      ok: false,
      code: "EPTR_COVER_OPEN",
    });
    expect(parseEposResponse("<html>not a printer</html>").ok).toBe(false);
    expect(parseWebPrntResponse("<StarWebPrint><Response><Result>OK</Result></Response></StarWebPrint>").ok).toBe(true);
    expect(parseWebPrntResponse("<Result>ERROR</Result>")).toEqual({ ok: false, code: "ERROR" });
  });
});

describe("drivers over a fake network (INT-04)", () => {
  it("Epson posts the XML to the printer and succeeds on success=true", async () => {
    const fetchImpl = reply('<response success="true" code=""/>');
    await createEpsonDriver(fetchImpl).print(LAN, { bytes: BYTES });
    const [url, init] = (fetchImpl as ReturnType<typeof vi.fn>).mock.calls[0] as [string, RequestInit];
    expect(url).toBe(eposUrl(LAN));
    expect(init.method).toBe("POST");
    expect(init.body).toBe(buildEposXml({ bytes: BYTES }));
    expect(init.credentials).toBe("omit");
  });

  it("a printer that answers but does not print is rejected with its code", async () => {
    const fetchImpl = reply('<response success="false" code="EPTR_COVER_OPEN"/>');
    await expect(createEpsonDriver(fetchImpl).print(LAN, { bytes: BYTES })).rejects.toMatchObject({
      reason: "rejected",
      message: "EPTR_COVER_OPEN",
    });
    await expect(createStarDriver(reply("", 500)).print(LAN, { bytes: BYTES })).rejects.toMatchObject({
      reason: "rejected",
    });
  });

  it("Star succeeds on Result OK", async () => {
    await createStarDriver(reply("<Result>OK</Result>")).print(LAN, { bytes: BYTES });
  });

  it("network failures (CORS, refused, DNS) become 'unreachable'", async () => {
    const fetchImpl: FetchLike = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    });
    await expect(createEpsonDriver(fetchImpl).print(LAN, { bytes: BYTES })).rejects.toMatchObject({
      reason: "unreachable",
    });
  });

  it("a printer that never answers times out", async () => {
    const fetchImpl: FetchLike = (_url, init) =>
      new Promise((_resolve, reject) => {
        init.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
      });
    await expect(createEpsonDriver(fetchImpl).print(LAN, { bytes: BYTES }, { timeoutMs: 5 })).rejects.toMatchObject({
      reason: "timeout",
    });
  });

  it("an https page never tries a plain-http printer (mixed content), without any request", async () => {
    vi.stubGlobal("location", { protocol: "https:" });
    const fetchImpl = reply("");
    try {
      await expect(createEpsonDriver(fetchImpl).print(LAN, { bytes: BYTES })).rejects.toMatchObject({
        reason: "mixed_content",
      });
      expect(fetchImpl).not.toHaveBeenCalled();
      expect(isMixedContent({ host: "localhost:8080", useHttps: false })).toBe(false);
      expect(isMixedContent({ host: "192.168.1.50", useHttps: true })).toBe(false);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("fails fast when the device is offline", async () => {
    vi.spyOn(window.navigator, "onLine", "get").mockReturnValue(false);
    const fetchImpl = reply("");
    await expect(createEpsonDriver(fetchImpl).print(LAN, { bytes: BYTES })).rejects.toMatchObject({
      reason: "offline",
    });
    expect(fetchImpl).not.toHaveBeenCalled();
  });
});

describe("driver selection by printer config (INT-04)", () => {
  it("maps the configured driver to its implementation; bridge and unknown values get none", () => {
    expect(selectDriver("epson_epos")?.id).toBe("epson_epos");
    expect(selectDriver("star_webprnt")?.id).toBe("star_webprnt");
    expect(selectDriver("bridge")).toBeNull();
    expect(selectDriver("some_future_driver")).toBeNull();
  });

  it("tests can swap in the fake driver", () => {
    const fake = new FakePrintDriver("star_webprnt");
    setDriverOverrides({ star_webprnt: fake });
    expect(selectDriver("star_webprnt")).toBe(fake);
  });

  it("only a job whose printer has a known browser driver is delivered from the browser", () => {
    expect(asBrowserJob({ id: "j1", driver: "epson_epos" })).toEqual({ id: "j1", driver: "epson_epos" });
    expect(asBrowserJob({ id: "j1", driver: "bridge" })).toBeNull();
    expect(asBrowserJob({})).toBeNull();
    expect(asBrowserJob(undefined)).toBeNull();
  });
});

describe("delivery with fallback to the bridge queue (INT-04)", () => {
  const job = { id: "job-1", driver: "epson_epos" };
  const claimed: BrowserJob = {
    id: "job-1",
    driver: "epson_epos",
    host: "192.168.1.50",
    use_https: false,
    escpos_b64: toBase64(BYTES),
  };

  function fakeApi(overrides: Partial<DeliveryApi> = {}) {
    const api = {
      claim: vi.fn(async () => claimed),
      report: vi.fn(async () => undefined),
      ...overrides,
    };
    return api satisfies DeliveryApi;
  }

  it("prints from the browser and reports success", async () => {
    const fake = new FakePrintDriver();
    const api = fakeApi();
    expect(await deliverJob(job, api, () => fake)).toEqual({ via: "browser" });
    expect(fake.printed).toHaveLength(1);
    expect(Array.from(fake.printed[0]?.bytes ?? [])).toEqual(Array.from(BYTES));
    expect(fake.printed[0]?.target).toEqual({ host: "192.168.1.50", useHttps: false });
    expect(api.report).toHaveBeenCalledWith("job-1", { ok: true });
  });

  it.each(["mixed_content", "unreachable", "offline", "timeout", "rejected"] as const)(
    "falls back to the bridge and says why when the browser fails with %s",
    async (reason) => {
      const fake = new FakePrintDriver();
      fake.failWith(reason);
      const api = fakeApi();
      expect(await deliverJob(job, api, () => fake)).toEqual({ via: "bridge", reason });
      expect(api.report).toHaveBeenCalledWith("job-1", { ok: false, error: expect.stringContaining(reason) });
      expect(fake.printed).toHaveLength(0);
    },
  );

  it("a bridge printer is left to the bridge: nothing is claimed", async () => {
    const api = fakeApi();
    expect(await deliverJob({ id: "j", driver: "bridge" }, api)).toEqual({ via: "bridge", reason: "not_browser" });
    expect(api.claim).not.toHaveBeenCalled();
  });

  it("a claim that fails (offline, already leased) leaves the job to the bridge and never prints", async () => {
    const fake = new FakePrintDriver();
    const api = fakeApi({ claim: vi.fn(async () => Promise.reject(new TypeError("offline"))) });
    expect(await deliverJob(job, api, () => fake)).toEqual({ via: "bridge", reason: "claim_failed" });
    expect(fake.printed).toHaveLength(0);
    expect(api.report).not.toHaveBeenCalled();
  });

  it("a lost report never turns a printed job into an error", async () => {
    const fake = new FakePrintDriver();
    const api = fakeApi({ report: vi.fn(async () => Promise.reject(new TypeError("offline"))) });
    expect(await deliverJob(job, api, () => fake)).toEqual({ via: "browser" });
  });

  it("an unexpected driver error is treated as unreachable", async () => {
    const broken = {
      id: "epson_epos" as const,
      print: async () => {
        throw new Error("boom");
      },
    };
    expect(await deliverJob(job, fakeApi(), () => broken)).toEqual({ via: "bridge", reason: "unreachable" });
    expect(new PrintDeliveryError("timeout").reason).toBe("timeout");
  });
});
