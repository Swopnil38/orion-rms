import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

/** Guest pages: no sign-in, never indexed (links carry a credential or a per-visit state). */
export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("guest");
  return { title: t("pageTitle"), robots: { index: false, follow: false }, referrer: "no-referrer" };
}

export default function PublicLayout({ children }: { children: React.ReactNode }) {
  return children;
}
