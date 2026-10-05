"use client";

import { BellSlashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ApiError } from "@/lib/api/client";
import { usePublicUnsubscribe, useUnsubscribe } from "@/lib/api/public";

import { PublicPage, PublicQuery, SuccessHero } from "./public-page";

/** The channel names a guest recognises; anything else falls back to a generic word. */
const CHANNELS = ["email", "sms"];

/**
 * Unsubscribe link (GST-05, GST-03). Opening it only shows what will be switched off, because mail
 * scanners prefetch links; the button does the unsubscribing.
 */
export function UnsubscribePage({ token }: { token: string }) {
  const query = usePublicUnsubscribe(token);
  return (
    <PublicPage>
      <PublicQuery query={query}>{(info) => <Unsubscribe token={token} channel={info.channel} />}</PublicQuery>
    </PublicPage>
  );
}

function Unsubscribe({ token, channel }: { token: string; channel: string }) {
  const t = useTranslations("guestUnsubscribe");
  const tc = useTranslations("common");
  const unsubscribe = useUnsubscribe(token);
  const name = CHANNELS.includes(channel) ? t(`channels.${channel}`) : t("channels.other");

  if (unsubscribe.isSuccess) {
    return <SuccessHero title={t("doneTitle")} body={t("doneBody", { channel: name })} />;
  }

  return (
    <>
      <h1 className="text-h1 font-bold">{t("title")}</h1>
      <Card className="flex flex-col gap-4">
        <p className="flex items-start gap-4 text-body">
          <span
            aria-hidden
            className="flex size-12 shrink-0 items-center justify-center rounded-full bg-surface-sunken text-muted"
          >
            <BellSlashIcon className="size-6" />
          </span>
          {t("body", { channel: name })}
        </p>
        {unsubscribe.isError ? (
          <p role="alert" className="rounded-md bg-danger-bg p-3 text-label text-danger">
            {unsubscribe.error instanceof ApiError ? unsubscribe.error.message : tc("errorGeneric")}
          </p>
        ) : null}
        <Button
          variant="primary"
          size="lg"
          fullWidth
          loading={unsubscribe.isPending}
          onClick={() => unsubscribe.mutate()}
        >
          {t("confirm", { channel: name })}
        </Button>
      </Card>
    </>
  );
}
