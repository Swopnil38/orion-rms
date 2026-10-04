"use client";

import { useParams } from "next/navigation";

import { StationSettings } from "@/components/settings/station-settings";

export default function StationSettingsPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <StationSettings locationId={locationId} />;
}
