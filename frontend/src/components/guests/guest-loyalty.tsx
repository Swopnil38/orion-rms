"use client";

import { CoinsIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { QueryState } from "@/components/staff/query-state";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { FormLevelError, fieldError } from "@/components/staff/query-state";
import { useAdjustPoints, useGuestLoyalty, type LoyaltyAccount } from "@/lib/api/engagement";
import { useCan, useSurface } from "@/lib/surface";

import { parsePointsAdjustment, tierProgressPercent } from "./dna-math";

/** GST-03: a guest's points, tier, progress and ledger. Managers can adjust points with a reason. */
export function GuestLoyaltyCard({ guestId, guestName }: { guestId: string; guestName: string }) {
  const t = useTranslations("guestLoyalty");
  const { location } = useSurface();
  const canManage = useCan("loyalty.manage");
  const account = useGuestLoyalty(location.id, guestId);
  const [adjusting, setAdjusting] = useState(false);

  return (
    <Card aria-labelledby="guest-loyalty-title">
      <CardHeader
        title={
          <span id="guest-loyalty-title" className="flex items-center gap-2">
            <CoinsIcon aria-hidden className="size-5" />
            {t("title")}
          </span>
        }
        description={t("description")}
        actions={
          canManage ? (
            <Button size="sm" onClick={() => setAdjusting(true)}>
              {t("adjust")}
            </Button>
          ) : undefined
        }
      />
      <QueryState query={account} rows={2}>
        {(data) => <LoyaltyBody account={data} />}
      </QueryState>
      <AdjustDialog open={adjusting} onClose={() => setAdjusting(false)} guestId={guestId} guestName={guestName} />
    </Card>
  );
}

function LoyaltyBody({ account }: { account: LoyaltyAccount }) {
  const t = useTranslations("guestLoyalty");
  const format = useFormatter();
  const { location } = useSurface();
  if (!account.enrolled) return <p className="text-muted">{t("notEnrolled")}</p>;
  const progress = tierProgressPercent(account.lifetime_points, account.points_to_next_tier);
  return (
    <div className="flex flex-col gap-4">
      <dl className="grid grid-cols-3 gap-4">
        <div>
          <dt className="text-caption text-muted">{t("balance")}</dt>
          <dd className="tabular text-h2 font-bold">{format.number(account.balance)}</dd>
        </div>
        <div>
          <dt className="text-caption text-muted">{t("lifetime")}</dt>
          <dd className="tabular text-body font-semibold">{format.number(account.lifetime_points)}</dd>
        </div>
        <div>
          <dt className="text-caption text-muted">{t("tier")}</dt>
          <dd>
            <Badge tone="info">{account.tier}</Badge>
          </dd>
        </div>
      </dl>
      {progress !== null && account.next_tier ? (
        <div>
          <div
            role="progressbar"
            aria-label={t("progressLabel", { tier: account.next_tier })}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progress}
            className="h-2 overflow-hidden rounded-full bg-surface-sunken"
          >
            <div className="h-full bg-primary" style={{ width: `${progress}%` }} />
          </div>
          <p className="mt-1 text-label text-muted">
            {t("toNext", { points: format.number(account.points_to_next_tier ?? 0), tier: account.next_tier })}
          </p>
        </div>
      ) : (
        <p className="text-label text-muted">{t("topTier")}</p>
      )}
      {account.entries.length === 0 ? (
        <p className="text-muted">{t("noEntries")}</p>
      ) : (
        <Table>
          <caption className="sr-only">{t("ledger")}</caption>
          <THead>
            <Tr>
              <Th>{t("entryDate")}</Th>
              <Th>{t("entryKind")}</Th>
              <Th numeric>{t("entryPoints")}</Th>
              <Th numeric>{t("entryBalance")}</Th>
            </Tr>
          </THead>
          <TBody>
            {account.entries.map((entry) => (
              <Tr key={entry.id}>
                <Td>
                  {format.dateTime(new Date(entry.created_at), { dateStyle: "medium", timeZone: location.timezone })}
                </Td>
                <Td>
                  {t.has(`kind.${entry.kind}`) ? t(`kind.${entry.kind}`) : entry.kind}
                  {entry.note ? <span className="block text-caption text-muted">{entry.note}</span> : null}
                </Td>
                <Td numeric className={entry.points < 0 ? "text-danger" : undefined}>
                  {format.number(entry.points, { signDisplay: "exceptZero" })}
                </Td>
                <Td numeric>{format.number(entry.balance_after)}</Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
    </div>
  );
}

function AdjustDialog({
  open,
  onClose,
  guestId,
  guestName,
}: {
  open: boolean;
  onClose: () => void;
  guestId: string;
  guestName: string;
}) {
  const t = useTranslations("guestLoyalty");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const adjust = useAdjustPoints(location.id);
  const [points, setPoints] = useState("");
  const [reason, setReason] = useState("");
  const [errors, setErrors] = useState<{ points?: string; reason?: string }>({});

  const close = () => {
    adjust.reset();
    setPoints("");
    setReason("");
    setErrors({});
    onClose();
  };
  const submit = () => {
    const parsed = parsePointsAdjustment(points);
    const next = {
      points: parsed === null ? t("pointsInvalid") : undefined,
      reason: reason.trim() ? undefined : t("reasonRequired"),
    };
    setErrors(next);
    if (next.points || next.reason || parsed === null) return;
    adjust.mutate(
      { guestId, points: parsed, reason: reason.trim() },
      {
        onSuccess: (result) => {
          toast({ tone: "success", title: t("adjusted", { balance: result.balance }) });
          close();
        },
      },
    );
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && !adjust.isPending && close()}
      title={t("adjustTitle", { name: guestName })}
      description={t("adjustBody")}
      closeLabel={tc("close")}
      dismissible={!adjust.isPending}
      footer={
        <>
          <Button variant="ghost" onClick={close} disabled={adjust.isPending}>
            {tc("cancel")}
          </Button>
          <Button variant="primary" loading={adjust.isPending} onClick={submit}>
            {t("adjustConfirm")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Input
          label={t("points")}
          helper={t("pointsHelp")}
          inputMode="numeric"
          value={points}
          onChange={(e) => setPoints(e.target.value)}
          error={errors.points ?? fieldError(adjust.error, "points")}
        />
        <Input
          label={t("reason")}
          value={reason}
          maxLength={200}
          onChange={(e) => setReason(e.target.value)}
          error={errors.reason ?? fieldError(adjust.error, "reason")}
        />
        <FormLevelError error={adjust.error} shownFields={["points", "reason"]} />
      </div>
    </Dialog>
  );
}
