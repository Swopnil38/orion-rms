import { describe, expect, it } from "vitest";

import { certState } from "./cert-state";

describe("certState (STF-01 certifications with expiry)", () => {
  const today = "2026-10-04";
  it("flags expired and soon-to-expire certifications", () => {
    expect(certState({ expires_on: "2026-10-03" }, today)).toBe("expired");
    expect(certState({ expires_on: "2026-10-04" }, today)).toBe("expiring");
    expect(certState({ expires_on: "2026-11-03" }, today)).toBe("expiring");
    expect(certState({ expires_on: "2026-11-04" }, today)).toBe("valid");
    expect(certState({ expires_on: null }, today)).toBe("none");
  });
});
