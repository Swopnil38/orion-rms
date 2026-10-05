import type { BookIn, PublicAvailability } from "@/lib/api/public";

/** Pure rules for the booking widget (FOH-05). The server repeats every check; these only save a round trip. */

export const OCCASIONS = ["birthday", "anniversary", "date", "business", "celebration"] as const;

export interface BookingDraft {
  name: string;
  phone: string;
  email: string;
  notes: string;
  occasion: string;
  slot: string | null;
  partySize: number;
  captchaToken: string;
}

export type BookingField = "name" | "contact" | "email" | "slot";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** Which fields still need attention, keyed by field. A name and a phone or an email are required. */
export function bookingProblems(draft: BookingDraft): Partial<Record<BookingField, true>> {
  const out: Partial<Record<BookingField, true>> = {};
  if (!draft.slot) out.slot = true;
  if (!draft.name.trim()) out.name = true;
  const phone = draft.phone.trim();
  const email = draft.email.trim();
  if (!phone && !email) out.contact = true;
  if (email && !EMAIL.test(email)) out.email = true;
  return out;
}

export function toBookRequest(draft: BookingDraft): BookIn {
  return {
    starts_at: draft.slot ?? "",
    party_size: draft.partySize,
    name: draft.name.trim(),
    phone: draft.phone.trim(),
    email: draft.email.trim(),
    notes: draft.notes.trim(),
    occasion: draft.occasion,
    captcha_token: draft.captchaToken,
  };
}

/** True when this slot is still offered in the freshly loaded availability (a stale pick must be cleared). */
export function slotStillOffered(availability: PublicAvailability | undefined, slot: string | null): boolean {
  if (!slot || !availability) return false;
  return availability.slots.some((s) => s.starts_at === slot && s.available);
}

export function hasAnySlot(availability: PublicAvailability | undefined): boolean {
  return Boolean(availability?.slots.some((s) => s.available));
}
