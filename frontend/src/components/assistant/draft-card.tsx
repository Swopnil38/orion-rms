"use client";

import { CheckCircleIcon, NotePencilIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { toast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import { useApproveDraft, useDismissDraft, type Recommendation } from "@/lib/api/assistant";
import { useSurface } from "@/lib/surface";

const PO_KIND = "atlas.purchase_order";

/**
 * A draft the assistant prepared. It is a Recommendation: nothing has changed until a person
 * with the right permission approves it here (or in Alerts).
 */
export function DraftCard({ draft }: { draft: Recommendation }) {
  const t = useTranslations("assistant");
  const { location } = useSurface();
  const approve = useApproveDraft(location.id);
  const dismiss = useDismissDraft(location.id);
  const isOrder = draft.kind === PO_KIND;
  const open = draft.status === "open" && draft.actionable;
  const base = `/m/${location.id}`;

  const run = (action: "approve" | "dismiss") => {
    const mutation = action === "approve" ? approve : dismiss;
    mutation.mutate(draft.id, {
      onSuccess: () => toast({ tone: "success", title: t(action === "approve" ? "approvedToast" : "dismissedToast") }),
      onError: (error) =>
        toast({ tone: "error", title: error instanceof ApiError ? error.message : t("decideFailed") }),
    });
  };

  const statusTone = draft.status === "approved" ? "success" : draft.status === "open" ? "warning" : "neutral";
  const statusKey = ["open", "approved", "dismissed", "expired", "snoozed"].includes(draft.status)
    ? draft.status
    : "other";

  return (
    <article
      aria-label={t("draftLabel", { title: draft.title })}
      className="flex flex-col gap-3 rounded-md border border-ai bg-surface p-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <NotePencilIcon aria-hidden className="size-5 text-ai" />
        <h3 className="text-body font-semibold">{isOrder ? t("draftOrder") : t("draftShift")}</h3>
        <Badge tone={statusTone}>{t(`draftStatus.${statusKey}`)}</Badge>
      </div>
      <p className="text-body font-medium">{draft.title}</p>
      <p className="text-label text-muted break-words">{draft.explanation}</p>
      <p className="text-caption text-muted">{open ? t("draftNothingChanged") : null}</p>
      <div className="flex flex-wrap items-center gap-2">
        {open ? (
          <>
            <Button
              variant="primary"
              size="sm"
              icon={<CheckCircleIcon aria-hidden className="size-4" />}
              loading={approve.isPending}
              disabled={dismiss.isPending}
              onClick={() => run("approve")}
            >
              {t("approve")}
            </Button>
            <Button
              variant="ghost"
              size="sm"
              loading={dismiss.isPending}
              disabled={approve.isPending}
              onClick={() => run("dismiss")}
            >
              {t("dismiss")}
            </Button>
          </>
        ) : null}
        {draft.status === "approved" ? (
          <Link
            className="text-label font-medium text-primary underline"
            href={isOrder ? `${base}/inventory` : `${base}/schedule`}
          >
            {isOrder ? t("openInventory") : t("openSchedule")}
          </Link>
        ) : null}
      </div>
    </article>
  );
}
