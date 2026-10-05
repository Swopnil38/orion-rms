"use client";

import { useParams } from "next/navigation";

import { PrinterSettings } from "@/components/printing/printer-settings";

export default function PrintersPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <PrinterSettings locationId={locationId} />;
}
