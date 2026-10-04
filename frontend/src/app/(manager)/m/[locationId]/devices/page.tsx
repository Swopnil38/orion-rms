"use client";

import { useParams } from "next/navigation";

import { DeviceManager } from "@/components/devices/device-manager";

export default function DevicesPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <DeviceManager locationId={locationId} />;
}
