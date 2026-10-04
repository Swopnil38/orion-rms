"use client";

import { useParams } from "next/navigation";

import { TaxSettings } from "@/components/settings/tax-settings";

export default function TaxSettingsPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <TaxSettings locationId={locationId} />;
}
