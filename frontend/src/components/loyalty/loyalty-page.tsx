"use client";

import { GiftIcon, PlusIcon, TrophyIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { fieldError } from "@/components/staff/query-state";
import { formatMinorForInput, parseMoneyInput } from "@/components/staff/money-input";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import { MoneyText } from "@/components/ui/money";
import { PageHeader } from "@/components/ui/page-header";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { Sheet } from "@/components/ui/sheet";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import {
  useLoyaltyRewards,
  useLoyaltyTiers,
  useSaveReward,
  useSaveTier,
  type LoyaltyReward,
  type LoyaltyTier,
} from "@/lib/api/engagement";
import { useLocationMoney } from "@/lib/backoffice/forms";
import { useCan, useMinor } from "@/lib/surface";

import { SettingsCard } from "./settings-card";
import { multiplierBp, multiplierText } from "./loyalty-math";

/** GST-03: how points are earned, the tiers (Bronze to Obsidian) and the rewards catalog. */
export function LoyaltyPage({ locationId }: { locationId: string }) {
  const t = useTranslations("loyaltyAdmin");
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <div className="flex flex-col gap-8">
        <TiersSection locationId={locationId} />
        <RewardsSection locationId={locationId} />
        <SettingsCard title={t("earningTitle")} description={t("earningHelp")} numbers={["points_per_unit"]} />
      </div>
    </>
  );
}

function TiersSection({ locationId }: { locationId: string }) {
  const t = useTranslations("loyaltyAdmin");
  const canManage = useCan("loyalty.manage");
  const format = useFormatter();
  const tiers = useLoyaltyTiers(locationId);
  const [editing, setEditing] = useState<LoyaltyTier | "new" | null>(null);
  const action = canManage ? (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setEditing("new")}>
      {t("newTier")}
    </Button>
  ) : null;

  return (
    <section aria-labelledby="loyalty-tiers">
      <SectionToolbar
        title={<span id="loyalty-tiers">{t("tiersTitle")}</span>}
        description={t("tiersHelp")}
        actions={action}
      />
      {tiers.isPending ? (
        <TableSkeleton rows={4} />
      ) : tiers.isError ? (
        <LoadError error={tiers.error} onRetry={() => void tiers.refetch()} />
      ) : tiers.data.length === 0 ? (
        <EmptyState
          icon={<TrophyIcon className="size-10" />}
          title={t("tiersEmptyTitle")}
          body={t("tiersEmptyBody")}
          action={action}
        />
      ) : (
        <>
          <TierLadder tiers={[...tiers.data].sort((a, b) => a.min_points - b.min_points)} />
          <Table>
            <caption className="sr-only">{t("tiersTitle")}</caption>
            <THead>
              <Tr>
                <Th>{t("tierName")}</Th>
                <Th numeric>{t("minPoints")}</Th>
                <Th numeric>{t("multiplier")}</Th>
                <Th>
                  <span className="sr-only">{t("actions")}</span>
                </Th>
              </Tr>
            </THead>
            <TBody>
              {[...tiers.data]
                .sort((a, b) => a.min_points - b.min_points)
                .map((tier) => (
                  <Tr key={tier.id}>
                    <Td className="font-medium">{tier.name}</Td>
                    <Td numeric>{format.number(tier.min_points)}</Td>
                    <Td numeric>{t("multiplierValue", { value: multiplierText(tier.earn_multiplier_bp) })}</Td>
                    <Td className="text-right">
                      {canManage ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          aria-label={t("editNamed", { name: tier.name })}
                          onClick={() => setEditing(tier)}
                        >
                          {t("edit")}
                        </Button>
                      ) : null}
                    </Td>
                  </Tr>
                ))}
            </TBody>
          </Table>
        </>
      )}
      <Sheet
        open={editing !== null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={editing === "new" ? t("newTier") : (editing?.name ?? "")}
        closeLabel={t("close")}
      >
        {editing !== null ? (
          <TierForm
            key={editing === "new" ? "new" : editing.id}
            locationId={locationId}
            tier={editing === "new" ? null : editing}
            onDone={() => setEditing(null)}
          />
        ) : null}
      </Sheet>
    </section>
  );
}

