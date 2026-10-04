"use client";

import { FloorEditor } from "@/components/floor/floor-editor";
import { PermissionGate } from "@/components/floor/permission-gate";

export default function FloorPlanPage() {
  return (
    <PermissionGate permission="floor.view">
      <FloorEditor />
    </PermissionGate>
  );
}
