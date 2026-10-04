import { getRequestConfig } from "next-intl/server";

// English only until R4 (PRD §6), but every UI string goes through next-intl from R0.
export const DEFAULT_LOCALE = "en";

export default getRequestConfig(async () => ({
  locale: DEFAULT_LOCALE,
  messages: (await import(`./messages/${DEFAULT_LOCALE}.json`)).default,
  timeZone: "UTC",
}));
