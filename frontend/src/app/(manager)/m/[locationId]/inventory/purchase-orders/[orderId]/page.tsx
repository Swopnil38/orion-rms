"use client";

import { useParams } from "next/navigation";

import { PurchaseOrderDetail } from "@/components/inventory/purchase-order-detail";
import { PurchaseOrderForm } from "@/components/inventory/purchase-order-form";

export default function PurchaseOrderPage() {
  const { locationId, orderId } = useParams<{ locationId: string; orderId: string }>();
  if (orderId === "new") return <PurchaseOrderForm locationId={locationId} />;
  return <PurchaseOrderDetail key={orderId} locationId={locationId} orderId={orderId} />;
}
