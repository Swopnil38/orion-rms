"use client";

import { useParams } from "next/navigation";

import { ItemEditor } from "@/components/menu/item-editor";

export default function MenuItemPage() {
  const { locationId, itemId } = useParams<{ locationId: string; itemId: string }>();
  return <ItemEditor key={itemId} locationId={locationId} itemId={itemId === "new" ? null : itemId} />;
}
