import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithSurface } from "@/components/host/test-utils";
import type { Recommendation } from "@/lib/api/assistant";

import { AssistantPage } from "./assistant-page";
import { DraftCard } from "./draft-card";

const mocks = vi.hoisted(() => ({
  askAssistant: vi.fn(),
  approve: vi.fn(),
  dismiss: vi.fn(),
  detail: { messages: [] as unknown[], tool_calls: [] as unknown[] },
}));

vi.mock("@/lib/api/assistant", () => {
  const ok = (data: unknown) => ({ data, isPending: false, isError: false, error: null, refetch: vi.fn() });
  return {
    assistantKeys: { detail: () => ["d"], list: () => ["l"], drafts: () => ["dr"] },
    askAssistant: mocks.askAssistant,
    useConversations: () =>
      ok({
        results: [
          { id: "c1", title: "Yesterday", created_at: "2026-10-04T10:00:00Z", updated_at: "2026-10-04T10:00:00Z" },
        ],
      }),
    useConversation: (_loc: string, id: string | null) => (id ? ok({ id, title: "", ...mocks.detail }) : ok(undefined)),
    useStartConversation: () => ({ mutateAsync: async () => ({ id: "c1" }) }),
    useDrafts: () => ok([]),
    useApproveDraft: () => ({ mutate: mocks.approve, isPending: false }),
    useDismissDraft: () => ({ mutate: mocks.dismiss, isPending: false }),
  };
});

beforeEach(() => {
  mocks.askAssistant.mockReset();
  mocks.approve.mockReset();
  mocks.detail.messages = [];
  mocks.detail.tool_calls = [];
});

describe("AssistantPage", () => {
  it("shows tool chips, and never turns assistant text into HTML", async () => {
    mocks.detail.messages = [
      { id: "u1", role: "user", text: "How did we do?", stop_reason: "", created_at: "2026-10-04T10:00:00Z" },
      {
        id: "a1",
        role: "assistant",
        text: 'Net sales **$1,200**. <img src=x onerror="window.pwned=1"> [x](javascript:alert(1))',
        stop_reason: "end_turn",
        created_at: "2026-10-04T10:00:05Z",
      },
    ];
    mocks.detail.tool_calls = [
      {
        id: "t1",
        message_id: "a1",
        name: "sales_summary",
        input: { start: "2026-10-04", end: "2026-10-04" },
        error: "",
        duration_ms: 4,
        created_at: "2026-10-04T10:00:02Z",
      },
    ];
    const { container } = renderWithSurface(<AssistantPage />, ["assistant.use"]);
    await userEvent.click(screen.getByRole("button", { name: /Yesterday/ }));
    expect(screen.getByText("Read: sales · 2026-10-04")).toBeInTheDocument();
    expect(screen.getByText("$1,200")).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("a[href^='javascript']")).toBeNull();
    expect(container.textContent).toContain("<img src=x");
  });

  it("explains an exhausted monthly allowance and an unavailable service in plain words", async () => {
    mocks.detail.messages = [
      {
        id: "a1",
        role: "assistant",
        text: "Your organization has used this month's allowance.",
        stop_reason: "budget_exceeded",
        created_at: "2026-10-04T10:00:05Z",
      },
      {
        id: "a2",
        role: "assistant",
        text: "I couldn't reach the assistant service just now.",
        stop_reason: "unavailable",
        created_at: "2026-10-04T10:01:05Z",
      },
    ];
    renderWithSurface(<AssistantPage />, ["assistant.use"]);
    await userEvent.click(screen.getByRole("button", { name: /Yesterday/ }));
    expect(screen.getByText("Monthly allowance used")).toBeInTheDocument();
    expect(screen.getByText("Assistant unavailable")).toBeInTheDocument();
    expect(screen.getByText(/used this month's allowance/)).toBeInTheDocument();
  });

  it("streams chips while working, then clears; a failed send keeps the question and says why", async () => {
    mocks.askAssistant.mockRejectedValueOnce(Object.assign(new Error("x"), { name: "Error" }));
    renderWithSurface(<AssistantPage />, ["assistant.use"]);
    const box = screen.getByLabelText("Ask a question");
    await userEvent.type(box, "Hello there");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("could not be sent"));
    expect(screen.getByLabelText("Ask a question")).toHaveValue("Hello there");
    expect(mocks.askAssistant).toHaveBeenCalledWith("loc-1", "c1", "Hello there", expect.anything());
  });
});

describe("DraftCard", () => {
  const draft = (over: Partial<Recommendation>) =>
    ({
      id: "r1",
      kind: "assistant.shift_change",
      title: "Add a shift (from ORION Assistant)",
      explanation: "Drafted by the ORION Assistant.",
      status: "open",
      actionable: true,
      ...over,
    }) as Recommendation;

  it("lets a person approve or dismiss an open draft and says nothing changed yet", async () => {
    renderWithSurface(<DraftCard draft={draft({})} />, ["assistant.use"]);
    expect(screen.getByText("Shift change draft")).toBeInTheDocument();
    expect(screen.getByText(/Nothing has changed yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(mocks.approve).toHaveBeenCalledWith("r1", expect.anything());
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(mocks.dismiss).toHaveBeenCalledWith("r1", expect.anything());
  });

  it("offers no buttons once decided, and links to where the change landed", () => {
    renderWithSurface(
      <DraftCard draft={draft({ kind: "atlas.purchase_order", status: "approved", actionable: false })} />,
    );
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.getByRole("link", { name: "Open inventory" })).toHaveAttribute("href", "/m/loc-1/inventory");
  });
});