/** The tiers as a ladder of cards, lowest to highest; the table below carries the same figures for assistive tech. */
function TierLadder({ tiers }: { tiers: readonly LoyaltyTier[] }) {
  const t = useTranslations("loyaltyAdmin");
  const format = useFormatter();
  const top = Math.max(1, ...tiers.map((x) => x.min_points));
  return (
    <ol aria-hidden className="mb-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {tiers.map((tier) => (
        <li key={tier.id} className="flex flex-col gap-3 rounded-lg border border-border bg-surface p-5 shadow-1">
          <span className="flex items-center justify-between">
            <span className="text-h3 font-semibold tracking-tight">{tier.name}</span>
            <Badge tone="neutral">{t("multiplierValue", { value: multiplierText(tier.earn_multiplier_bp) })}</Badge>
          </span>
          <span className="flex flex-col">
            <span className="tabular text-h2 font-bold">{format.number(tier.min_points)}</span>
            <span className="text-caption text-muted">{t("minPoints")}</span>
          </span>
          <span className="h-1.5 overflow-hidden rounded-full bg-surface-sunken">
            <span
              className={`block h-full rounded-full bg-chart-1`}
              style={{ width: `${Math.max(6, (tier.min_points / top) * 100)}%` }}
            />
          </span>
        </li>
      ))}
    </ol>
  );
}

