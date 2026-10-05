"use client";

import { ShieldCheckIcon, ShieldWarningIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { ErrorPanel, Skeleton } from "@/components/staff/query-state";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { useSession } from "@/lib/api/hooks";

const LOW_RECOVERY_CODES = 2;

/**
 * Your own sign-in security: two-step verification status (PLT-02). The API has no way to
 * regenerate recovery codes, so when they run low the page says what to do instead of offering
 * a button that cannot work: another owner resets the enrolment and you set it up again.
 */
export function SecurityPage() {
  const t = useTranslations("security");
  const session = useSession();
  const mfa = session.data?.mfa;
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      {session.isPending ? (
        <Skeleton rows={2} />
      ) : session.isError || !session.data || !mfa ? (
        <ErrorPanel error={session.error} onRetry={() => void session.refetch()} />
      ) : (
        <Card className="max-w-xl">
          <CardHeader
            title={t("mfaTitle")}
            actions={
              <Badge
                tone={mfa.enrolled ? "success" : "warning"}
                icon={
                  mfa.enrolled ? (
                    <ShieldCheckIcon aria-hidden className="size-3.5" />
                  ) : (
                    <ShieldWarningIcon aria-hidden className="size-3.5" />
                  )
                }
              >
                {mfa.enrolled ? t("on") : t("off")}
              </Badge>
            }
          />
          <dl className="flex flex-col divide-y divide-border text-body">
            <div className="flex justify-between gap-4 py-3">
              <dt className="text-muted">{t("required")}</dt>
              <dd>{mfa.is_required ? t("yes") : t("no")}</dd>
            </div>
            <div className="flex justify-between gap-4 py-3">
              <dt className="text-muted">{t("recoveryRemaining")}</dt>
              <dd>{mfa.enrolled ? mfa.recovery_codes_remaining : t("none")}</dd>
            </div>
          </dl>
          <p className="mt-4 text-label text-muted">
            {!mfa.enrolled
              ? t("notEnrolledHelp")
              : mfa.recovery_codes_remaining <= LOW_RECOVERY_CODES
                ? t("lowCodesHelp")
                : t("enrolledHelp")}
          </p>
        </Card>
      )}
    </>
  );
}
