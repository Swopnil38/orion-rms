"use client";

import { LockKeyIcon, LockKeyOpenIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { toast } from "@/components/ui/toast";
import { fieldError } from "@/lib/backoffice/forms";
import { useLedgerPeriod, useLockLedgerPeriod, useUnlockLedgerPeriod } from "@/lib/api/ledger";
import { useCan, useSurface } from "@/lib/surface";

import { yesterday } from "./logic";

/** Where the books are locked through, and (with accounting.manage) the dialog to move the lock. */
export function PeriodCard() {
  const t = useTranslations("ledgerPeriod");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const canManage = useCan("accounting.manage");
  const period = useLedgerPeriod(location.id);
  const [open, setOpen] = useState(false);
  const lockedThrough = period.data?.locked_through ?? null;
  return (
    <Card>
      <CardHeader
        title={t("title")}
        description={t("help")}
        actions={
          canManage ? (
            <Button size="sm" onClick={() => setOpen(true)} disabled={!period.data}>
              {t("manage")}
            </Button>
          ) : null
        }
      />
      {period.isPending ? (
        <TableSkeleton rows={1} />
      ) : period.isError ? (
        <LoadError error={period.error} onRetry={() => void period.refetch()} />
      ) : (
        <p className="flex flex-wrap items-center gap-2 text-body" data-testid="period-status">
          {lockedThrough ? (
            <>
              <Badge tone="warning" icon={<LockKeyIcon aria-hidden className="size-3.5" />}>
                {t("locked")}
              </Badge>
              <span>{t("lockedThrough", { date: fmt.date(lockedThrough) })}</span>
            </>
          ) : (
            <>
              <Badge tone="success" icon={<LockKeyOpenIcon aria-hidden className="size-3.5" />}>
                {t("open")}
              </Badge>
              <span className="text-muted">{t("noLock")}</span>
            </>
          )}
        </p>
      )}
      {canManage && open ? <PeriodDialog lockedThrough={lockedThrough} onClose={() => setOpen(false)} /> : null}
    </Card>
  );
}

function PeriodDialog({ lockedThrough, onClose }: { lockedThrough: string | null; onClose: () => void }) {
  const t = useTranslations("ledgerPeriod");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const { today } = useBusinessDay();
  const last = yesterday(today);
  const lock = useLockLedgerPeriod(location.id);
  const unlock = useUnlockLedgerPeriod(location.id);
  const [through, setThrough] = useState(last);
  const [reopenTo, setReopenTo] = useState("");
  const busy = lock.isPending || unlock.isPending;
  const error = lock.error ?? unlock.error;
  return (
    <Dialog
      open
      onOpenChange={(next) => !next && !busy && onClose()}
      title={t("dialogTitle")}
      description={lockedThrough ? t("lockedThrough", { date: fmt.date(lockedThrough) }) : t("noLock")}
      closeLabel={tc("close")}
      footer={
        <Button onClick={onClose} disabled={busy}>
          {tc("close")}
        </Button>
      }
    >
      <div className="flex flex-col gap-6">
        <form
          className="flex flex-col gap-3"
          aria-label={t("lockForm")}
          onSubmit={(e) => {
            e.preventDefault();
            unlock.reset();
            lock.mutate(through, {
              onSuccess: () => toast({ tone: "success", title: t("lockedToast", { date: fmt.date(through) }) }),
            });
          }}
        >
          <Input
            label={t("lockThrough")}
            type="date"
            value={through}
            max={last}
            helper={t("lockHelp")}
            error={fieldError(lock.error, "through")}
            onChange={(e) => setThrough(e.target.value)}
          />
          <div>
            <Button type="submit" variant="primary" loading={lock.isPending} disabled={busy || through === ""}>
              {t("lockAction")}
            </Button>
          </div>
        </form>
        {lockedThrough ? (
          <form
            className="flex flex-col gap-3 border-t border-border pt-6"
            aria-label={t("unlockForm")}
            onSubmit={(e) => {
              e.preventDefault();
              lock.reset();
              unlock.mutate(reopenTo === "" ? undefined : reopenTo, {
                onSuccess: () => {
                  setReopenTo("");
                  toast({ tone: "success", title: t("unlockedToast") });
                },
              });
            }}
          >
            <Input
              label={t("reopenTo")}
              type="date"
              value={reopenTo}
              max={lockedThrough}
              helper={t("reopenHelp")}
              error={fieldError(unlock.error, "through")}
              onChange={(e) => setReopenTo(e.target.value)}
            />
            <div>
              <Button type="submit" loading={unlock.isPending} disabled={busy}>
                {reopenTo === "" ? t("unlockAll") : t("unlockTo")}
              </Button>
            </div>
          </form>
        ) : null}
        <FormError error={error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      </div>
    </Dialog>
  );
}
