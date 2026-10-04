"use client";

import { useParams } from "next/navigation";

import { EightySixList } from "@/components/menu/eighty-six-list";

export default function EightySixPage() {
  const { locationId } = useParams<{ locationId: string }>();
  return <EightySixList locationId={locationId} />;
}
