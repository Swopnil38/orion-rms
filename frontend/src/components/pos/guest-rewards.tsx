"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useFormatter, useTranslations } from "next-intl";

import { GuestPicker } from "@/components/guests/guest-picker";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { MoneyText } from "@/components/ui/money";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import { useGuest } from "@/lib/api/guests";
import { useGuestLoyalty, useLoyaltyRewards, useRedeemReward, type LoyaltyReward } from "@/lib/api/engagement";
import { posKeys, useCheckMutations, type Check } from "@/lib/api/orders";
import { useCan } from "@/lib/surface";

import { canAfford } from "@/components/guests/dna-math";
import { usePos } from "./pos-context";

/**
 * GST-03 at the POS: put the guest on the check, see their points, and apply a reward as a
 * discount. The server spends the points and applies the discount in one step; a reward that
 * needs a manager asks for their PIN (the same approval as other overrides). Needs a connection.
 */
export function GuestRewardsForm({ check, onDone }: { check: Check; onDone: () => void }) {
  const t = useTranslations("pos.guestRewards");
  const tc = useTranslations("common");
  const format = useFormatter();
  const queryClient = useQueryClient();
  const { loc, approve, fail } = usePos();
  const canRedeem = useCan("loyalty.redeem");
  const canSearch = useCan("guests.view");
  const canLoyalty = useCan("loyalty.view");
  const { setGuest } = useCheckMutations(loc, check.id);
  const guest = useGuest(loc, check.guest_id);
  const account = useGuestLoyalty(loc, check.guest_id, canLoyalty);
  const rewards = useLoyaltyRewards(loc, canLoyalty && Boolean(check.guest_id));
  const redeem = useRedeemReward(loc);

  if (!check.guest_id) {
    return (
      <div className="flex flex-col gap-4">
        <p className="text-muted">{t("pickBody")}</p>
        {canSearch ? (
          <GuestPicker
            label={t("search")}
            onPick={(picked) =>
              setGuest.mutate(picked.id, {
                onSuccess: () => toast({ tone: "success", title: t("attached", { name: picked.display_name }) }),
                onError: fail,
              })
            }
          />
        ) : (
          <p className="text-muted">{t("noSearchAccess")}</p>
        )}
        {setGuest.isPending ? <Spinner label={tc("loading")} /> : null}
      </div>
    );
  }

  const doRedeem = async (reward: LoyaltyReward) => {
    const guestId = check.guest_id;
    if (!guestId) return;
    try {
      const done = await approve(
        "loyalty.redeem_approve",
        (token) => redeem.mutateAsync({ checkId: check.id, rewardId: reward.id, guestId, token }),
        t("approvalReason", { reward: reward.name }),
      );
      if (done) {
        await queryClient.invalidateQueries({ queryKey: posKeys.check(loc, check.id) });
        toast({ tone: "success", title: t("redeemed", { reward: reward.name }) });
        onDone();
      }
    } catch (e) {
      fail(e);
    }
  };

  const balance = account.data?.balance ?? 0;
  const active = (rewards.data ?? []).filter((r) => r.is_active);
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border p-3">
        <div className="flex flex-col">
          <span className="text-body font-semibold">{guest.data?.display_name ?? tc("loading")}</span>
          {account.data?.enrolled ? (
            <span className="text-label text-muted">
              {t("balance", { points: format.number(account.data.balance) })} ·{" "}
              <Badge tone="info">{account.data.tier}</Badge>
            </span>
          ) : null}
        </div>
        <Button
          size="sm"
          variant="ghost"
          loading={setGuest.isPending}
          onClick={() => setGuest.mutate(null, { onError: fail })}
        >
          {t("remove")}
        </Button>
      </div>

      {!canLoyalty ? (
        <p className="text-muted">{t("noLoyaltyAccess")}</p>
      ) : account.isPending || rewards.isPending ? (
        <Spinner label={tc("loading")} />
      ) : account.isError || rewards.isError ? (
        <p role="alert" className="text-label text-danger">
          {t("loadFailed")}
        </p>
      ) : !account.data.enrolled ? (
        <p className="text-muted">{t("notEnrolled")}</p>
      ) : active.length === 0 ? (
        <p className="text-muted">{t("noRewards")}</p>
      ) : (
        <ul aria-label={t("rewards")} className="flex flex-col gap-2">
          {active.map((reward) => {
            const affordable = canAfford(balance, reward.points_cost);
            return (
              <li key={reward.id} className="flex flex-wrap items-center gap-3 rounded-md border border-border p-3">
                <div className="flex min-w-0 flex-1 flex-col">
                  <span className="text-body font-semibold">{reward.name}</span>
                  <span className="text-label text-muted">
                    {t("cost", { points: format.number(reward.points_cost) })} ·{" "}
                    <MoneyText value={reward.discount_amount} />
                    {reward.requires_approval ? ` · ${t("needsManager")}` : ""}
                  </span>
                  {!affordable ? (
                    <span className="text-caption text-warning">
                      {t("short", { points: format.number(reward.points_cost - balance) })}
                    </span>
                  ) : null}
                </div>
                <Button
                  variant="primary"
                  size="lg"
                  aria-label={t("redeemNamed", { name: reward.name })}
                  disabled={!affordable || !canRedeem}
                  loading={redeem.isPending && redeem.variables?.rewardId === reward.id}
                  onClick={() => void doRedeem(reward)}
                >
                  {t("redeem")}
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
