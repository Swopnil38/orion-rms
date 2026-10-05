"use client";

import { useParams } from "next/navigation";

import { StockList } from "@/components/inventory/stock-list";

export default function InventoryStockPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <StockList locationId={locationId} />;
}
