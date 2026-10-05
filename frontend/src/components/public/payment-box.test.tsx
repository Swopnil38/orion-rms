import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/client";

import { PaymentBox, isFakeIntent } from "./payment-box";
import { renderPublic } from "./test-utils";

const fake = { clientSecret: "pi_fake_1_secret_fake", publishableKey: "pk_test_fake" };

describe("PaymentBox", () => {
  it("recognises the fake gateway's secrets and never a live one", () => {
    expect(isFakeIntent("pi_fake_123_secret_fake")).toBe(true);
    expect(isFakeIntent("pi_3Abc_secret_Xyz")).toBe(false);
  });

  it("has no card form in fake mode and confirms with the button", async () => {
    const onPaid = vi.fn();
    renderPublic(<PaymentBox {...fake} amountLabel="$24.00" payLabel="Pay $24.00" onPaid={onPaid} />);
    expect(screen.getByRole("heading", { name: "Pay $24.00" })).toBeInTheDocument();
    expect(screen.getByText(/no card is charged/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Pay $24.00" }));
    await waitFor(() => expect(onPaid).toHaveBeenCalledTimes(1));
  });

  it("shows a message returned by the page when the payment is not finished", async () => {
    renderPublic(<PaymentBox {...fake} amountLabel="$5.00" payLabel="Pay" onPaid={async () => "Not finished yet."} />);
    fireEvent.click(screen.getByRole("button", { name: "Pay" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Not finished yet.");
  });

  it("shows the server's words when confirming fails, and a generic line otherwise", async () => {
    const { unmount } = renderPublic(
      <PaymentBox
        {...fake}
        amountLabel="$5.00"
        payLabel="Pay"
        onPaid={async () => {
          throw new ApiError(409, { message: "Your deposit window ended." });
        }}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Pay" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Your deposit window ended.");
    unmount();

    renderPublic(
      <PaymentBox
        {...fake}
        amountLabel="$5.00"
        payLabel="Pay"
        onPaid={async () => {
          throw new Error("boom");
        }}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Pay" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Nothing was charged");
  });
});
