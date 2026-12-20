/**
 * Parity test: the TypeScript DORA engine must reproduce every classification and reporting deadline
 * the Python engine (backend/app/engine/dora.py) produced in the exported fixture.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { addMonths, classify, deadlines, initialDeadline } from "./dora";

const cases = JSON.parse(readFileSync(resolve(__dirname, "../../public/demo/api/dora-parity-cases.json"), "utf-8"));

describe("demo DORA engine parity with the Python engine", () => {
  it("has a meaningful number of cases covering every route", () => {
    expect(cases.length).toBeGreaterThanOrEqual(200);
    const routes = new Set(cases.map((c: any) => c.expected.route));
    expect(routes).toEqual(new Set(["critical services not affected", "malicious access", "two or more thresholds", "fewer than two thresholds"]));
  });

  it("matches every Python classification and deadline", () => {
    const mismatches: string[] = [];
    cases.forEach((c: any, i: number) => {
      const got = classify(c.facts);
      const dl = deadlines(c.detected_at, c.classified_at);
      const e = c.expected;
      if (got.major !== e.major || got.gate_met !== e.gate_met || got.route !== e.route ||
          JSON.stringify(got.criteria_met) !== JSON.stringify(e.criteria_met) ||
          dl.initial !== e.deadlines.initial || dl.intermediate !== e.deadlines.intermediate || dl.final !== e.deadlines.final) {
        mismatches.push(`#${i}: ts=${JSON.stringify({ ...got, reasons: undefined, dl })} py=${JSON.stringify(e)}`);
      }
    });
    expect(mismatches).toEqual([]);
  });

  it("applies the late-classification rule and clamps month ends", () => {
    expect(initialDeadline("2026-03-01T08:00:00", "2026-03-01T10:00:00")).toBe("2026-03-01T14:00:00");
    expect(initialDeadline("2026-03-01T08:00:00", "2026-03-02T06:00:00")).toBe("2026-03-02T08:00:00");
    expect(initialDeadline("2026-03-01T08:00:00", "2026-03-02T14:00:00")).toBe("2026-03-02T18:00:00");
    expect(addMonths("2026-01-31T09:30:00", 1)).toBe("2026-02-28T09:30:00");
    expect(addMonths("2026-12-15T00:00:00", 1)).toBe("2027-01-15T00:00:00");
  });
});
