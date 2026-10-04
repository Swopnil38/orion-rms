"use client";

import { useParams } from "next/navigation";

import { IngredientEditor } from "@/components/inventory/ingredient-editor";

export default function IngredientPage() {
  const { locationId, ingredientId } = useParams<{ locationId: string; ingredientId: string }>();
  return <IngredientEditor locationId={locationId} ingredientId={ingredientId === "new" ? null : ingredientId} />;
}
