"use client";

import { useParams } from "next/navigation";

import { PrintQueue } from "@/components/printing/print-queue";

export default function PrintQueuePage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <PrintQueue locationId={locationId} />;
}