function TierForm({ locationId, tier, onDone }: { locationId: string; tier: LoyaltyTier | null; onDone: () => void }) {
  const t = useTranslations("loyaltyAdmin");
  const tc = useTranslations("common");
  const save = useSaveTier(locationId);
  const [name, setName] = useState(tier?.name ?? "");
  const [min, setMin] = useState(tier ? String(tier.min_points) : "0");
  const [mult, setMult] = useState(tier ? multiplierText(tier.earn_multiplier_bp) : "1");
  const [errors, setErrors] = useState<{ name?: string; min?: string; mult?: string }>({});

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const minPoints = /^\d{1,9}$/.test(min.trim()) ? Number(min) : null;
    const bp = multiplierBp(mult);
    const next = {
      name: name.trim() ? undefined : t("nameRequired"),
      min: minPoints === null ? t("minInvalid") : undefined,
      mult: bp === null ? t("multiplierInvalid") : undefined,
    };
    setErrors(next);
    if (next.name || next.min || next.mult || minPoints === null || bp === null) return;
    save.mutate(
      { id: tier?.id, body: { name: name.trim(), min_points: minPoints, earn_multiplier_bp: bp } },
      {
        onSuccess: (saved) => {
          toast({ tone: "success", title: t("tierSaved", { name: saved.name }) });
          onDone();
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <Input
        label={t("tierName")}
        value={name}
        maxLength={40}
        onChange={(e) => setName(e.target.value)}
        error={errors.name ?? fieldError(save.error, "name")}
      />
      <Input
        label={t("minPoints")}
        helper={t("minPointsHelp")}
        inputMode="numeric"
        value={min}
        onChange={(e) => setMin(e.target.value)}
        error={errors.min ?? fieldError(save.error, "min_points")}
      />
      <Input
        label={t("multiplier")}
        helper={t("multiplierHelp")}
        inputMode="decimal"
        value={mult}
        onChange={(e) => setMult(e.target.value)}
        error={errors.mult ?? fieldError(save.error, "earn_multiplier_bp")}
      />
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      <div className="flex justify-end gap-2">
        <Button onClick={onDone}>{tc("cancel")}</Button>
        <Button type="submit" variant="primary" loading={save.isPending}>
          {tier ? t("save") : t("createTier")}
        </Button>
      </div>
    </form>
  );
}

function RewardsSection({ locationId }: { locationId: string }) {
  const t = useTranslations("loyaltyAdmin");
  const canManage = useCan("loyalty.manage");
  const format = useFormatter();
  const minor = useMinor();
  const rewards = useLoyaltyRewards(locationId);
  const [editing, setEditing] = useState<LoyaltyReward | "new" | null>(null);
  const action = canManage ? (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setEditing("new")}>
      {t("newReward")}
    </Button>
  ) : null;

  return (
    <section aria-labelledby="loyalty-rewards">
      <SectionToolbar
        title={<span id="loyalty-rewards">{t("rewardsTitle")}</span>}
        description={t("rewardsHelp")}
        actions={action}
      />
      {rewards.isPending ? (
        <TableSkeleton rows={3} />
      ) : rewards.isError ? (
        <LoadError error={rewards.error} onRetry={() => void rewards.refetch()} />
      ) : rewards.data.length === 0 ? (
        <EmptyState
          icon={<GiftIcon className="size-10" />}
          title={t("rewardsEmptyTitle")}
          body={t("rewardsEmptyBody")}
          action={action}
        />
      ) : (
        <Table>
          <caption className="sr-only">{t("rewardsTitle")}</caption>
          <THead>
            <Tr>
              <Th>{t("rewardName")}</Th>
              <Th numeric>{t("pointsCost")}</Th>
              <Th numeric>{t("discountValue")}</Th>
              <Th>{t("status")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {rewards.data.map((reward) => (
              <Tr key={reward.id}>
                <Td className="font-medium">{reward.name}</Td>
                <Td numeric>{format.number(reward.points_cost)}</Td>
                <Td numeric>
                  <MoneyText value={minor(reward.discount_amount.amount)} />
                </Td>
                <Td>
                  <span className="flex flex-wrap gap-1">
                    {reward.is_active ? <Badge tone="success">{t("active")}</Badge> : <Badge>{t("inactive")}</Badge>}
                    {reward.requires_approval ? <Badge tone="warning">{t("needsManager")}</Badge> : null}
                  </span>
                </Td>
                <Td className="text-right">
                  {canManage ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={t("editNamed", { name: reward.name })}
                      onClick={() => setEditing(reward)}
                    >
                      {t("edit")}
                    </Button>
                  ) : null}
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      <Sheet
        open={editing !== null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={editing === "new" ? t("newReward") : (editing?.name ?? "")}
        closeLabel={t("close")}
      >
        {editing !== null ? (
          <RewardForm
            key={editing === "new" ? "new" : editing.id}
            locationId={locationId}
            reward={editing === "new" ? null : editing}
            onDone={() => setEditing(null)}
          />
        ) : null}
      </Sheet>
    </section>
  );
}

function RewardForm({
  locationId,
  reward,
  onDone,
}: {
  locationId: string;
  reward: LoyaltyReward | null;
  onDone: () => void;
}) {
  const t = useTranslations("loyaltyAdmin");
  const tc = useTranslations("common");
  const { currency, symbol } = useLocationMoney();
  const save = useSaveReward(locationId);
  const [name, setName] = useState(reward?.name ?? "");
  const [cost, setCost] = useState(reward ? String(reward.points_cost) : "");
  const [value, setValue] = useState(reward ? formatMinorForInput(reward.discount_amount.amount, currency) : "");
  const [approval, setApproval] = useState(reward?.requires_approval ?? false);
  const [active, setActive] = useState(reward?.is_active ?? true);
  const [errors, setErrors] = useState<{ name?: string; cost?: string; value?: string }>({});

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const points = /^\d{1,9}$/.test(cost.trim()) ? Number(cost) : null;
    const amount = parseMoneyInput(value, currency);
    const next = {
      name: name.trim() ? undefined : t("nameRequired"),
      cost: points === null || points < 1 ? t("costInvalid") : undefined,
      value: amount === null || amount < 1 ? t("valueInvalid") : undefined,
    };
    setErrors(next);
    if (next.name || next.cost || next.value || points === null || amount === null) return;
    save.mutate(
      {
        id: reward?.id,
        body: {
          name: name.trim(),
          points_cost: points,
          discount_amount: { amount, currency },
          requires_approval: approval,
          is_active: active,
        },
      },
      {
        onSuccess: (saved) => {
          toast({ tone: "success", title: t("rewardSaved", { name: saved.name }) });
          onDone();
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <Input
        label={t("rewardName")}
        value={name}
        maxLength={80}
        onChange={(e) => setName(e.target.value)}
        error={errors.name ?? fieldError(save.error, "name")}
      />
      <Input
        label={t("pointsCost")}
        inputMode="numeric"
        value={cost}
        onChange={(e) => setCost(e.target.value)}
        error={errors.cost ?? fieldError(save.error, "points_cost")}
      />
      <MoneyInput
        label={t("discountValue")}
        helper={t("discountValueHelp")}
        symbol={symbol}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        error={errors.value ?? fieldError(save.error, "discount_amount")}
      />
      <CheckboxField
        label={t("requiresApproval")}
        description={t("requiresApprovalHelp")}
        checked={approval}
        onChange={(e) => setApproval(e.target.checked)}
      />
      <CheckboxField label={t("activeField")} checked={active} onChange={(e) => setActive(e.target.checked)} />
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      <div className="flex justify-end gap-2">
        <Button onClick={onDone}>{tc("cancel")}</Button>
        <Button type="submit" variant="primary" loading={save.isPending}>
          {reward ? t("save") : t("createReward")}
        </Button>
      </div>
    </form>
  );
}
