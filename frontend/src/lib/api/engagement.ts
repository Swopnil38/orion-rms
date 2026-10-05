"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";
import { guestKeys } from "./guests";

/** Guest DNA (GST-02), loyalty (GST-03), campaigns (GST-04) and feedback for PULSE. */

export type GuestDna = Schemas["GuestDna"];
export type LoyaltyAccount = Schemas["LoyaltyAccount"];
export type LoyaltyTier = Schemas["Tier"];
export type TierWrite = Schemas["TierRequest"];
export type LoyaltyReward = Schemas["Reward"];
export type RewardWrite = Schemas["RewardRequest"];
export type EngagementSettings = Schemas["Settings"];
export type Redemption = Schemas["Redemption"];
export type Segment = Schemas["Segment"];
export type SegmentPreview = Schemas["Preview"];
export type Campaign = Schemas["Campaign"];
export type CampaignWrite = Schemas["CampaignWriteRequest"];
export type CampaignRecipient = Schemas["Recipient"];
export type FeedbackSummary = Schemas["FeedbackSummary"];
export type FeedbackEntry = Schemas["Feedback"];

export const engagementKeys = {
  all: (loc: string) => ["locations", loc, "engagement"] as const,
  dna: (loc: string, guestId: string) => ["locations", loc, "engagement", "dna", guestId] as const,
  loyalty: (loc: string, guestId: string) => ["locations", loc, "engagement", "loyalty", guestId] as const,
  settings: (loc: string) => ["locations", loc, "engagement", "settings"] as const,
  tiers: (loc: string) => ["locations", loc, "engagement", "tiers"] as const,
  rewards: (loc: string) => ["locations", loc, "engagement", "rewards"] as const,
  segments: (loc: string) => ["locations", loc, "engagement", "segments"] as const,
  campaigns: (loc: string) => ["locations", loc, "engagement", "campaigns"] as const,
  recipients: (loc: string, id: string) => ["locations", loc, "engagement", "campaigns", id, "recipients"] as const,
  feedbackSummary: (loc: string) => ["locations", loc, "engagement", "feedback", "summary"] as const,
  feedback: (loc: string, max: number | null) => ["locations", loc, "engagement", "feedback", "list", max] as const,
};

const path = (loc: string) => ({ params: { path: { location_id: loc } } });

// --- GST-02 Guest DNA ----------------------------------------------------------------------------

export function useGuestDna(loc: string, guestId: string | null | undefined) {
  return useQuery({
    queryKey: engagementKeys.dna(loc, guestId ?? ""),
    enabled: Boolean(guestId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/guests/{guest_id}/dna", {
          params: { path: { location_id: loc, guest_id: guestId ?? "" } },
        }),
      ),
  });
}

// --- GST-03 Loyalty ------------------------------------------------------------------------------

export function useGuestLoyalty(loc: string, guestId: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: engagementKeys.loyalty(loc, guestId ?? ""),
    enabled: Boolean(guestId) && enabled,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/guests/{guest_id}/loyalty", {
          params: { path: { location_id: loc, guest_id: guestId ?? "" } },
        }),
      ),
  });
}

export function useAdjustPoints(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ guestId, points, reason }: { guestId: string; points: number; reason: string }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/guests/{guest_id}/loyalty/adjust", {
          params: { path: { location_id: loc, guest_id: guestId } },
          body: { points, reason },
        }),
      ),
    onSuccess: (_data, { guestId }) => {
      void queryClient.invalidateQueries({ queryKey: engagementKeys.loyalty(loc, guestId) });
      void queryClient.invalidateQueries({ queryKey: engagementKeys.dna(loc, guestId) });
    },
  });
}

export function useLoyaltySettings(loc: string) {
  return useQuery({
    queryKey: engagementKeys.settings(loc),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/engagement/settings", path(loc))),
  });
}

export function useSaveLoyaltySettings(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: Partial<EngagementSettings>) =>
      unwrap(await api.PATCH("/api/v1/locations/{location_id}/engagement/settings", { ...path(loc), body })),
    onSuccess: (data) => queryClient.setQueryData(engagementKeys.settings(loc), data),
  });
}

export function useLoyaltyTiers(loc: string) {
  return useQuery({
    queryKey: engagementKeys.tiers(loc),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/loyalty/tiers", path(loc))),
  });
}

