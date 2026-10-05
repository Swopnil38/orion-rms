"use client";

import { HeartIcon, SealCheckIcon, StarFourIcon, StorefrontIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { Card } from "@/components/ui/card";
import { MoneyText } from "@/components/ui/money";
import { Spinner } from "@/components/ui/spinner";
import { useDisplay, type CustomerDisplayState } from "@/lib/api/display";
import { useSurface } from "@/lib/surface";

/**
 * Customer-facing display (POS-11): read-only. It shows the live lines and total of the order the
 * cashier is ringing up, then a thank-you with the loyalty prompt once it is paid. There is
 * nothing to tap: no buttons, no staff data, no controls.
 */
export function CustomerDisplay() {
  const t = useTranslations("customerDisplay");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const display = useDisplay(location.id);

  if (display.isPending) {
    return (
      <div className="flex flex-1 items-center justify-center">
        <Spinner label={tc("loading")} className="size-10" />
      </div>
    );
  }
  if (!display.data) {
    return (
      <div role="status" className="flex flex-1 items-center justify-center p-8 text-center">
        <p className="text-h2 font-semibold text-muted">{t("loadError")}</p>
      </div>
    );
  }
  return <DisplayScreen display={display.data} locationName={location.name} />;
}

/** The display for one state of the feed (pure: what the customer sees). */
export function DisplayScreen({ display, locationName }: { display: CustomerDisplayState; locationName: string }) {
  if (display.state === "order") return <OrderView display={display} />;
  if (display.state === "thanks") return <ThanksView display={display} />;
  return <WelcomeView locationName={locationName} />;
}

function WelcomeView({ locationName }: { locationName: string }) {
  const t = useTranslations("customerDisplay");
  return (
    <section
      aria-labelledby="display-title"
      className="relative flex flex-1 flex-col items-center justify-center gap-6 overflow-hidden bg-linear-to-br from-sidebar to-brand p-12 text-center text-sidebar-fg"
    >
      <StarFourIcon
        aria-hidden
        weight="fill"
        className="pointer-events-none absolute -right-24 -bottom-24 size-160 text-sidebar-active"
      />
      <span
        aria-hidden
        className="relative flex size-32 items-center justify-center rounded-full bg-primary text-primary-fg shadow-3"
      >
        <StorefrontIcon weight="bold" className="size-16" />
      </span>
      <h1 id="display-title" className="relative max-w-4xl text-display leading-tight font-bold tracking-tight">
        {t("welcomeTitle", { location: locationName })}
      </h1>
      <p className="relative text-h1 text-sidebar-muted">{t("welcomeBody")}</p>
    </section>
  );
}

function OrderView({ display }: { display: CustomerDisplayState }) {
  const t = useTranslations("customerDisplay");
  const partlyPaid = display.paid_total.amount > 0 && display.balance_due.amount > 0;
  return (
    <section aria-labelledby="display-title" className="flex flex-1 flex-col gap-6 p-6 lg:flex-row lg:p-10">
      <div className="flex min-w-0 flex-1 flex-col gap-4">
        <header className="flex items-baseline justify-between gap-4">
          <h1 id="display-title" className="text-display font-bold tracking-tight">
            {t("orderTitle")}
          </h1>
          {display.mode === "counter" && display.number ? (
            <p className="text-h2 font-semibold text-muted">{t("orderNumber", { number: display.number })}</p>
          ) : null}
        </header>
        <ul aria-label={t("linesLabel")} className="flex flex-col divide-y divide-border">
          {display.lines.map((line) => (
            <li key={line.id} className="flex items-start justify-between gap-6 py-4">
              <div className="min-w-0">
                <p className="text-h1 font-semibold">
                  <span className="tabular text-primary">{t("quantity", { quantity: line.quantity })}</span> {line.name}
                </p>
                {line.modifiers.length ? (
                  <ul className="mt-1 text-body-touch text-muted">
                    {line.modifiers.map((m, i) => (
                      <li key={`${i}-${m}`} className={m.startsWith("  ") ? "pl-4" : undefined}>
                        {m.trim()}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
              <MoneyText value={line.line_total} className="text-h1 font-semibold" />
            </li>
          ))}
        </ul>
      </div>
      <Card className="flex h-fit flex-col gap-4 border-0 bg-sidebar p-8 text-sidebar-fg shadow-3 lg:w-112">
        <dl className="flex flex-col gap-2 text-h3">
          <Row label={t("subtotal")} value={display.subtotal} />
          {display.discount_total.amount > 0 ? (
            <Row label={t("discount")} value={display.discount_total} negative />
          ) : null}
          {display.service_charge_total.amount > 0 ? (
            <Row label={t("serviceCharge")} value={display.service_charge_total} />
          ) : null}
          <Row label={t("tax")} value={display.tax_total} />
        </dl>
        <div className="flex items-baseline justify-between gap-4 border-t border-sidebar-active pt-4">
          <p className="text-h2 font-semibold">{t("total")}</p>
          <MoneyText value={display.total} className="text-display font-bold tracking-tight" />
        </div>
        {partlyPaid ? (
          <dl className="flex flex-col gap-2 text-h3">
            <Row label={t("paid")} value={display.paid_total} />
            <Row label={t("balanceDue")} value={display.balance_due} strong />
          </dl>
        ) : null}
      </Card>
    </section>
  );
}

function Row({
  label,
  value,
  negative = false,
  strong = false,
}: {
  label: string;
  value: CustomerDisplayState["total"];
  negative?: boolean;
  strong?: boolean;
}) {
  return (
    <div className="flex items-baseline justify-between gap-4">
      <dt className={strong ? "font-semibold" : "text-sidebar-muted"}>{label}</dt>
      <dd className={strong ? "font-semibold" : undefined}>
        {negative ? "−" : null}
        <MoneyText value={value} />
      </dd>
    </div>
  );
}

function ThanksView({ display }: { display: CustomerDisplayState }) {
  const t = useTranslations("customerDisplay");
  const loyalty = display.loyalty;
  const name = loyalty?.first_name ?? "";
  return (
    <section
      aria-labelledby="display-title"
      className="flex flex-1 flex-col items-center justify-center gap-6 bg-success-bg p-8 text-center"
    >
      <SealCheckIcon aria-hidden weight="fill" className="size-32 text-success" />
      <h1 id="display-title" className="text-display font-bold tracking-tight">
        {name ? t("thanksTitleName", { name }) : t("thanksTitle")}
      </h1>
      <p className="text-h2 text-muted">{t("thanksBody")}</p>
      {display.mode === "counter" && display.number ? (
        <p className="text-h2 font-semibold">{t("callNumber", { number: display.number })}</p>
      ) : null}
      <Card className="flex max-w-xl flex-col items-center gap-2 p-6">
        <HeartIcon aria-hidden weight="duotone" className="size-10 text-primary" />
        {loyalty ? (
          <>
            {loyalty.points_earned > 0 ? (
              <p className="text-h2 font-semibold">{t("loyaltyEarned", { points: loyalty.points_earned })}</p>
            ) : null}
            <p className="text-h3 text-muted">{t("loyaltyBalance", { balance: loyalty.balance })}</p>
            {loyalty.tier ? (
              <p className="text-body-touch text-muted">{t("loyaltyTier", { tier: loyalty.tier })}</p>
            ) : null}
          </>
        ) : (
          <>
            <h2 className="text-h2 font-semibold">{t("loyaltyInviteTitle")}</h2>
            <p className="text-h3 text-muted">{t("loyaltyInviteBody")}</p>
          </>
        )}
      </Card>
    </section>
  );
}
