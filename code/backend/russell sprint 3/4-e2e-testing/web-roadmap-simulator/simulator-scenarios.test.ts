/**
 * The integration simulator: the what-if model (lib/simulator.ts) and the
 * downloadable results report (components/app/simulator/report.ts).
 *
 * The simulator runs entirely in the browser on the organization's recorded
 * baseline, so these are the behaviours a user relies on: it opens on the
 * recorded values, moves the right way when a slider moves, stays in range,
 * and the report it exports is safe to open.
 */

import { describe, expect, it } from "vitest";

import { buildReportHtml, fileStem, type SimulationResult } from "@/components/app/simulator/report";
import {
  exposureStatus,
  flowExposure,
  integrationReadiness,
  nodeExposure,
  readinessStatus,
} from "@/lib/simulator";
import { SIM_BASELINE, SIM_BASELINE_READINESS, SIM_FLOWS, SIM_NODES } from "@/mock/northwind";
import type { SimInputs } from "@/mock/types";

const nodeById = new Map(SIM_NODES.map((n) => [n.id, n]));

function exposures(inputs: SimInputs) {
  return new Map(SIM_NODES.map((n) => [n.id, nodeExposure(n, SIM_FLOWS, inputs, SIM_BASELINE)]));
}

describe("simulator model", () => {
  it("has flows that connect nodes that exist", () => {
    for (const flow of SIM_FLOWS) {
      expect(nodeById.has(flow.from), `${flow.id} from ${flow.from}`).toBe(true);
      expect(nodeById.has(flow.to), `${flow.id} to ${flow.to}`).toBe(true);
    }
  });

  it("opens on the recorded baseline", () => {
    for (const node of SIM_NODES) {
      expect(nodeExposure(node, SIM_FLOWS, SIM_BASELINE, SIM_BASELINE), node.id).toBe(node.baseExposure);
    }
    for (const flow of SIM_FLOWS) {
      expect(flowExposure(flow, SIM_BASELINE, SIM_BASELINE), flow.id).toBe(flow.baseExposure);
    }
    expect(integrationReadiness(SIM_BASELINE, SIM_BASELINE, SIM_BASELINE_READINESS)).toBe(SIM_BASELINE_READINESS);
  });

  it("raises exposure and lowers readiness when third-party exposure goes up", () => {
    const worse = { ...SIM_BASELINE, thirdPartyExposure: SIM_BASELINE.thirdPartyExposure + 20 };
    const after = exposures(worse);
    for (const node of SIM_NODES) expect(after.get(node.id)!, node.id).toBeGreaterThanOrEqual(node.baseExposure);
    expect(integrationReadiness(worse, SIM_BASELINE, SIM_BASELINE_READINESS)).toBeLessThan(SIM_BASELINE_READINESS);
  });

  it("weights third-party exposure toward the external zone", () => {
    const worse = { ...SIM_BASELINE, thirdPartyExposure: SIM_BASELINE.thirdPartyExposure + 20 };
    const after = exposures(worse);
    const rise = (zone: "external" | "enterprise") => {
      const nodes = SIM_NODES.filter((n) => n.zone === zone && n.baseExposure < 90);
      return Math.max(...nodes.map((n) => after.get(n.id)! - n.baseExposure));
    };
    expect(rise("external")).toBeGreaterThan(rise("enterprise"));
  });

  it("lowers exposure and raises readiness as controls and inventory improve", () => {
    const better = { ...SIM_BASELINE, controlMaturity: 90, inventoryCompleteness: 90 };
    const after = exposures(better);
    for (const node of SIM_NODES) expect(after.get(node.id)!, node.id).toBeLessThanOrEqual(node.baseExposure);
    expect(integrationReadiness(better, SIM_BASELINE, SIM_BASELINE_READINESS)).toBeGreaterThan(SIM_BASELINE_READINESS);
  });

  it.each([
    { dataSensitivity: 100, thirdPartyExposure: 100, inventoryCompleteness: 0, controlMaturity: 0 },
    { dataSensitivity: 0, thirdPartyExposure: 0, inventoryCompleteness: 100, controlMaturity: 100 },
  ])("stays in range at the slider extremes (%o)", (inputs) => {
    for (const node of SIM_NODES) {
      const value = nodeExposure(node, SIM_FLOWS, inputs, SIM_BASELINE);
      expect(value).toBeGreaterThanOrEqual(5);
      expect(value).toBeLessThanOrEqual(99);
    }
    for (const flow of SIM_FLOWS) {
      const value = flowExposure(flow, inputs, SIM_BASELINE);
      expect(value).toBeGreaterThanOrEqual(5);
      expect(value).toBeLessThanOrEqual(99);
    }
    const readiness = integrationReadiness(inputs, SIM_BASELINE, SIM_BASELINE_READINESS);
    expect(readiness).toBeGreaterThanOrEqual(0);
    expect(readiness).toBeLessThanOrEqual(100);
  });

  it("maps scores to statuses at the documented thresholds", () => {
    expect([69, 70, 84, 85].map(exposureStatus)).toEqual(["on_track", "needs_attention", "needs_attention", "at_risk"]);
    expect([49, 50, 74, 75].map(readinessStatus)).toEqual(["at_risk", "needs_attention", "needs_attention", "on_track"]);
  });
});

describe("simulation results report", () => {
  function result(overrides: Partial<SimulationResult> = {}): SimulationResult {
    const inputs = { ...SIM_BASELINE, thirdPartyExposure: 80 };
    return {
      orgName: "Northwind",
      userName: "An Architect",
      generatedAt: new Date("2026-12-05T10:30:00Z"),
      inputs,
      baseline: SIM_BASELINE,
      readiness: integrationReadiness(inputs, SIM_BASELINE, SIM_BASELINE_READINESS),
      baselineReadiness: SIM_BASELINE_READINESS,
      nodes: SIM_NODES.map((n) => ({ ...n, exposure: nodeExposure(n, SIM_FLOWS, inputs, SIM_BASELINE) })),
      flows: SIM_FLOWS.map((f) => ({ ...f, exposure: flowExposure(f, inputs, SIM_BASELINE) })),
      ...overrides,
    };
  }

  it("lists every node and flow", () => {
    const html = buildReportHtml(result());
    expect(html.startsWith("<!doctype html>")).toBe(true);
    for (const node of SIM_NODES) expect(html).toContain(node.name.replace(/&/g, "&#38;"));
    expect((html.match(/<tr>/g) ?? []).length).toBeGreaterThanOrEqual(SIM_NODES.length + SIM_FLOWS.length);
  });

  it("escapes names, so an organization or node name cannot inject markup", () => {
    const evil = '<img src=x onerror="alert(1)">';
    const r = result({ orgName: evil });
    r.nodes = [{ ...r.nodes[0]!, name: evil }, ...r.nodes.slice(1)];
    const html = buildReportHtml(r);
    expect(html).not.toContain(evil);
    expect(html).not.toMatch(/<img/i);
  });

  it("names the download by date", () => {
    expect(fileStem(new Date("2026-12-05T23:59:00Z"))).toBe("quantinnel-simulation-2026-12-05");
  });
});
