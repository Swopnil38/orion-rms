"use client";

import { useParams } from "next/navigation";

import { PurchaseOrderList } from "@/components/inventory/purchase-order-list";

export default function PurchaseOrdersPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <PurchaseOrderList locationId={locationId} />;
}