export function useSaveTier(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: TierWrite }) =>
      id
        ? unwrap(
            await api.PATCH("/api/v1/locations/{location_id}/loyalty/tiers/{tier_id}", {
              params: { path: { location_id: loc, tier_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/loyalty/tiers", { ...path(loc), body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: engagementKeys.tiers(loc) }),
  });
}

export function useLoyaltyRewards(loc: string, enabled = true) {
  return useQuery({
    queryKey: engagementKeys.rewards(loc),
    enabled,
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/loyalty/rewards", path(loc))),
  });
}

export function useSaveReward(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: RewardWrite }) =>
      id
        ? unwrap(
            await api.PATCH("/api/v1/locations/{location_id}/loyalty/rewards/{reward_id}", {
              params: { path: { location_id: loc, reward_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/loyalty/rewards", { ...path(loc), body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: engagementKeys.rewards(loc) }),
  });
}

/**
 * GST-03: apply a reward to an open check as a discount (POS). The server spends the points and
 * applies the discount in one transaction; a reward flagged as needing approval takes a manager's token.
 * The caller refreshes the check afterwards.
 */
export function useRedeemReward(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (v: { checkId: string; rewardId: string; guestId: string; token?: string }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/loyalty/redemptions", {
          ...path(loc),
          body: { check_id: v.checkId, reward_id: v.rewardId, ...(v.token ? { approval_token: v.token } : {}) },
        }),
      ),
    onSuccess: (_data, v) => {
      void queryClient.invalidateQueries({ queryKey: engagementKeys.loyalty(loc, v.guestId) });
      void queryClient.invalidateQueries({ queryKey: guestKeys.detail(loc, v.guestId) });
    },
  });
}

// --- GST-04 Segments and campaigns ---------------------------------------------------------------

export function useSegments(loc: string) {
  return useQuery({
    queryKey: engagementKeys.segments(loc),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/segments", path(loc))),
  });
}

export function useSaveSegment(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: { name: string; rules: Record<string, unknown> } }) =>
      id
        ? unwrap(
            await api.PATCH("/api/v1/locations/{location_id}/segments/{segment_id}", {
              params: { path: { location_id: loc, segment_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/segments", { ...path(loc), body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: engagementKeys.segments(loc) }),
  });
}

export function useArchiveSegment(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      const result = await api.DELETE("/api/v1/locations/{location_id}/segments/{segment_id}", {
        params: { path: { location_id: loc, segment_id: id } },
      });
      if (!result.response.ok) unwrap(result);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: engagementKeys.segments(loc) }),
  });
}

/** How many guests the rules reach (only guests who agreed to marketing are ever counted). */
export function usePreviewSegment(loc: string) {
  return useMutation({
    mutationFn: async (rules: Record<string, unknown>) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/segments/preview", { ...path(loc), body: { rules } })),
  });
}

export function useCampaigns(loc: string) {
  return useQuery({
    queryKey: engagementKeys.campaigns(loc),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/campaigns", path(loc))),
  });
}

export function useSaveCampaign(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: CampaignWrite }) =>
      id
        ? unwrap(
            await api.PATCH("/api/v1/locations/{location_id}/campaigns/{campaign_id}", {
              params: { path: { location_id: loc, campaign_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/campaigns", { ...path(loc), body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: engagementKeys.campaigns(loc) }),
  });
}

export function useSendCampaign(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, at }: { id: string; at?: string }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/campaigns/{campaign_id}/send", {
          params: { path: { location_id: loc, campaign_id: id } },
          body: at ? { at } : {},
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: engagementKeys.campaigns(loc) }),
  });
}

export function useCancelCampaign(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/campaigns/{campaign_id}/cancel", {
          params: { path: { location_id: loc, campaign_id: id } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: engagementKeys.campaigns(loc) }),
  });
}

export function useCampaignRecipients(loc: string, id: string | null) {
  return useQuery({
    queryKey: engagementKeys.recipients(loc, id ?? ""),
    enabled: Boolean(id),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/campaigns/{campaign_id}/recipients", {
          params: { path: { location_id: loc, campaign_id: id ?? "" } },
        }),
      ),
  });
}

// --- Feedback (PULSE) ----------------------------------------------------------------------------

export function useFeedbackSummary(loc: string, enabled = true) {
  return useQuery({
    queryKey: engagementKeys.feedbackSummary(loc),
    enabled,
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/feedback/summary", path(loc))),
  });
}

/** Recent answers; `maxRating` narrows to low scores. */
export function useFeedback(loc: string, maxRating: number | null, enabled = true) {
  return useQuery({
    queryKey: engagementKeys.feedback(loc, maxRating),
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/feedback", {
          params: { path: { location_id: loc }, query: maxRating ? { max_rating: maxRating } : {} },
        }),
      ),
  });
}
