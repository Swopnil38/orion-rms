"use client";

import { useParams } from "next/navigation";

import { DrawerSettings } from "@/components/settings/drawer-settings";

export default function DrawerSettingsPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <DrawerSettings locationId={locationId} />;
}
