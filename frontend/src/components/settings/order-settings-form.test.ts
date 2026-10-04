import { describe, expect, it } from "vitest";

import { settingsToDraft, validateOrderSettings } from "./order-settings-form";

const msg = { percent: "pct", partySize: "party", tooManyPresets: "many" };

describe("order settings (POS-04/05/06)", () => {
  it("round-trips basis points through percent text exactly", () => {
    const draft = settingsToDraft({
      auto_gratuity_party_size: 6,
      auto_gratuity_bp: 1800,
      service_charge_taxable: true,
      discount_limit_without_approval_bp: 1000,
      tip_presets_bp: [1500, 1800, 2000],
    });
    expect(draft.gratuity).toBe("18.00");
    expect(validateOrderSettings(draft, msg).body).toEqual({
      auto_gratuity_party_size: 6,
      auto_gratuity_bp: 1800,
      service_charge_taxable: true,
      discount_limit_without_approval_bp: 1000,
      tip_presets_bp: [1500, 1800, 2000],
    });
  });

  it("rejects percentages above 100, three decimals, and bad party sizes", () => {
    const base = settingsToDraft({
      auto_gratuity_party_size: 6,
      auto_gratuity_bp: 1800,
      service_charge_taxable: false,
      discount_limit_without_approval_bp: 0,
      tip_presets_bp: [],
    });
    expect(validateOrderSettings({ ...base, gratuity: "100.01" }, msg).errors.gratuity).toBe("pct");
    expect(validateOrderSettings({ ...base, discountLimit: "12.345" }, msg).errors.discountLimit).toBe("pct");
    expect(validateOrderSettings({ ...base, partySize: "-1" }, msg).errors.partySize).toBe("party");
    expect(validateOrderSettings({ ...base, partySize: "101" }, msg).errors.partySize).toBe("party");
    expect(validateOrderSettings({ ...base, gratuity: "0" }, msg).body?.auto_gratuity_bp).toBe(0);
  });

  it("allows at most six tip presets", () => {
    const base = settingsToDraft({
      auto_gratuity_party_size: 0,
      auto_gratuity_bp: 0,
      service_charge_taxable: false,
      discount_limit_without_approval_bp: 0,
      tip_presets_bp: [1, 2, 3, 4, 5, 6, 7],
    });
    expect(validateOrderSettings(base, msg).errors.tipPresets).toBe("many");
  });
});
