"use client";

import { PermissionGate } from "@/components/floor/permission-gate";
import { ReservationsDesk } from "@/components/floor/reservations-desk";

export default function ReservationsPage() {
  return (
    <PermissionGate permission="floor.view">
      <ReservationsDesk />
    </PermissionGate>
  );
}
