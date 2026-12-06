Simulation Integration API — Backend Handoff
Project: Quantinnel / Quantum Ready Control Tower
Scope: Backend API contract and integration instructions only. Group 1 frontend source code has not yet been provided.
1. Architecture
Group 1 UI (future integration)
    |
    | POST /api/simulations/integration-preview
    v
Fastify BFF (localhost:3001)
    |
    | POST /api/simulations/integration-preview
    v
FastAPI simulator (localhost:8000)
    |
    v
Vendor validation + incremental QROS scoring
The Fastify route is implemented in apps/api/src/simulation.ts. It forwards the JSON request body to the simulator service, propagates the upstream HTTP status and JSON body, applies a 30-second timeout, and returns HTTP 502 with {"error":"Simulation service unavailable"} on proxy/transport failure.
2. Endpoint
Item	Value
HTTP method	POST
Fastify path	/api/simulations/integration-preview
Local Fastify URL	http://127.0.0.1:3001/api/simulations/integration-preview
Local FastAPI URL	http://127.0.0.1:8000/api/simulations/integration-preview
Request content type	application/json


Important: The URLs above are local development URLs, not public deployment addresses. Group 1 must use the appropriate app configuration or integration proxy when connecting its UI; the frontend integration itself has not yet been verified.
3. Request example — incomplete node details
{
  "baseline_score": 80,
  "existing_node_ids": ["edge-gw-01"],
  "node_id": "vendor-01",
  "integration": {
    "name": "Test Vendor",
    "integration_type": "API Service",
    "connected_to": ["edge-gw-01"],
    "pqc_supported": true,
    "encryption": "ML-KEM-768",
    "tls_version": "1.3",
    "crypto_agility": true,
    "migration_plan": true
  },
  "node_details": {}
}
node_details must contain the required QROS node attributes for scoring. An empty object is useful for checking the insufficient-data response, but is not a fully scoreable vendor.
Example curl command
curl -sS -X POST \
  http://127.0.0.1:3001/api/simulations/integration-preview \
  -H 'Content-Type: application/json' \
  -d '{
    "baseline_score": 80,
    "existing_node_ids": ["edge-gw-01"],
    "node_id": "vendor-01",
    "integration": {
      "name": "Test Vendor",
      "integration_type": "API Service",
      "connected_to": ["edge-gw-01"],
      "pqc_supported": true,
      "encryption": "ML-KEM-768",
      "tls_version": "1.3",
      "crypto_agility": true,
      "migration_plan": true
    },
    "node_details": {}
  }' | python3 -m json.tool
4. Verified response — incomplete data
The following JSON was observed through the Fastify endpoint with the request above:
{
  "integration_name": "Test Vendor",
  "baseline_score": 80,
  "estimated_score": null,
  "score_delta": null,
  "score_status": "not_calculated",
  "score_explanation": "QROS node details are incomplete; estimated score was not calculated.",
  "status": "preliminary_pass",
  "affected_node_ids": ["edge-gw-01"],
  "missing_fields": [],
  "findings": [],
  "is_hypothetical": true,
  "node_validation_status": "insufficient_data",
  "node_missing_fields": [
    "type",
    "os.family",
    "os.eol_date",
    "compute.crypto_libraries",
    "network.exposure",
    "network.protocols",
    "security.key_management.type",
    "security.key_management.rotation_policy_days",
    "security.crypto_agility",
    "security.certificates",
    "governance.owner",
    "governance.inventory_status",
    "governance.pqc_migration_plan",
    "governance.data_classification"
  ],
  "qros_findings": []
}
status: "preliminary_pass" describes preliminary integration validation only. It does not mean QROS scoring succeeded. The UI should check score_status and node_validation_status separately, and display missing fields instead of a fabricated estimated score.
5. Verified response — complete, PQC-ready vendor
A full request was generated using make_scoring_payload(pqc=True) from apps/decision-cortex/tests/simulator/test_integration_preview.py and sent through the Fastify endpoint. The observed response was:
{
  "integration_name": "PQC Vendor A",
  "baseline_score": 100,
  "estimated_score": 100,
  "score_delta": 0,
  "score_status": "calculated",
  "score_explanation": "Estimated using QROS incremental scoring under the unchanged-existing-nodes assumption.",
  "status": "preliminary_pass",
  "affected_node_ids": ["edge-gw-01"],
  "missing_fields": [],
  "findings": [],
  "is_hypothetical": true,
  "node_validation_status": "ready",
  "node_missing_fields": [],
  "qros_findings": [],
  "proposed_pillar_scores": {
    "compute": 100,
    "network": 100,
    "security": 100,
    "governance": 100
  },
  "critical_cap_applied": false
}
To reproduce this case from the repository root while both servers are running:
PYTHONPATH="apps/decision-cortex:quantumready-os:apps/decision-cortex/tests/simulator" \
python3 - <<'PY'
import json
import urllib.request
from test_integration_preview import make_scoring_payload

