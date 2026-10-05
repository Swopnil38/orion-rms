"use client";

import { useTranslations } from "next-intl";

import { Spinner } from "@/components/ui/spinner";
import { LoadError } from "@/components/ui/query-state";
import { ApiError } from "@/lib/api/client";
import { useConfirmDeposit, useDepositSession, type Booking, type Deposit } from "@/lib/api/public";

import { PaymentBox } from "./payment-box";
import { useFormatMinor } from "./public-page";

/**
 * The card hold for a booking that needs a deposit (FOH-05). `initial` is the intent the booking just
 * created; without it (the manage page) a fresh Payment Element secret is requested for this token.
 */
export function DepositStep({
  token,
  currency,
  initial,
  onSecured,
}: {
  token: string;
  currency: string;
  initial?: Deposit | null;
  onSecured: (booking: Booking) => void;
}) {
  const t = useTranslations("booking.deposit");
  const money = useFormatMinor(currency);
  const hasSecret = Boolean(initial?.client_secret);
  const session = useDepositSession(token, !hasSecret);
  const confirm = useConfirmDeposit(token);
  const deposit = hasSecret ? initial : session.data;

  if (!hasSecret && session.isPending) {
    return (
      <div className="flex justify-center p-6">
        <Spinner label={t("loading")} className="size-8" />
      </div>
    );
  }
  if (!deposit || !deposit.client_secret) {
    return (
      <LoadError
        error={session.error ?? new ApiError(500, { message: t("unavailable") })}
        onRetry={() => void session.refetch()}
      />
    );
  }

  const secure = async () => {
    const booking = await confirm.mutateAsync();
    onSecured(booking);
  };

  return (
    <div className="flex flex-col gap-4">
      <p className="text-body text-muted">{t("explain", { amount: money(deposit.amount.amount) })}</p>
      <PaymentBox
        clientSecret={deposit.client_secret}
        publishableKey={deposit.publishable_key}
        amountLabel={money(deposit.amount.amount)}
        payLabel={t("pay", { amount: money(deposit.amount.amount) })}
        onPaid={secure}
      />
    </div>
  );
}
