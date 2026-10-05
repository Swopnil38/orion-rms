import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithSurface } from "@/components/host/test-utils";
import type { PartnerConnection } from "@/lib/api/partners";

import { ReservePanel } from "./reserve-panel";

const connection: PartnerConnection = {
  id: "c1",
  provider: "google_reserve",
  store_id: "demo-google",
  enabled: true,
  auto_accept: false,
  options: { slot_minutes: 30, service_start: "17:00", service_end: "22:00" },
  has_credentials: true,
  webhook_path: "/api/v1/partners/google-reserve/demo-google/",
  last_menu_sync_at: null,
  last_feed_at: null,
};

let connections: PartnerConnection[] = [];
const updateMutate = vi.fn();

vi.mock("@/lib/api/partners", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/partners")>()),
  usePartnerConnections: () => ({ isPending: false, isError: false, error: null, data: connections, refetch: vi.fn() }),
  useUpdatePartnerConnection: () => ({ mutateAsync: updateMutate, isPending: false, error: null }),
  useCreatePartnerConnection: () => ({ mutate: vi.fn(), isPending: false, error: null }),
  useGoogleBookings: () => ({ isPending: false, isError: false, error: null, data: [], refetch: vi.fn() }),
}));

describe("ReservePanel", () => {
  beforeEach(() => {
    connections = [connection];
    updateMutate.mockReset();
    updateMutate.mockResolvedValue({});
  });

  it("shows saved options merged over defaults, and never a stored secret", () => {
    renderWithSurface(<ReservePanel locationId="loc-1" />, ["partners.view", "partners.manage"]);
    expect(screen.getByLabelText("Minutes between times")).toHaveValue(30);
    expect(screen.getByLabelText("Largest party")).toHaveValue(8);
    expect(screen.getByLabelText("Service starts at")).toHaveValue("17:00");
    expect(screen.getByText("10 times offered each day.")).toBeInTheDocument();
    expect(screen.queryByText(/secret/i, { selector: "input" })).not.toBeInTheDocument();
  });

  it("explains an invalid value instead of saving it", () => {
    renderWithSurface(<ReservePanel locationId="loc-1" />, ["partners.view", "partners.manage"]);
    fireEvent.change(screen.getByLabelText("Minutes between times"), { target: { value: "7" } });
    expect(screen.getByText("Use a multiple of 5, up to 240.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(updateMutate).not.toHaveBeenCalled();
  });

  it("requires service to end after it starts", () => {
    renderWithSurface(<ReservePanel locationId="loc-1" />, ["partners.view", "partners.manage"]);
    fireEvent.change(screen.getByLabelText("Service ends at"), { target: { value: "16:00" } });
    expect(screen.getByText("The day must end after it starts.")).toBeInTheDocument();
  });

  it("saves the options as numbers", () => {
    renderWithSurface(<ReservePanel locationId="loc-1" />, ["partners.view", "partners.manage"]);
    fireEvent.change(screen.getByLabelText("Largest party"), { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(updateMutate).toHaveBeenCalledTimes(1);
    expect(updateMutate.mock.calls[0]![0]).toEqual({
      id: "c1",
      body: {
        options: {
          slot_minutes: 30,
          service_start: "17:00",
          service_end: "22:00",
          max_party_size: 12,
          lead_minutes: 60,
          horizon_days: 30,
        },
      },
    });
  });

  it("is read-only without partners.manage", () => {
    renderWithSurface(<ReservePanel locationId="loc-1" />, ["partners.view"]);
    expect(screen.getByLabelText("Largest party")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save settings" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit connection" })).not.toBeInTheDocument();
  });

  it("offers to connect when there is no Google connection", () => {
    connections = [];
    renderWithSurface(<ReservePanel locationId="loc-1" />, ["partners.view", "partners.manage"]);
    const empty = screen.getByRole("heading", { name: "Not connected" }).parentElement!;
    fireEvent.click(within(empty).getByRole("button", { name: "Connect" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });
});
