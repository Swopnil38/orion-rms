import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithSurface } from "@/components/host/test-utils";
import type { Printer, PrinterWithToken } from "@/lib/api/printing";

const TOKEN = "ob_ab12cd34_SUPER-SECRET-shown-once";

const printer = (over: Partial<Printer> = {}): Printer => ({
  id: "p1",
  name: "Front counter",
  kind: "receipt",
  width: 42,
  station_id: null,
  driver: "bridge",
  host: "",
  use_https: false,
  opens_drawer: false,
  is_active: true,
  token_prefix: "ab12cd34",
  last_seen_at: null,
  queued: 0,
  ...over,
});

let rows: Printer[] = [];
const saveMutate = vi.fn();
const rotateMutate = vi.fn();
const testMutate = vi.fn();

vi.mock("@/lib/api/printing", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/printing")>()),
  usePrinters: () => ({ isPending: false, isError: false, error: null, data: rows, refetch: vi.fn() }),
  useSavePrinter: () => ({ mutate: saveMutate, isPending: false, error: null }),
  useRotateToken: () => ({ mutate: rotateMutate, isPending: false, error: null }),
  useTestPrint: () => ({ mutate: testMutate, isPending: false, variables: undefined, error: null }),
}));
vi.mock("@/lib/api/settings", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/settings")>()),
  useKitchenStations: () => ({ data: [{ id: "s1", name: "Grill", is_expo: false }] }),
}));

import { PrinterSettings, isBridgeConnected } from "./printer-settings";

const MANAGER = ["print.use", "print.manage", "kitchen.view"];

