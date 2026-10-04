"use client";

import { useParams } from "next/navigation";

import { OrderSettingsForm } from "@/components/settings/order-settings-form";

export default function OrderSettingsPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <OrderSettingsForm locationId={locationId} />;
}
