import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithSurface } from "@/components/host/test-utils";
import type { ApiKey, ApiKeyCreated } from "@/lib/api/integrations";

import { ApiKeysPanel } from "./api-keys-panel";

const PLAINTEXT = "ok_ab12cd34_SUPER-SECRET-VALUE-shown-once";

const keyRow = (over: Partial<ApiKey> = {}): ApiKey => ({
  id: "k1",
  name: "Reporting",
  prefix: "ab12cd34",
  scopes: ["sales:read"],
  rate_limit_per_minute: 60,
  expires_at: null,
  last_used_at: null,
  revoked_at: null,
  created_at: "2026-10-01T10:00:00Z",
  ...over,
});

let rows: ApiKey[] = [];
const createMutate = vi.fn();
const revokeMutate = vi.fn();

vi.mock("@/lib/api/integrations", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/integrations")>()),
  useApiKeys: () => ({
    isPending: false,
    isError: false,
    error: null,
    data: rows,
    refetch: vi.fn(),
  }),
  useCreateApiKey: () => ({ mutate: createMutate, isPending: false, error: null }),
  useRevokeApiKey: () => ({ mutate: revokeMutate, isPending: false, error: null }),
}));

describe("ApiKeysPanel", () => {
  beforeEach(() => {
    rows = [keyRow()];
    createMutate.mockReset();
    revokeMutate.mockReset();
  });

  it("lists keys by prefix only, never a plaintext", () => {
    renderWithSurface(<ApiKeysPanel locationId="loc-1" />, ["api.manage"]);
    const row = screen.getByRole("row", { name: /Reporting/ });
    expect(within(row).getByText(/ok_ab12cd34_/)).toBeInTheDocument();
    expect(within(row).getByText("Sales totals")).toBeInTheDocument();
    expect(screen.queryByText(PLAINTEXT)).not.toBeInTheDocument();
  });

  it("shows an empty state with the create action", () => {
    rows = [];
    renderWithSurface(<ApiKeysPanel locationId="loc-1" />, ["api.manage"]);
    expect(screen.getByRole("heading", { name: "No API keys yet" })).toBeInTheDocument();
  });

  it("validates before calling the server", () => {
    renderWithSurface(<ApiKeysPanel locationId="loc-1" />, ["api.manage"]);
    fireEvent.click(screen.getAllByRole("button", { name: "New API key" })[0]!);
    const sheet = screen.getByRole("dialog");
    fireEvent.click(within(sheet).getByRole("button", { name: "Create key" }));
    expect(within(sheet).getByText("Enter a name.")).toBeInTheDocument();
    expect(within(sheet).getByText("Pick at least one thing the key may read.")).toBeInTheDocument();
    expect(createMutate).not.toHaveBeenCalled();
  });

  it("shows the new key once, in a dialog that Escape cannot dismiss, then drops it", async () => {
    createMutate.mockImplementation((_body: unknown, opts: { onSuccess: (k: ApiKeyCreated) => void }) =>
      opts.onSuccess({ ...keyRow({ id: "k2", name: "Website" }), key: PLAINTEXT }),
    );
    renderWithSurface(<ApiKeysPanel locationId="loc-1" />, ["api.manage"]);
    fireEvent.click(screen.getAllByRole("button", { name: "New API key" })[0]!);
    const sheet = screen.getByRole("dialog");
    fireEvent.change(within(sheet).getByLabelText("Name"), { target: { value: "Website" } });
    fireEvent.click(within(sheet).getByRole("checkbox", { name: "Menu" }));
    fireEvent.click(within(sheet).getByRole("button", { name: "Create key" }));

    expect(createMutate).toHaveBeenCalledTimes(1);
    expect(createMutate.mock.calls[0]![0]).toMatchObject({
      name: "Website",
      scopes: ["menu:read"],
      rate_limit_per_minute: 60,
      expires_at: null,
    });

    const issued = await screen.findByRole("dialog", { name: "Your new API key" });
    expect(within(issued).getByLabelText("API key")).toHaveValue(PLAINTEXT);
    expect(within(issued).getByText(/only time it is shown/)).toBeInTheDocument();

    fireEvent.keyDown(issued, { key: "Escape" });
    expect(screen.getByRole("dialog", { name: "Your new API key" })).toBeInTheDocument();

    fireEvent.click(within(issued).getByRole("button", { name: "I have saved it" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Your new API key" })).not.toBeInTheDocument());
    expect(screen.queryByDisplayValue(PLAINTEXT)).not.toBeInTheDocument();
    expect(document.body.textContent).not.toContain(PLAINTEXT);
  });

  it("asks before revoking and offers no revoke for a revoked key", () => {
    rows = [keyRow(), keyRow({ id: "k3", name: "Old key", revoked_at: "2026-10-02T00:00:00Z" })];
    renderWithSurface(<ApiKeysPanel locationId="loc-1" />, ["api.manage"]);
    const oldRow = screen.getByRole("row", { name: /Old key/ });
    expect(within(oldRow).getByText("Revoked")).toBeInTheDocument();
    expect(within(oldRow).queryByRole("button")).not.toBeInTheDocument();

    fireEvent.click(within(screen.getByRole("row", { name: /Reporting/ })).getByRole("button", { name: /Revoke/ }));
    const confirm = screen.getByRole("dialog", { name: "Revoke Reporting?" });
    expect(revokeMutate).not.toHaveBeenCalled();
    fireEvent.click(within(confirm).getByRole("button", { name: "Revoke" }));
    expect(revokeMutate).toHaveBeenCalledWith("k1", expect.anything());
  });
});
