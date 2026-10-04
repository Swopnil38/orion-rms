"use client";

import { ArmchairIcon, CalendarPlusIcon, UserPlusIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { GuestPicker } from "@/components/guests/guest-picker";
import { GuestSummary } from "@/components/guests/guest-summary";
import { Button } from "@/components/ui/button";
import type { Guest } from "@/lib/api/guests";

/** Host guest lookup (GST-01): find a guest, see allergies/notes/visits, then seat, wait or book. */
export function GuestLookup({
  canManage,
  canSeatParties,
  onSeatNow,
  onWaitlist,
  onBook,
}: {
  canManage: boolean;
  canSeatParties: boolean;
  onSeatNow: (guest: Guest) => void;
  onWaitlist: (guest: Guest) => void;
  onBook: (guest: Guest) => void;
}) {
  const t = useTranslations("fohHost");
  const [guest, setGuest] = useState<Guest | null>(null);
  return (
    <div className="flex flex-col gap-4">
      <GuestPicker autoFocus onPick={setGuest} selectedId={guest?.id} />
      {guest ? (
        <section aria-label={guest.display_name} className="flex flex-col gap-3 rounded-md border border-border p-3">
          <h3 className="text-h3 font-semibold">{guest.display_name}</h3>
          <GuestSummary guestId={guest.id} />
          <div className="flex flex-col gap-2">
            {canSeatParties ? (
              <Button
                variant="primary"
                icon={<ArmchairIcon aria-hidden weight="bold" className="size-5" />}
                onClick={() => onSeatNow(guest)}
              >
                {t("seatNow")}
              </Button>
            ) : null}
            {canManage ? (
              <>
                <Button
                  icon={<UserPlusIcon aria-hidden weight="bold" className="size-5" />}
                  onClick={() => onWaitlist(guest)}
                >
                  {t("addToWaitlist")}
                </Button>
                <Button
                  icon={<CalendarPlusIcon aria-hidden weight="bold" className="size-5" />}
                  onClick={() => onBook(guest)}
                >
                  {t("book")}
                </Button>
              </>
            ) : null}
          </div>
        </section>
      ) : null}
    </div>
  );
}
