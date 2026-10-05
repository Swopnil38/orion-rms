import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/client";

import { renderPublic } from "./test-utils";
import { UnsubscribePage } from "./unsubscribe-page";

const mutate = vi.fn();
let info: { data?: { channel: string }; isPending: boolean; isError: boolean; error: unknown; refetch: () => void };
let action: { isSuccess: boolean; isPending: boolean; isError: boolean; error: unknown };

vi.mock("@/lib/api/public", () => ({
  usePublicUnsubscribe: () => info,
  useUnsubscribe: () => ({ mutate, ...action }),
}));

describe("UnsubscribePage (GST-05)", () => {
  beforeEach(() => {
    mutate.mockReset();
    info = { data: { channel: "email" }, isPending: false, isError: false, error: null, refetch: () => {} };
    action = { isSuccess: false, isPending: false, isError: false, error: null };
  });

  it("only describes what will be switched off until the guest presses the button", () => {
    renderPublic(<UnsubscribePage token="t" />);
    expect(screen.getByText(/Stop marketing emails from this restaurant/)).toBeInTheDocument();
    expect(mutate).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Unsubscribe from marketing emails" }));
    expect(mutate).toHaveBeenCalledTimes(1);
  });

  it("names the text channel for an SMS link", () => {
    info = { ...info, data: { channel: "sms" } };
    renderPublic(<UnsubscribePage token="t" />);
    expect(screen.getByRole("button", { name: "Unsubscribe from marketing texts" })).toBeInTheDocument();
  });

  it("confirms once done", () => {
    action = { ...action, isSuccess: true };
    renderPublic(<UnsubscribePage token="t" />);
    expect(screen.getByRole("heading", { name: "You are unsubscribed" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("no longer get marketing emails");
  });

  it("shows the server's words if it fails", () => {
    action = { ...action, isError: true, error: new ApiError(429, { message: "Too many tries. Wait a minute." }) };
    renderPublic(<UnsubscribePage token="t" />);
    expect(screen.getByRole("alert")).toHaveTextContent("Too many tries. Wait a minute.");
  });

  it("says plainly when the link is not valid", () => {
    info = {
      data: undefined,
      isPending: false,
      isError: true,
      error: new ApiError(404, { code: "not_found", message: "Not found." }),
      refetch: () => {},
    };
    renderPublic(<UnsubscribePage token="bad" />);
    expect(screen.getByRole("heading", { name: "This link no longer works" })).toBeInTheDocument();
  });
});
