"use client";

import { useParams } from "next/navigation";

import { DiscountSettings } from "@/components/settings/discount-settings";

export default function DiscountSettingsPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <DiscountSettings locationId={locationId} />;
}
