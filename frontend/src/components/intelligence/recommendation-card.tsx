"use client";

import { BellSlashIcon, CheckIcon, SparkleIcon, WarningIcon, XIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type ReactNode } from "react";

import { ConfirmDialog } from "@/components/staff/confirm-dialog";
import { MutationError } from "@/components/staff/query-state";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { TextareaField } from "@/components/ui/textarea-field";
import { toast } from "@/components/ui/toast";
import { cn } from "@/lib/cn";
import { useAlertAction, type Recommendation } from "@/lib/api/intelligence";
import { useSurface } from "@/lib/surface";

import { cardActions, flattenEvidence, severityTone, SNOOZE_HOURS, snoozeUntil } from "./logic";

const asRecord = (v: unknown): Record<string, unknown> =>
  typeof v === "object" && v !== null ? (v as Record<string, unknown>) : {};

/**
 * One recommendation (Architecture §7.5): what it says, why (the explanation with its numbers),
 * the evidence behind it, and approve / snooze / dismiss. Approving runs a real action as the
 * signed-in person on the server; dismissing keeps the reason as feedback for the rule.
 */
export function RecommendationCard({
  rec,
  approvePayload,
  approveDisabled = false,
  evidenceOverride,
  children,
}: {
  rec: Recommendation;
  /** Replaces the draft on approval when the person adjusted it (a purchase order's quantities). */
  approvePayload?: unknown;
  approveDisabled?: boolean;
  /** Replaces the evidence rows when the kind-specific preview already shows the detail. */
  evidenceOverride?: unknown;
  /** The kind-specific preview of what approving would do. */
  children?: ReactNode;
}) {
  const t = useTranslations("intelligence");
  const tc = useTranslations("common");
  const fmt = useLocationFormat();
  const { location } = useSurface();
  const act = useAlertAction(location.id);
  const [dialog, setDialog] = useState<"approve" | "snooze" | "dismiss" | null>(null);
  const [reason, setReason] = useState("");
  const [hours, setHours] = useState<number>(SNOOZE_HOURS[1]);
  const actions = cardActions(rec);
  const evidence = flattenEvidence(evidenceOverride ?? rec.evidence);
  const idBase = `rec-${rec.id}`;

  const close = () => {
    setDialog(null);
    act.reset();
  };
  const done = (title: string, description?: string) => () => {
    close();
    setReason("");
    toast({ tone: "success", title, description });
  };

  const approve = () =>
    act.mutate(
      { action: "approve", id: rec.id, payload: approvePayload },
      { onSuccess: (updated) => done(t("approvedToast"), resultSummary(t, updated))() },
    );
  const dismiss = () =>
    act.mutate({ action: "dismiss", id: rec.id, feedback: reason.trim() }, { onSuccess: done(t("dismissedToast")) });
  const snooze = () =>
    act.mutate(
      { action: "snooze", id: rec.id, until: snoozeUntil(new Date(), hours) },
      { onSuccess: done(t("snoozedToast")) },
    );

  const tone = severityTone(rec.severity);
  const live = rec.status === "open" || rec.status === "snoozed";
  return (
    <Card
      className={cn(
        "flex flex-col gap-4 border-l-4 p-5",
        !live
          ? "border-l-border-strong"
          : tone === "danger"
            ? "border-l-danger"
            : tone === "warning"
              ? "border-l-warning"
              : "border-l-info",
      )}
      aria-labelledby={`${idBase}-title`}
      role="article"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={tone} icon={tone === "info" ? undefined : <WarningIcon aria-hidden className="size-3.5" />}>
              {t(`severity.${rec.severity}`)}
            </Badge>
            <Badge tone="ai" icon={<SparkleIcon aria-hidden className="size-3.5" />}>
              {t(`domain.${rec.domain}`)}
            </Badge>
            {!live ? (
              <Badge tone={rec.status === "approved" ? "success" : "neutral"}>{t(`status.${rec.status}`)}</Badge>
            ) : null}
            {rec.status === "snoozed" && rec.snoozed_until ? (
              <span className="text-caption text-muted">
                {t("snoozedUntil", { when: fmt.dateTime(rec.snoozed_until) })}
              </span>
            ) : null}
          </div>
          <h2 id={`${idBase}-title`} className="mt-1 text-h3 font-semibold tracking-tight">
            {rec.title}
          </h2>
        </div>
        <span className="text-caption whitespace-nowrap text-muted">{fmt.dateTime(rec.created_at)}</span>
      </div>

      <p className="max-w-prose text-body leading-relaxed whitespace-pre-line text-muted">{rec.explanation}</p>
      {children}

      {evidence.length > 0 ? (
        <details className="rounded-md bg-surface-sunken/60 p-3">
          <summary className="cursor-pointer text-label font-medium text-muted">
            {t("evidence", { count: evidence.length })}
          </summary>
          <dl className="mt-2 grid grid-cols-[minmax(0,1fr)_minmax(0,2fr)] gap-x-4 gap-y-1 text-label">
            {evidence.map((row) => (
              <div key={row.path} className="contents">
                <dt className="text-muted">{row.label}</dt>
                <dd className="tabular break-words">{row.value}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-2 text-caption text-muted">{t("model", { model: rec.model_version })}</p>
        </details>
      ) : null}

      {!live && rec.decided_by_name ? (
        <p className="text-label text-muted">
          {t("decidedBy", { name: rec.decided_by_name, when: rec.decided_at ? fmt.dateTime(rec.decided_at) : "" })}
          {rec.feedback ? ` · ${t("reason", { reason: rec.feedback })}` : ""}
        </p>
      ) : null}

      {live ? (
        <div className="flex flex-wrap gap-2 border-t border-border pt-4">
          {actions.approve ? (
            <Button
              variant="primary"
              size="sm"
              disabled={approveDisabled}
              icon={<CheckIcon aria-hidden weight="bold" className="size-4" />}
              onClick={() => setDialog("approve")}
            >
              {t("approve")}
            </Button>
          ) : null}
          {actions.snooze ? (
            <Button
              size="sm"
              icon={<BellSlashIcon aria-hidden className="size-4" />}
              onClick={() => setDialog("snooze")}
            >
              {t("snooze")}
            </Button>
          ) : null}
          {actions.dismiss ? (
            <Button
              size="sm"
              variant="ghost"
              icon={<XIcon aria-hidden className="size-4" />}
              onClick={() => {
                setReason("");
                setDialog("dismiss");
              }}
            >
              {actions.approve ? t("dismiss") : t("markHandled")}
            </Button>
          ) : null}
        </div>
      ) : null}

      <ConfirmDialog
        open={dialog === "approve"}
        onOpenChange={(open) => !open && close()}
        title={t("approveTitle", { title: rec.title })}
        body={t("approveBody")}
        confirmLabel={t("approve")}
        pending={act.isPending}
        error={act.error}
        onConfirm={approve}
      />
      <ConfirmDialog
        open={dialog === "dismiss"}
        onOpenChange={(open) => !open && close()}
        title={t("dismissTitle")}
        body={t("dismissBody")}
        confirmLabel={actions.approve ? t("dismiss") : t("markHandled")}
        pending={act.isPending}
        error={act.error}
        onConfirm={dismiss}
      >
        <TextareaField
          label={t("dismissReason")}
          helper={t("dismissReasonHelp")}
          value={reason}
          maxLength={200}
          rows={2}
          onChange={(e) => setReason(e.target.value)}
        />
      </ConfirmDialog>
      <Dialog
        open={dialog === "snooze"}
        onOpenChange={(open) => !open && !act.isPending && close()}
        title={t("snoozeTitle")}
        description={t("snoozeBody")}
        closeLabel={tc("close")}
        footer={
          <>
            <Button variant="ghost" onClick={close} disabled={act.isPending}>
              {tc("cancel")}
            </Button>
            <Button variant="primary" loading={act.isPending} onClick={snooze}>
              {t("snooze")}
            </Button>
          </>
        }
      >
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-2 text-label font-medium">{t("snoozeFor")}</legend>
          {SNOOZE_HOURS.map((h) => (
            <label key={h} className="flex min-h-10 items-center gap-3 text-body">
              <input
                type="radio"
                name={`${idBase}-snooze`}
                className="size-4 accent-primary"
                checked={hours === h}
                onChange={() => setHours(h)}
              />
              {t("snoozeHours", { hours: h })}
            </label>
          ))}
        </fieldset>
        <MutationError error={act.error} />
      </Dialog>
    </Card>
  );
}

/** One plain sentence on what an approval did, from the executor's result. */
function resultSummary(t: ReturnType<typeof useTranslations>, rec: Recommendation): string | undefined {
  const result = asRecord(rec.result);
  if (rec.kind === "atlas.purchase_order" && result.number !== undefined)
    return t("resultPo", { number: String(result.number) });
  if (rec.kind === "vanguard.draft_schedule" && typeof result.shifts_created === "number")
    return t("resultShifts", { count: result.shifts_created, conflicts: Number(result.conflicts ?? 0) });
  if (rec.kind === "nexus.fire_course" && typeof result.fired_items === "number")
    return t("resultFired", { count: result.fired_items, course: String(result.course ?? "") });
  if (rec.kind === "sage.price_change" && typeof result.new_price === "number") return t("resultPrice");
  if (rec.kind === "sage.description") return t("resultDescription");
  if (rec.kind === "pulse.winback_campaign" && result.campaign_id !== undefined) return t("resultCampaign");
  return undefined;
}
