import { getRequestConfig } from "next-intl/server";

import messages from "./messages/en";

// English only until R4 (PRD §6), but every UI string goes through next-intl from R0.
export const DEFAULT_LOCALE = "en";

export default getRequestConfig(async () => ({
  locale: DEFAULT_LOCALE,
  messages,
  timeZone: "UTC",
}));
