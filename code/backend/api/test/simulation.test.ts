
import assert from "node:assert/strict";
import { test } from "node:test";
import Fastify from "fastify";

import { registerSimulationRoutes } from "../src/simulation";

const endpoint = "/api/simulations/jev/integration-preview";

const payload = {
  architecture: {
    applications: [
      {
        id: "APP-001",
        name: "Existing PQC Application",
        pqc_readiness: "Ready",
        crypto_agility: true,
        cryptographic_dependencies: [
          "ML-KEM-768",
          "ML-DSA-65",
        ],
      },
    ],
    connections: [],
  },
  proposed_application: {
    id: "APP-002",
    name: "Proposed Legacy Application",
    pqc_readiness: "Not Ready",
    crypto_agility: false,
    cryptographic_dependencies: ["RSA-2048"],
  },
  proposed_connections: [],
};

async function buildApp() {
  const app = Fastify({ logger: false });
  await app.register(registerSimulationRoutes);
  await app.ready();
  return app;
}

test("JEV preview forwards request and returns priority and readiness results", async (t) => {
  const app = await buildApp();
  t.after(() => app.close());

  
  const existing = {
    application_id: "APP-001",
    application_name: "Existing PQC Application",
    priority_score: 20,
    priority_level: "Low",
    dimension_scores: {
      quantum_vulnerability: 0.1,
      data_exposure_risk: 0.2,
      business_impact: 0.3,
      migration_complexity: 0.2,
      dependency_risk: 0.2,
    },
    key_factors: [],
    critical_check_failures: [],
    missing_fields: [],
  };

  const proposed = {
    application_id: "APP-002",
    application_name: "Proposed Legacy Application",
    priority_score: 80,
    priority_level: "High",
    dimension_scores: {
      quantum_vulnerability: 0.9,
      data_exposure_risk: 0.8,
      business_impact: 0.8,
      migration_complexity: 0.9,
      dependency_risk: 0.4,
    },
    key_factors: [],
    critical_check_failures: [],
    missing_fields: [],
  };

  const result = {
    baseline_priorities: [existing],
    simulated_priorities: [proposed, existing],
    proposed_application_priority: proposed,

    baseline_priority_score: 20,
    simulated_priority_score: 50,
    priority_score_delta: 30,

    baseline_readiness_score: 90,
    simulated_readiness_score: 50,
    readiness_score_delta: -40,
    proposed_application_readiness: 10,
  };


  const fetchMock = t.mock.method(
    globalThis,
    "fetch",
    async (url: string, options: RequestInit) => {
      assert.equal(
        new URL(url).pathname,
        endpoint
      );

      assert.equal(options.method, "POST");

      assert.equal(
        new Headers(options.headers).get("content-type"),
        "application/json"
      );

      assert.deepEqual(
        JSON.parse(options.body as string),
        payload
      );

      return new Response(JSON.stringify(result), {
        status: 200,
        headers: {
          "Content-Type": "application/json",
        },
      });
    }
  );

  const response = await app.inject({
    method: "POST",
    url: endpoint,
    payload,
  });

  assert.equal(response.statusCode, 200);
  assert.deepEqual(response.json(), result);
  assert.equal(fetchMock.mock.callCount(), 1);
});

const errorCases = [
  {
    status: 400,
    body: { detail: "Invalid architecture" },
  },
  {
    status: 422,
    body: { detail: "Validation error" },
  },
  {
    status: 503,
    body: { detail: "JEV service is not configured" },
  },
  {
    status: 502,
    body: { detail: "JEV scoring service failed" },
  },
];

for (const errorCase of errorCases) {
  test(`JEV preview forwards upstream HTTP ${errorCase.status}`, async (t) => {
    const app = await buildApp();
    t.after(() => app.close());

    t.mock.method(globalThis, "fetch", async () => {
      return new Response(JSON.stringify(errorCase.body), {
        status: errorCase.status,
        headers: {
          "Content-Type": "application/json",
        },
      });
    });

    const response = await app.inject({
      method: "POST",
      url: endpoint,
      payload,
    });

    assert.equal(response.statusCode, errorCase.status);
    assert.deepEqual(response.json(), errorCase.body);
  });
}

test("JEV preview returns 502 when simulation service is unavailable", async (t) => {
  const app = await buildApp();
  t.after(() => app.close());

  t.mock.method(globalThis, "fetch", async () => {
    throw new Error("Connection refused");
  });

  const response = await app.inject({
    method: "POST",
    url: endpoint,
    payload,
  });

  assert.equal(response.statusCode, 502);

  assert.deepEqual(response.json(), {
    error: "JEV simulation service unavailable",
  });
});
