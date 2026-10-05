"use client";

import { useParams } from "next/navigation";

import { ModifierManager } from "@/components/menu/modifier-manager";

export default function ModifiersPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <ModifierManager locationId={locationId} />;
}
