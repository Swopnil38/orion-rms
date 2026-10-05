/** Mirrors the server's text-message limit so the form can warn before a round trip; the server still decides. */
export const SMS_MAX_BODY = 320;

export interface CampaignDraft {
  name: string;
  segmentId: string;
  channel: "email" | "sms";
  subject: string;
  body: string;
}

export type CampaignDraftErrors = Partial<Record<"name" | "segmentId" | "subject" | "body", string>>;

/** Error keys (under `campaigns.error`) for what is missing or too long; empty when the draft can be saved. */
export function validateCampaign(draft: CampaignDraft): CampaignDraftErrors {
  const errors: CampaignDraftErrors = {};
  if (!draft.name.trim()) errors.name = "nameRequired";
  if (!draft.segmentId) errors.segmentId = "segmentRequired";
  if (draft.channel === "email" && !draft.subject.trim()) errors.subject = "subjectRequired";
  if (!draft.body.trim()) errors.body = "bodyRequired";
  else if (draft.channel === "sms" && draft.body.length > SMS_MAX_BODY) errors.body = "smsTooLong";
  return errors;
}

export type Tone = "neutral" | "success" | "warning" | "danger" | "info";

export function campaignTone(status: string): Tone {
  if (status === "sent") return "success";
  if (status === "scheduled") return "info";
  if (status === "cancelled") return "neutral";
  return "warning";
}
