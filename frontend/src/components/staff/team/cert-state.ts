import { daysBetween } from "../time";

/** Days before expiry at which a certification is flagged. */
export const CERT_WARNING_DAYS = 30;

export type CertState = "expired" | "expiring" | "valid" | "none";

/** Whether a certification has expired, expires within the warning window, or is fine. */
export function certState(cert: { expires_on?: string | null }, today: string): CertState {
  if (!cert.expires_on) return "none";
  const days = daysBetween(today, cert.expires_on);
  if (days < 0) return "expired";
  if (days <= CERT_WARNING_DAYS) return "expiring";
  return "valid";
}
