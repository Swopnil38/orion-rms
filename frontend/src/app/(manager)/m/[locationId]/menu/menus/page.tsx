"use client";

import { useParams } from "next/navigation";

import { MenuManager } from "@/components/menu/menu-manager";

export default function MenusPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <MenuManager locationId={locationId} />;
}
