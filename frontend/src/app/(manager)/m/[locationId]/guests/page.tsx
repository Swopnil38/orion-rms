"use client";

import { PermissionGate } from "@/components/floor/permission-gate";
import { GuestsDesk } from "@/components/guests/guests-desk";

export default function GuestsPage() {
  return (
    <PermissionGate permission="guests.view">
      <GuestsDesk />
    </PermissionGate>
  );
}
