"use client";

import { useParams } from "next/navigation";

import { PrepBoard } from "@/components/inventory/prep-board";

export default function PrepPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <PrepBoard locationId={locationId} />;
}