describe("PrinterSettings (INT-04)", () => {
  beforeEach(() => {
    rows = [printer()];
    saveMutate.mockReset();
    rotateMutate.mockReset();
    testMutate.mockReset();
  });

  it("lists printers with bridge state and the drawer kick", () => {
    rows = [
      printer({ opens_drawer: true, last_seen_at: new Date().toISOString() }),
      printer({ id: "p2", name: "Pass", kind: "kitchen", is_active: false }),
    ];
    renderWithSurface(<PrinterSettings locationId="loc-1" />, MANAGER);
    const table = screen.getByRole("table", { name: "Printers" });
    expect(within(table).getByText("Connected")).toBeInTheDocument();
    expect(within(table).getByText(/Opens cash drawer/)).toBeInTheDocument();
    expect(within(table).getByText("Not connected yet")).toBeInTheDocument();
    expect(within(table).getByText("Off")).toBeInTheDocument();
  });

  it("shows an empty state and hides management without print.manage", () => {
    rows = [];
    renderWithSurface(<PrinterSettings locationId="loc-1" />, ["print.use"]);
    expect(screen.getByText("No printers yet")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New printer" })).toBeNull();
  });

  it("hides edit and token buttons without print.manage", () => {
    renderWithSurface(<PrinterSettings locationId="loc-1" />, ["print.use"]);
    expect(screen.getByRole("button", { name: "Print a test page on Front counter" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit Front counter" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Issue a new bridge token/ })).toBeNull();
  });

  it("creates a printer with the cash-drawer kick and shows the bridge token once", async () => {
    saveMutate.mockImplementation((_v, opts: { onSuccess: (p: PrinterWithToken) => void }) =>
      opts.onSuccess({ ...printer({ id: "p9", name: "Bar" }), bridge_token: TOKEN }),
    );
    renderWithSurface(<PrinterSettings locationId="loc-1" />, MANAGER);
    fireEvent.click(screen.getAllByRole("button", { name: "New printer" })[0]!);
    const sheet = screen.getByRole("dialog", { name: "New printer" });

    fireEvent.click(within(sheet).getByRole("button", { name: "Add printer" }));
    expect(within(sheet).getByText("Give the printer a name.")).toBeInTheDocument();
    expect(saveMutate).not.toHaveBeenCalled();

    fireEvent.change(within(sheet).getByLabelText("Name"), { target: { value: "Bar" } });
    fireEvent.click(within(sheet).getByRole("checkbox", { name: /Open the cash drawer/ }));
    fireEvent.click(within(sheet).getByRole("button", { name: "Add printer" }));

    expect(saveMutate.mock.calls[0]?.[0]).toEqual({
      create: {
        name: "Bar",
        kind: "receipt",
        width: 42,
        station_id: null,
        opens_drawer: true,
        driver: "bridge",
        host: "",
        use_https: false,
      },
    });
    const issued = await screen.findByRole("dialog", { name: "Bridge token for Bar" });
    expect(within(issued).getByLabelText("Bridge token")).toHaveValue(TOKEN);
    fireEvent.click(within(issued).getByRole("button", { name: "I have saved it" }));
    await waitFor(() => expect(screen.queryByDisplayValue(TOKEN)).toBeNull());
  });

  it("edits a printer: switch off and change the drawer kick, sending only a patch", () => {
    rows = [printer({ opens_drawer: true })];
    renderWithSurface(<PrinterSettings locationId="loc-1" />, MANAGER);
    fireEvent.click(screen.getByRole("button", { name: "Edit Front counter" }));
    const sheet = screen.getByRole("dialog", { name: "Front counter" });
    expect(within(sheet).getByLabelText("Type")).toBeDisabled();
    fireEvent.click(within(sheet).getByRole("checkbox", { name: /Open the cash drawer/ }));
    fireEvent.click(within(sheet).getByRole("checkbox", { name: /Printer is on/ }));
    fireEvent.click(within(sheet).getByRole("button", { name: "Save" }));
    expect(saveMutate.mock.calls[0]?.[0]).toEqual({
      id: "p1",
      patch: {
        name: "Front counter",
        width: 42,
        station_id: null,
        opens_drawer: false,
        driver: "bridge",
        host: "",
        use_https: false,
        is_active: false,
      },
    });
  });

  it("configures a browser-printed Epson: address required, sent with the driver", () => {
    renderWithSurface(<PrinterSettings locationId="loc-1" />, MANAGER);
    fireEvent.click(screen.getAllByRole("button", { name: "New printer" })[0]!);
    const sheet = screen.getByRole("dialog", { name: "New printer" });
    fireEvent.change(within(sheet).getByLabelText("Name"), { target: { value: "Bar" } });
    expect(within(sheet).queryByLabelText("Printer address")).toBeNull();
    fireEvent.change(within(sheet).getByLabelText("How it prints"), { target: { value: "epson_epos" } });
    fireEvent.click(within(sheet).getByRole("button", { name: "Add printer" }));
    expect(within(sheet).getByText(/Enter the printer's address/)).toBeInTheDocument();
    expect(saveMutate).not.toHaveBeenCalled();
    fireEvent.change(within(sheet).getByLabelText("Printer address"), { target: { value: " 192.168.1.50 " } });
    fireEvent.click(within(sheet).getByRole("button", { name: "Add printer" }));
    expect(saveMutate.mock.calls[0]?.[0]).toMatchObject({
      create: { driver: "epson_epos", host: "192.168.1.50", use_https: false },
    });
  });

  it("rotating a token asks first, then shows the new token once", async () => {
    rotateMutate.mockImplementation((_id, opts: { onSuccess: (p: PrinterWithToken) => void }) =>
      opts.onSuccess({ ...printer(), bridge_token: TOKEN }),
    );
    renderWithSurface(<PrinterSettings locationId="loc-1" />, MANAGER);
    fireEvent.click(screen.getByRole("button", { name: "Issue a new bridge token for Front counter" }));
    expect(rotateMutate).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Issue new token" }));
    expect(rotateMutate.mock.calls[0]?.[0]).toBe("p1");
    expect(await screen.findByDisplayValue(TOKEN)).toBeInTheDocument();
  });

  it("sends a test page", () => {
    renderWithSurface(<PrinterSettings locationId="loc-1" />, ["print.use"]);
    fireEvent.click(screen.getByRole("button", { name: "Print a test page on Front counter" }));
    expect(testMutate.mock.calls[0]?.[0]).toBe("p1");
  });
});

describe("isBridgeConnected", () => {
  const now = Date.parse("2026-10-05T12:00:00Z");
  it("is true when the bridge polled in the last two minutes", () => {
    expect(isBridgeConnected("2026-10-05T11:59:00Z", now)).toBe(true);
  });
  it("is false when stale or never seen", () => {
    expect(isBridgeConnected("2026-10-05T11:50:00Z", now)).toBe(false);
    expect(isBridgeConnected(null, now)).toBe(false);
  });
});
