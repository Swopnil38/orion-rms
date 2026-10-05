"use client";

import { loadStripe, type Stripe, type StripeElements } from "@stripe/stripe-js";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { ApiError } from "@/lib/api/client";

/** The fake gateway (local dev, tests) hands out secrets ending in this; Stripe never does. */
export function isFakeIntent(clientSecret: string): boolean {
  return clientSecret.endsWith("_secret_fake");
}

/**
 * Card entry for a deposit or a table payment. A live intent mounts Stripe's Payment Element, so card
 * data goes straight to Stripe and never touches ORION (CLAUDE.md §3). With the fake gateway there is
 * no card form: the button stands in for the guest's confirmation.
 */
export function PaymentBox({
  clientSecret,
  publishableKey,
  amountLabel,
  payLabel,
  onPaid,
  disabled = false,
}: {
  clientSecret: string;
  publishableKey: string;
  /** Shown in the heading, e.g. "$24.00". */
  amountLabel: string;
  payLabel: string;
  /**
   * Called once the card is confirmed with the gateway; the page then asks the server what happened.
   * Return a message to show when the payment is not finished yet (nothing is charged twice by pressing again).
   */
  onPaid: () => void | string | Promise<void | string>;
  disabled?: boolean;
}) {
  const t = useTranslations("guestPay");
  const fake = isFakeIntent(clientSecret);
  const mountRef = useRef<HTMLDivElement>(null);
  const stripeRef = useRef<Stripe | null>(null);
  const elementsRef = useRef<StripeElements | null>(null);
  const [ready, setReady] = useState(fake);
  const [failed, setFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (fake) return;
    let cancelled = false;
    let element: { destroy: () => void } | null = null;
    void loadStripe(publishableKey).then((stripe) => {
      if (cancelled) return;
      if (!stripe || !mountRef.current) {
        setFailed(t("unavailable"));
        return;
      }
      stripeRef.current = stripe;
      const elements = stripe.elements({ clientSecret });
      elementsRef.current = elements;
      const payment = elements.create("payment");
      payment.mount(mountRef.current);
      payment.on("ready", () => setReady(true));
      element = payment;
    });
    return () => {
      cancelled = true;
      element?.destroy();
    };
  }, [clientSecret, publishableKey, fake, t]);

  const submit = async () => {
    setFailed(null);
    setBusy(true);
    try {
      if (!fake) {
        const stripe = stripeRef.current;
        const elements = elementsRef.current;
        if (!stripe || !elements) throw new Error("not ready");
        const result = await stripe.confirmPayment({
          elements,
          redirect: "if_required",
          confirmParams: { return_url: window.location.href },
        });
        if (result.error) {
          setFailed(result.error.message ?? t("declined"));
          return;
        }
      }
      const problem = await onPaid();
      if (typeof problem === "string" && problem) setFailed(problem);
    } catch (error) {
      setFailed(error instanceof ApiError ? error.message : t("failed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-labelledby="payment-box-title" className="flex flex-col gap-4">
      <h2 id="payment-box-title" className="text-h3 font-semibold">
        {t("title", { amount: amountLabel })}
      </h2>
      {fake ? (
        <p className="rounded-md bg-info-bg p-3 text-label text-info">{t("testMode")}</p>
      ) : (
        <div ref={mountRef} aria-label={t("cardDetails")} className="min-h-24">
          {!ready ? <Spinner label={t("loadingForm")} /> : null}
        </div>
      )}
      {failed ? (
        <p role="alert" className="rounded-md bg-danger-bg p-3 text-label text-danger">
          {failed}
        </p>
      ) : null}
      <Button variant="primary" size="lg" fullWidth loading={busy} disabled={!ready || disabled} onClick={submit}>
        {payLabel}
      </Button>
    </section>
  );
}
