import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithSurface } from "@/components/host/test-utils";
import { ApiError } from "@/lib/api/client";
import { useToastStore } from "@/components/ui/toast";

const sendJson = vi.fn();
vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  return { ...actual, sendJson: (...args: unknown[]) => sendJson(...args) };
});

const deliveryApi = { claim: vi.fn(), report: vi.fn() };
vi.mock("@/lib/api/printing", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/printing")>();
  return { ...actual, browserDeliveryApi: () => deliveryApi };
});

import { useOutboxStore } from "@/lib/offline/outbox";
import { FakePrintDriver, setDriverOverrides } from "@/lib/print";

import { PrintButton } from "./print-button";

const CHECK = "11111111-1111-4111-8111-111111111111";

function renderButton(permissions: string[] = ["print.use"]) {
  return renderWithSurface(
    <PrintButton locationId="loc-1" kind="receipt" documentId={CHECK} queueLabel="Print receipt for check 12" />,
    permissions,
  );
}

describe("PrintButton (POS-07, INT-04)", () => {
  beforeEach(() => {
    sendJson.mockReset();
    localStorage.clear();
    useOutboxStore.setState({ entries: [], syncing: false });
    useToastStore.setState({ toasts: [] });
    deliveryApi.claim.mockReset();
    deliveryApi.report.mockReset().mockResolvedValue(undefined);
  });
  afterEach(() => {
    setDriverOverrides({});
    vi.restoreAllMocks();
  });

  it("is hidden without print.use", () => {
    renderButton(["orders.view"]);
    expect(screen.queryByRole("button", { name: "Print receipt" })).toBeNull();
  });

  it("queues one request with an Idempotency-Key and shows it was sent", async () => {
    sendJson.mockResolvedValue({});
    renderButton();
    fireEvent.click(screen.getByRole("button", { name: "Print receipt" }));
    await waitFor(() => expect(screen.getByText("Sent to the printer.")).toBeInTheDocument());
    expect(sendJson).toHaveBeenCalledTimes(1);
    const [method, url, body, key] = sendJson.mock.calls[0] as [string, string, unknown, string];
    expect(method).toBe("POST");
    expect(url).toBe("/api/v1/locations/loc-1/print/receipts");
    expect(body).toEqual({ check_id: CHECK });
    expect(key).toMatch(/\S{8,}/);
    expect(useOutboxStore.getState().entries).toEqual([]);
  });

  it("a deliberate reprint is a new request with a new key", async () => {
    sendJson.mockResolvedValue({});
    renderButton();
    fireEvent.click(screen.getByRole("button", { name: "Print receipt" }));
    await waitFor(() => expect(screen.getByText("Sent to the printer.")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Print receipt" }));
    await waitFor(() => expect(sendJson).toHaveBeenCalledTimes(2));
    expect(sendJson.mock.calls[0]?.[3]).not.toBe(sendJson.mock.calls[1]?.[3]);
  });

  it("shows the server's reason when refused and lets the cashier retry or cancel", async () => {
    sendJson.mockRejectedValueOnce(
      new ApiError(422, { code: "no_printer", message: "No printer is set up for this." }),
    );
    renderButton();
    fireEvent.click(screen.getByRole("button", { name: "Print receipt" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No printer is set up for this.");
    expect(screen.getByRole("button", { name: "Print receipt" })).toBeDisabled();

    sendJson.mockResolvedValue({});
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.getByText("Sent to the printer.")).toBeInTheDocument());
    // The retry reuses the entry's key: the server prints once.
    expect(sendJson.mock.calls[0]?.[3]).toBe(sendJson.mock.calls[1]?.[3]);
  });

  it("keeps the request queued while offline and says so", async () => {
    vi.spyOn(window.navigator, "onLine", "get").mockReturnValue(false);
    sendJson.mockRejectedValue(new TypeError("Failed to fetch"));
    renderButton();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Print receipt" }));
    });
    expect(
      await screen.findByText(/No connection\. It will print when the tablet is back online\./),
    ).toBeInTheDocument();
    expect(useOutboxStore.getState().entries).toHaveLength(1);
    expect(useOutboxStore.getState().entries[0]?.independent).toBe(true);
  });

  describe("printer with a browser driver (INT-04)", () => {
    const JOB = { id: "job-1", driver: "epson_epos", status: "queued" };
    const CLAIM = { id: "job-1", driver: "epson_epos", host: "192.168.1.50", use_https: false, escpos_b64: "G0A=" };

    it("prints from the tablet, reports success, and never goes through the bridge", async () => {
      const fake = new FakePrintDriver("epson_epos");
      setDriverOverrides({ epson_epos: fake });
      sendJson.mockResolvedValue(JOB);
      deliveryApi.claim.mockResolvedValue(CLAIM);
      renderButton();
      fireEvent.click(screen.getByRole("button", { name: "Print receipt" }));
      await waitFor(() => expect(deliveryApi.report).toHaveBeenCalledWith("job-1", { ok: true }));
      expect(fake.printed).toHaveLength(1);
      expect(sendJson).toHaveBeenCalledTimes(1); // still exactly one idempotent queue request
      await waitFor(() => expect(useToastStore.getState().toasts[0]?.title).toBe("Receipt sent to the printer"));
    });

    it("falls back to the bridge queue when the tablet cannot reach the printer", async () => {
      const fake = new FakePrintDriver("epson_epos");
      fake.failWith("mixed_content");
      setDriverOverrides({ epson_epos: fake });
      sendJson.mockResolvedValue(JOB);
      deliveryApi.claim.mockResolvedValue(CLAIM);
      renderButton();
      fireEvent.click(screen.getByRole("button", { name: "Print receipt" }));
      await waitFor(() =>
        expect(deliveryApi.report).toHaveBeenCalledWith("job-1", {
          ok: false,
          error: expect.stringContaining("mixed_content"),
        }),
      );
      await waitFor(() => expect(useToastStore.getState().toasts[0]?.title).toMatch(/queued for the print bridge/));
      expect(useOutboxStore.getState().entries).toEqual([]);
    });

    it("a bridge printer never touches the browser driver", async () => {
      sendJson.mockResolvedValue({ id: "job-2", driver: "bridge", status: "queued" });
      renderButton();
      fireEvent.click(screen.getByRole("button", { name: "Print receipt" }));
      await waitFor(() => expect(screen.getByText("Sent to the printer.")).toBeInTheDocument());
      expect(deliveryApi.claim).not.toHaveBeenCalled();
    });
  });
});
