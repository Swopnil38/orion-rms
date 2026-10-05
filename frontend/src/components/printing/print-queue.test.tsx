import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithSurface } from "@/components/host/test-utils";
import type { PrintJob } from "@/lib/api/printing";

const job = (over: Partial<PrintJob> = {}): PrintJob => ({
  id: "j1",
  printer_id: "p1",
  printer_name: "Front counter",
  driver: "bridge",
  kind: "receipt",
  status: "done",
  title: "Receipt, check 12",
  attempts: 1,
  last_error: "",
  created_at: "2026-10-05T10:00:00Z",
  printed_at: "2026-10-05T10:00:03Z",
  ...over,
});

let rows: PrintJob[] = [];
const retryMutate = vi.fn();
let lastStatus: string | undefined;

vi.mock("@/lib/api/printing", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/printing")>()),
  usePrintJobs: (_loc: string, status: string) => {
    lastStatus = status;
    return { isPending: false, isError: false, isFetching: false, error: null, data: rows, refetch: vi.fn() };
  },
  useRetryJob: () => ({ mutate: retryMutate, isPending: false, variables: undefined }),
}));

import { PrintQueue, canRetryJob } from "./print-queue";

describe("PrintQueue (INT-04)", () => {
  beforeEach(() => {
    rows = [
      job(),
      job({
        id: "j2",
        status: "dead",
        title: "Chit, table 4",
        kind: "chit",
        attempts: 5,
        last_error: "connection refused",
      }),
      job({ id: "j3", status: "queued", printed_at: null }),
    ];
    retryMutate.mockReset();
    lastStatus = undefined;
  });

  it("shows each job's status, attempts and last error", () => {
    renderWithSurface(<PrintQueue locationId="loc-1" />, ["print.use"]);
    const table = screen.getByRole("table", { name: "Print queue" });
    expect(within(table).getByText("Printed")).toBeInTheDocument();
    expect(within(table).getByText("Failed")).toBeInTheDocument();
    expect(within(table).getByText("Waiting")).toBeInTheDocument();
    expect(within(table).getByText("connection refused")).toBeInTheDocument();
  });

  it("offers retry on a dead job only, and only to print.manage", () => {
    const { unmount } = renderWithSurface(<PrintQueue locationId="loc-1" />, ["print.use"]);
    expect(screen.queryByRole("button", { name: /^Retry/ })).toBeNull();
    unmount();
    renderWithSurface(<PrintQueue locationId="loc-1" />, ["print.use", "print.manage"]);
    expect(screen.getAllByRole("button", { name: /^Retry/ })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Retry Chit, table 4" }));
    expect(retryMutate.mock.calls[0]?.[0]).toBe("j2");
  });

  it("filters by status", () => {
    renderWithSurface(<PrintQueue locationId="loc-1" />, ["print.use"]);
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "dead" } });
    expect(lastStatus).toBe("dead");
  });

  it("shows an empty state", () => {
    rows = [];
    renderWithSurface(<PrintQueue locationId="loc-1" />, ["print.use"]);
    expect(screen.getByText("Nothing in the queue")).toBeInTheDocument();
  });
});

describe("canRetryJob", () => {
  it("allows only managers, only for dead jobs", () => {
    expect(canRetryJob("dead", true)).toBe(true);
    expect(canRetryJob("dead", false)).toBe(false);
    for (const s of ["queued", "claimed", "done"] as const) expect(canRetryJob(s, true)).toBe(false);
  });
});
