"use client";

import { useParams } from "next/navigation";

import { CountList } from "@/components/inventory/count-list";

export default function CountsPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <CountList locationId={locationId} />;
}
