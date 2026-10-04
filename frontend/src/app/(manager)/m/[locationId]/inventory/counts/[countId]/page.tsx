"use client";

import { useParams } from "next/navigation";

import { CountSheet } from "@/components/inventory/count-sheet";

export default function CountPage() {
  const { locationId, countId } = useParams<{ locationId: string; countId: string }>();
  return <CountSheet key={countId} locationId={locationId} countId={countId} />;
}
