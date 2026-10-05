import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SurveyInfo } from "@/lib/api/public";

import { FeedbackPage } from "./feedback-page";
import { renderPublic } from "./test-utils";

const mutate = vi.fn();
let survey: { data?: SurveyInfo; isPending: boolean; isError: boolean; error: unknown; refetch: () => void };

vi.mock("@/lib/api/public", () => ({
  usePublicSurvey: () => survey,
  useSubmitSurvey: () => ({ mutate, isPending: false, error: null }),
}));

const ready = (info: SurveyInfo) => {
  survey = { data: info, isPending: false, isError: false, error: null, refetch: () => {} };
};

describe("FeedbackPage (GST-05)", () => {
  beforeEach(() => {
    mutate.mockReset();
  });

  it("rates in one tap, with no comment needed", () => {
    ready({ place: "Demo Bistro", answered: false, rating: null });
    renderPublic(<FeedbackPage token="t" />);
    expect(screen.getByRole("heading", { name: "How was Demo Bistro?" })).toBeInTheDocument();
    expect(screen.getAllByRole("radio")).toHaveLength(5);
    fireEvent.click(screen.getByRole("radio", { name: "4 out of 5, Very good" }));
    expect(mutate).toHaveBeenCalledWith({ rating: 4 });
    expect(screen.queryByLabelText(/tell us more/i)).not.toBeInTheDocument();
  });

  it("after a rating offers an optional comment that keeps the rating", () => {
    ready({ place: "Demo Bistro", answered: true, rating: 2 });
    renderPublic(<FeedbackPage token="t" />);
    expect(screen.getByRole("heading", { name: "Thank you for your feedback" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "2 out of 5, Fair" })).toBeChecked();
    const send = screen.getByRole("button", { name: "Send comment" });
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/tell us more/i), { target: { value: "  Slow service " } });
    fireEvent.click(send);
    expect(mutate).toHaveBeenCalledWith({ rating: 2, comment: "Slow service" }, expect.anything());
  });

  it("offers a retry when the survey cannot be loaded", () => {
    survey = {
      data: undefined,
      isPending: false,
      isError: true,
      error: new Error("offline"),
      refetch: () => {},
    };
    renderPublic(<FeedbackPage token="t" />);
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("shows a loading skeleton while the survey loads", () => {
    survey = { data: undefined, isPending: true, isError: false, error: null, refetch: () => {} };
    renderPublic(<FeedbackPage token="t" />);
    expect(screen.getByRole("status", { name: "Loading…" })).toBeInTheDocument();
  });
});
