"use client";

import { useParams } from "next/navigation";

import { SupplierManager } from "@/components/inventory/supplier-manager";

export default function SuppliersPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <SupplierManager locationId={locationId} />;
}
