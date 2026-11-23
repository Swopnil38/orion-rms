import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { ReactElement } from "react";

import messages from "@/i18n/messages/en";
import { SurfaceProvider, type Location } from "@/lib/surface";

export const testLocation: Location = {
  id: "loc-1",
  name: "Demo Bistro Downtown",
  slug: "downtown",
  organization_id: "org-1",
  organization_name: "Demo",
  brand_id: "brand-1",
  brand_name: "Demo Bistro",
  timezone: "UTC",
  currency: "USD",
  locale: "en-US",
  business_day_cutoff: "04:00:00",
  prices_include_tax: false,
  is_commissary: false,
  address: "",
  phone: "",
};

/** Renders with translations, a surface context (all floor/guest permissions) and a query client. */
export function renderWithSurface(ui: ReactElement, permissions: string[] = []) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <NextIntlClientProvider locale="en" messages={messages} timeZone="UTC">
        <SurfaceProvider value={{ location: testLocation, permissions, user: { id: "u1", name: "Hana Host" } }}>
          {ui}
        </SurfaceProvider>
      </NextIntlClientProvider>
    </QueryClientProvider>,
  );
}
