import { notFound } from "next/navigation";

import { ComponentGallery } from "./gallery";

/** Design-system examples (Design System §4); dev builds only. */
export default function ComponentsPage() {
  if (process.env.NODE_ENV === "production" && process.env.ORION_SHOW_DEV_PAGES !== "1") notFound();
  return <ComponentGallery />;
}
