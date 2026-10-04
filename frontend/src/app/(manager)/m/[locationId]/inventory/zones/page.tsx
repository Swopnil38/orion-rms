"use client";

import { useParams } from "next/navigation";

import { ZoneManager } from "@/components/inventory/zone-manager";

export default function ZonesPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <ZoneManager locationId={locationId} />;
}
