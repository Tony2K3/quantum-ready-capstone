/**
 * The roadmap: upgrade prioritization (lib/priority.ts) and the plan data
 * the roadmap pages are built from (lib/data.ts getRoadmap).
 *
 * The roadmap generator's backend is not built yet, so the web app runs on the
 * Northwind sample. These tests pin the behaviour the generator's output will
 * have to keep: scores in range, ranks dense and ordered, and every work item
 * and service group pointing at applications that exist.
 */

import { describe, expect, it } from "vitest";

import { getRoadmap } from "@/lib/data";
import { describeWeights, rankApplications, upgradePriority } from "@/lib/priority";
import { APPLICATION_DETAILS, APPLICATIONS, SERVICE_GROUPS } from "@/mock/northwind";
import type { Application } from "@/mock/types";

const base = APPLICATIONS[0]!;
const baseDetail = APPLICATION_DETAILS[base.id]!;

function withApp(overrides: Partial<Application>) {
  return upgradePriority({ ...base, ...overrides }, baseDetail);
}

describe("upgrade priority", () => {
  it("has detail for every application, so ranking never sees undefined", () => {
    for (const app of APPLICATIONS) expect(APPLICATION_DETAILS[app.id], app.id).toBeDefined();
  });

  it("ranks every application once, most urgent first, with dense ranks", () => {
    const ranked = rankApplications(APPLICATIONS, APPLICATION_DETAILS);

    expect(ranked.map((r) => r.rank)).toEqual(APPLICATIONS.map((_, i) => i + 1));
    expect(new Set(ranked.map((r) => r.app.id)).size).toBe(APPLICATIONS.length);
    for (let i = 1; i < ranked.length; i++) {
      const [prev, next] = [ranked[i - 1]!, ranked[i]!];
      expect(prev.priority.score).toBeGreaterThanOrEqual(next.priority.score);
      if (prev.priority.score === next.priority.score) {
        // Ties go to the less ready application.
        expect(prev.app.readiness).toBeLessThanOrEqual(next.app.readiness);
      }
    }
  });

  it("keeps every score and factor within 0-100 and explains the top two drivers", () => {
    for (const { priority } of rankApplications(APPLICATIONS, APPLICATION_DETAILS)) {
      expect(priority.score).toBeGreaterThanOrEqual(0);
      expect(priority.score).toBeLessThanOrEqual(100);
      expect(priority.factors).toHaveLength(6);
      for (const factor of priority.factors) {
        expect(factor.score).toBeGreaterThanOrEqual(0);
        expect(factor.score).toBeLessThanOrEqual(100);
      }
      expect(priority.drivers).toHaveLength(2);
    }
  });

  it("uses weights that add up to 100%", () => {
    const percents = [...describeWeights().matchAll(/(\d+)%/g)].map((m) => Number(m[1]));
    expect(percents).toHaveLength(6);
    expect(percents.reduce((a, b) => a + b, 0)).toBe(100);
  });

  it("treats a deprecated algorithm as the worst crypto case", () => {
    const priority = withApp({ algorithms: ["3DES", "AES-256-GCM"] });
    const crypto = priority.factors.find((f) => f.key === "crypto")!;
    expect(crypto.score).toBe(100);
    expect(crypto.reason).toContain("3DES");
  });

  it("scores post-quantum-only crypto as no crypto risk", () => {
    const crypto = withApp({ algorithms: ["ML-KEM-768", "ML-DSA-65"] }).factors.find((f) => f.key === "crypto")!;
    expect(crypto.score).toBe(0);
  });

  it("never lowers priority when risk goes up", () => {
    const low = withApp({ dataClassification: "Public", exposure: "Internal", readiness: 90 }).score;
    const high = withApp({ dataClassification: "Restricted", exposure: "Public", readiness: 10 }).score;
    expect(high).toBeGreaterThan(low);
  });
});

describe("roadmap plan data", () => {
  it("assigns every application to exactly one service group", async () => {
    const ids = APPLICATIONS.map((a) => a.id).sort();
    const grouped = SERVICE_GROUPS.flatMap((g) => g.apps).sort();
    expect(grouped).toEqual(ids);
  });

  it("only schedules work for applications in the inventory, in a planned quarter", async () => {
    const roadmap = await getRoadmap();
    const names = new Set(APPLICATIONS.map((a) => a.name));
    for (const item of roadmap.items) {
      // Organization-wide items (e.g. the board review) list no applications.
      for (const app of item.apps) expect(names.has(app), `${item.id} -> ${app}`).toBe(true);
      expect(roadmap.quarters, item.id).toContain(item.quarter);
      expect(item.date, item.id).toMatch(/^\d{4}-\d{2}-\d{2}$/);
      expect(Number.isNaN(Date.parse(item.date)), item.id).toBe(false);
    }
  });

  it("has unique work item ids", async () => {
    const { items } = await getRoadmap();
    expect(new Set(items.map((i) => i.id)).size).toBe(items.length);
  });
});
