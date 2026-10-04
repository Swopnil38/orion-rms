"use client";

import { useParams } from "next/navigation";

import { ReasonCodeSettings } from "@/components/settings/reason-code-settings";

export default function ReasonCodeSettingsPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <ReasonCodeSettings locationId={locationId} />;
}
