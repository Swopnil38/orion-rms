"use client";

import { useParams } from "next/navigation";

import { ItemList } from "@/components/menu/item-list";

export default function MenuItemsPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <ItemList locationId={locationId} />;
}
