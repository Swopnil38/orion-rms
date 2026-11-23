"use client";

import { useParams } from "next/navigation";

import { LocationSettings } from "@/components/settings/location-settings";

export default function LocationSettingsPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <LocationSettings locationId={locationId} />;
}