payload = make_scoring_payload(pqc=True)
request = urllib.request.Request(
    "http://127.0.0.1:3001/api/simulations/integration-preview",
    data=json.dumps(payload).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urllib.request.urlopen(request, timeout=10) as response:
    print(json.dumps(json.load(response), indent=2))
PY
Note: This test helper is convenient for local verification, but should not be treated as a production API client. The complete request schema should be maintained alongside the backend implementation.
6. Risky vendor — previously tested behavior
A previously tested risky-vendor scenario returned an estimated score of 40 from a baseline of 100 (delta −60), with critical_cap_applied: true. Reported QROS findings included COMP-002, NET-002, NET-003 (critical), SEC-003, and GOV-003.

This section summarizes a prior test observation, not a captured full JSON response. Capture and store the actual response before documenting an exact risky-vendor response schema or using it as a golden fixture.
7. Response fields for Group 1
Field	Usage
integration_name	Display integration/vendor name
status	Preliminary integration validation status; not scoring status
baseline_score	Current supplied baseline readiness score
estimated_score	Hypothetical score, or null if not calculated
score_delta	Estimated change, or null
score_status	Check calculated versus not_calculated before displaying a result
score_explanation	Human-readable scoring context
node_validation_status	Indicates whether QROS node details are ready
node_missing_fields	Show the fields that must be supplied for scoring
missing_fields, findings	Preliminary integration-validation information
qros_findings	QROS findings from the scoring path
proposed_pillar_scores	Pillar score breakdown when provided
critical_cap_applied	Whether the critical-finding score cap was applied, when provided
affected_node_ids	Nodes associated with the proposed integration
is_hypothetical	Indicates a non-destructive simulation


Do not assume optional scoring fields appear when score_status is not_calculated.
8. Validation and error handling
- The backend rejects duplicate proposed node_id values and mismatches between certain integration flags and QROS node attributes.
- Baseline consistency checks cover node count, rubric pillar keys, weighted score consistency, and critical-cap assumptions. These checks do not independently verify the supplied baseline against the client's actual topology.
- The Fastify proxy forwards FastAPI HTTP status codes and JSON responses; on transport/proxy failure, it returns HTTP 502 with {"error":"Simulation service unavailable"}.
- The frontend should handle both non-2xx responses and 200 responses with score_status: "not_calculated".
9. Run locally
From the repository root, open separate terminals.

Terminal A — FastAPI:
cd ~/Documents/GitHub/quantinnel
source .venv/bin/activate
cd apps/decision-cortex
PYTHONPATH="../../quantumready-os" \
python3 -m uvicorn src.simulator.api:app --reload --port 8000
Terminal B — Fastify:
cd ~/Documents/GitHub/quantinnel
npm run dev --workspace=apps/api
Terminal C — health checks:
curl -i http://127.0.0.1:8000/health
curl -i http://127.0.0.1:3001/api/simulations/scenarios
Both checks returned HTTP 200 during local verification.
10. Verification evidence and limitations
- Automated simulator tests: 52 passed in the previously reported local test run.
- Sequential validation-only benchmark: 100/100 successful; average 3.54 ms, P95 6.17 ms.
- Sequential full-scoring benchmark: 100/100 successful; average 2.75 ms, P95 2.64 ms.
- Concurrent full-scoring benchmark: 400/400 successful across concurrency levels 1, 10, 25, and 50. Highest observed short-run throughput: 1,758.62 requests/s at concurrency 50, P95 29.39 ms.
- These are local, short-duration development measurements, not production capacity guarantees.
- A Starlette TestClient deprecation warning appeared when benchmark scripts imported the test helper; it did not cause the observed requests to fail.
- The score estimate assumes unchanged existing nodes. Real topology and client dataset integration require separate verification.
- Group 1 UI integration is pending: no Group 1 frontend source was available during this backend handoff. Do not mark UI end-to-end integration complete.
11. Handoff checklist
- [x] Fastify integration-preview route exists.
- [x] Fastify → FastAPI → QROS local request path verified.
- [x] Incomplete-data response captured.
- [x] Full-scoring success response captured.
- [x] Backend automated tests and local benchmarks executed.
- [ ] Capture a complete risky-vendor JSON response as a test fixture.
- [ ] Confirm request/response types and deployment base URL with Group 1.
- [ ] Connect Group 1 UI when its code is available.
- [ ] Verify UI end-to-end handling for incomplete, successful, risky, and error responses.



## 12. JEV-Based Integration Preview

An additional integration preview endpoint is available:

`POST /api/simulations/jev/integration-preview`

This endpoint uses the shared JEV roadmap scoring function
and Pydantic enterprise architecture models to evaluate
a proposed application before hypothetical integration.

The simulator creates a temporary architecture without
modifying the original input.

The endpoint returns:

- Baseline and simulated application priorities.
- Five normalized JEV dimension scores per application.
- Baseline and simulated migration priority scores.
- Migration priority delta.
- Baseline and simulated provisional readiness scores.
- Readiness score delta.
- Proposed application readiness.
- Supporting factors and missing-field warnings.

The readiness calculation uses the normalized quantum
vulnerability dimension without additional JEV calls.

Latest local verification:

| Metric | Result |
|---|---|
| Python regression tests | 118 passed |
| Fastify automated tests | 6 passed |
| Total targeted automated tests | 124 passed |
| TypeScript typecheck | Passed |
| TypeScript build | Passed |
| Live backend integration | HTTP 200 |
| Baseline readiness | 99.5 |
| Simulated readiness | 56.5 |
| Readiness delta | -43.0 |
| Proposed application readiness | 13.5 |

The live results were obtained using synthetic
application data.

The readiness formula remains provisional pending
confirmation of the official assessment scoring definition.

The existing QROS integration preview remains available.

For the complete JEV API contract, local setup, scoring
definitions, verification results, and known limitations,
see [Section 9 of the Simulation API README](../../SIMULATION_API_README.md#9-jev-integration-preview).

Group 1 frontend integration and staging verification
remain pending.
