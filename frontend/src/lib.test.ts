import { describe, expect, it } from "vitest";
import { canSeeHistory, formatAge, refrigeratorStatus } from "./lib";
import type { Refrigerator } from "./types";

const now = new Date("2026-12-12T12:00:00Z").getTime();
const fridge: Refrigerator = {
  id: "11111111-1111-4111-8111-111111111111",
  name: "Demo",
  location: "Lab",
  is_active: true,
  created_at: "2026-12-01T00:00:00Z",
  sensors: [],
  threshold_policy: null,
  latest_reading: null,
  open_incident_count: 0,
};

describe("refrigeratorStatus", () => {
  it("marks an active fridge with an open incident as ALERTE", () => {
    expect(refrigeratorStatus({ ...fridge, open_incident_count: 1 }, now)).toBe("ALERTE");
  });

  it("marks a fridge with no reading as SILENCIEUX", () => {
    expect(refrigeratorStatus(fridge, now)).toBe("SILENCIEUX");
  });

  it("marks a reading older than 40 minutes as SILENCIEUX", () => {
    const measured_at = new Date(now - 41 * 60000).toISOString();
    const reading = { temperature: "4.0", humidity: "50.0", measured_at, received_at: measured_at };
    expect(refrigeratorStatus({ ...fridge, latest_reading: reading }, now)).toBe("SILENCIEUX");
  });

  it("marks a recent reading as OK and an inactive fridge as INACTIF", () => {
    const measured_at = new Date(now - 5 * 60000).toISOString();
    const reading = { temperature: "4.0", humidity: "50.0", measured_at, received_at: measured_at };
    expect(refrigeratorStatus({ ...fridge, latest_reading: reading }, now)).toBe("OK");
    expect(refrigeratorStatus({ ...fridge, is_active: false }, now)).toBe("INACTIF");
  });
});

describe("helpers", () => {
  it("formats relative ages", () => {
    expect(formatAge(null, now)).toBe("jamais");
    expect(formatAge(new Date(now - 3 * 60000).toISOString(), now)).toBe("il y a 3 min");
    expect(formatAge(new Date(now - 2 * 3600000).toISOString(), now)).toBe("il y a 2 h");
  });

  it("limits history to N3 and admins", () => {
    expect(canSeeHistory("OPERATOR_1")).toBe(false);
    expect(canSeeHistory("OPERATOR_2")).toBe(false);
    expect(canSeeHistory("OPERATOR_3")).toBe(true);
    expect(canSeeHistory("ADMIN")).toBe(true);
  });
});
