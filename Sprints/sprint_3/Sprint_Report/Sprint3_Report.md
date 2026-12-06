# Sprint 3 Report – Quantum Ready

**Project:** Quantum Ready  
**Team Members:** Tony Cao, Peter Liu, Russell Habib  
**Sprint Period:** MM/DD/YYYY – MM/DD/YYYY

## YouTube Link of Sprint 3 Video

[Sprint 3 Demo](<YouTube link>)

## What's New (User Facing)

**Tony – Simulation, Decisioning & Quality (M1)**
- Users can simulate the impact of integrating new applications into their existing enterprise architecture.
- The simulator integrates JEV analysis to compare current and proposed architecture readiness.
- Users can evaluate proposed changes without modifying their existing architecture.
- Readiness and priority scores are calculated separately to support consistent decision-making.

**Peter – AI Reasoning & Roadmap Intelligence**
- 

**Russell – Connector & Integration**
- The chat assistant is now live in Control Tower on the Assessment page.
- Users sign in once through Control Tower, no separate chat login.
- The assistant can pull real architecture data from BlueDolphin and LeanIX through the MCP connector.
- Users can see and reopen their past chats.

## Work Summary (Developer Facing)

**Tony:**
During Sprint 3, I completed the simulator integration with JEV and the existing roadmap system ahead of schedule. I implemented the architecture preview workflow, readiness score normalization, and backend API integration while ensuring that readiness calculations do not affect application priority scores.
I also updated the API documentation, added regression tests, and collaborated with Russell on end-to-end testing. All 74 simulator unit tests passed locally, and I resolved the import formatting issues identified by GitHub Actions.
**Peter:**

**Russell:**

During sprint 3 I connected the chat bot to the Control Tower frontend so the assistant on the assessment page is live and uses Control Tower's sign in. I hooked the chat up to the mcp connector so it can answer questions using bluedolphin and leanix data instead of guessing, and it works with both anthropic and openai style llms. I also hardened the chat auth so it checks the users session and permissions before letting them chat, and added past chats to the ui. Last I did end to end testing with Tony, 56 new tests covering the chat, mcp, auth and roadmap/simulator data, plus lining up the ci with the aws setup.

## Unfinished Work

**Tony:**
- None for the planned Sprint 3 integration deliverables.

**Peter:**
- 

**Russell:**
- Didn't get to add the extra EAM tool to the MCP connector.

## Completed Issues/User Stories

**Tony:**
- Defined in Clickup

**Peter:**
- Defined in Clickup

**Russell:**
- Defined in Clickup

## Incomplete Issues/User Stories

**Tony:**
- None

**Peter:**
- 

**Russell:**
- 

## Code Files for Review

**Tony – <Area>**
**Tony – Simulation, Decisioning & Quality (M1)**

*Overview & Documentation*

- [README.md](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/README.md) – Overview of the simulation engine, architecture, features, and usage instructions.
- [SIMULATION_API_README.md](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/SIMULATION_API_README.md) – Simulator API documentation, endpoints, request and response formats, and integration examples.
- [SIMULATION_INTEGRATION.md](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/SIMULATION_INTEGRATION.md) – Technical documentation for integrating the simulator with the backend and Control Tower.

*1. Core Simulation Engine*

- [engine.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/engine.py) – Core simulation engine that evaluates current and proposed architecture configurations without modifying the original topology.
- [relationships.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/relationships.py) – Builds and manages architecture dependency relationships for simulation analysis.
- [scenarios.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/scenarios.py) – Defines and executes simulation scenarios to evaluate proposed architecture changes.
- [demo.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/demo.py) – Command-line demonstration of the simulation workflow, readiness scores, and risk comparisons.

*2. Application Integration & Incremental Scoring*

- [integration_preview.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/integration_preview.py) – Previews the impact of integrating new applications into an existing enterprise architecture.
- [incremental_scoring.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/incremental_scoring.py) – Calculates incremental readiness scores for proposed architecture changes.
- [lightweight.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/lightweight.py) – Provides a lightweight simulation workflow for evaluating proposed integrations.
- [vendor_converter.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/vendor_converter.py) – Converts vendor application information into topology nodes compatible with the simulation engine.

*3. JEV Integration & Roadmap Alignment*

- [jev_integration_preview.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/jev_integration_preview.py) – Integrates JEV analysis into the simulator, constructs proposed enterprise architectures, and compares current and proposed readiness and priority scores.
- [priority.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/roadmap/models/priority.py) – Shared roadmap priority model used by the simulator integration, keeping readiness and priority calculations separate.

*4. Backend API Integration*

- [api.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/api.py) – FastAPI endpoints for simulation scenarios, integration previews, incremental scoring, and JEV-based architecture analysis.
- [index.ts](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/api/src/index.ts) – Backend API entry point for service and route registration.
- [simulation.ts](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/api/src/simulation.ts) – Connects the Fastify backend to the Python simulation engine.
- [simulation.test.ts](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/api/test/simulation.test.ts) – Tests the TypeScript simulator API integration.

*5. Performance Benchmarking*

- [benchmark_simulation.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/benchmark_simulation.py) – Benchmarks simulation execution performance.
- [benchmark_full_scoring.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/benchmark_full_scoring.py) – Measures full scoring performance for architecture evaluation.
- [benchmark_concurrent.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/src/simulator/benchmark_concurrent.py) – Evaluates simulation performance under concurrent execution.

*6. Unit & Regression Testing*

- [test_engine.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/tests/simulator/test_engine.py) – Tests core simulation engine behavior and architecture evaluation.
- [test_relationships.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/tests/simulator/test_relationships.py) – Tests architecture dependency relationships.
- [test_scenarios.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/tests/simulator/test_scenarios.py) – Tests simulation scenario execution.
- [test_incremental_scoring.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/tests/simulator/test_incremental_scoring.py) – Validates incremental readiness score calculations.
- [test_integration_preview.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/tests/simulator/test_integration_preview.py) – Tests proposed application integration and architecture preview behavior.
- [test_lightweight_simulation.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/tests/simulator/test_lightweight_simulation.py) – Tests the lightweight simulation workflow.
- [test_vendor_converter.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/tests/simulator/test_vendor_converter.py) – Validates vendor application conversion into topology nodes.
- [test_api.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/tests/simulator/test_api.py) – Tests simulator API endpoints and response handling.
- [test_jev_api.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/tests/simulator/test_jev_api.py) – Tests JEV-related API functionality.
- [test_jev_integration_preview.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/tests/simulator/test_jev_integration_preview.py) – Tests JEV integration, readiness calculations, priority calculations, and proposed architecture generation.
- [requirements.txt](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/tests/simulator/requirements.txt) – Dependencies required for running the simulator test suite.

All 74 simulator unit tests passed locally. Additional cross-service testing was conducted in collaboration with Russell as part of the final integration milestone.

**Peter – <Area>**
- [file](<GitHub link>) – Description.

**Russell – Connector & Integration**

*Overview*
- [README.md](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/README.md) – How the four pieces fit together, commits, branches, and the order to apply the patches.

*1. Chat auth hardening*
- [DOCS.md](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/1-chat-auth-hardening/DOCS.md) – JWT verification rules, session re-check, config, and tests.
- [auth.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/1-chat-auth-hardening/decision-cortex/src/chat/auth.py) – Verifies Control Tower's session JWT locally, re-checks the session with apps/api `/v1/me`, and refuses unsafe auth configs.
- [config.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/1-chat-auth-hardening/decision-cortex/src/chat/config.py) – Chat settings: auth, LLM and tool environment variables.
- [README.md](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/1-chat-auth-hardening/decision-cortex/README.md) – decision-cortex README with the Auth, Assistant tools and Config sections.
- [test_auth.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/1-chat-auth-hardening/decision-cortex/tests/chat/test_auth.py) – Auth unit tests: forged, expired and revoked tokens, missing permissions, unsafe configs.
- [test_chat.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/1-chat-auth-hardening/decision-cortex/tests/chat/test_chat.py) – API-level tests: sign-in required, accepts apps/api's JWT.

*2. MCP integration*
- [DOCS.md](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/2-mcp-integration/DOCS.md) – How the chat assistant calls the MCP connector tools.
- [tools.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/2-mcp-integration/decision-cortex/src/chat/tools.py) – `McpToolBox`: calls the MCP server in-process with the same tool list and validation an MCP client gets.
- [base.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/2-mcp-integration/decision-cortex/src/chat/llm/base.py) – Provider-neutral tool loop with capped rounds and a forced final answer.
- [anthropic.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/2-mcp-integration/decision-cortex/src/chat/llm/anthropic.py) – Tool calling for the Anthropic Messages API.
- [openai_compat.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/2-mcp-integration/decision-cortex/src/chat/llm/openai_compat.py) – Tool calling for OpenAI-compatible APIs (OpenAI, Azure, Ollama, vLLM, etc.).
- [__init__.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/2-mcp-integration/decision-cortex/src/chat/llm/__init__.py) – Exports the new tool-calling types.
- [sessions.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/2-mcp-integration/decision-cortex/src/chat/sessions.py) – Chat turns run through the tool loop and return `tools_used`.
- [app.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/2-mcp-integration/decision-cortex/src/chat/app.py) – Passes the toolbox into the chat service.
- [test_tools.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/2-mcp-integration/decision-cortex/tests/chat/test_tools.py) – Unit tests for the toolbox and tool loop.

*3. Chat frontend integration*
- [DOCS.md](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/3-chat-frontend-integration/DOCS.md) – How the chat backend connects to the Control Tower UI.
- [route.ts](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/3-chat-frontend-integration/web/app/api/chat/%5B...path%5D/route.ts) – Server-side proxy: checks the `qi_session` cookie with apps/api, then forwards to decision-cortex with the JWT.
- [chat.ts](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/3-chat-frontend-integration/web/lib/chat.ts) – Browser chat client and types.
- [AssessmentAssistant.tsx](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/3-chat-frontend-integration/web/components/app/AssessmentAssistant.tsx) – Live assistant UI: chat history, suggested questions, reopening expired chats, and "Looked up..." tool lines.
- [page.tsx](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/3-chat-frontend-integration/web/app/dashboard/assessment/page.tsx) – Shows the assistant only to roles with `ai:invoke`.

*4. End-to-end testing 
- [DOCS.md](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/4-e2e-testing/DOCS.md) – The 56 new tests, where they go in the repo, and the AWS (Floci) CI alignment.
- [ai-chat.e2e.test.ts](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/4-e2e-testing/cross-service/ai-chat.e2e.test.ts) – Cross-service tests: real apps/api, real decision-cortex process, and the web chat proxy.
- [stack.ts](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/4-e2e-testing/cross-service/support/stack.ts) – Starts and tears down the full service stack for the E2E suite.
- [test_mcp_stdio.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/4-e2e-testing/decision-cortex/test_mcp_stdio.py) – MCP connector server tested over stdio.
- [test_chat_process.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/4-e2e-testing/decision-cortex/test_chat_process.py) – Chat backend tested as a running process.
- [scripted_llm.py](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/4-e2e-testing/decision-cortex/scripted_llm.py) – Scripted LLM stand-in so the E2E tests are deterministic.
- [roadmap.test.ts](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/4-e2e-testing/web-roadmap-simulator/roadmap.test.ts) – Roadmap prioritization and plan data tests.
- [simulator-scenarios.test.ts](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/4-e2e-testing/web-roadmap-simulator/simulator-scenarios.test.ts) – Simulator model and report tests.
- [ci.yml](https://github.com/Tony2K3/quantum-ready-capstone/blob/main/code/backend/russell%20sprint%203/4-e2e-testing/ci-aws/ci.yml) – CI workflow that runs the E2E job.

## Retrospective Summary

### Here's what went well:

**Tony:**
- Completed the planned simulator integration ahead of schedule.
- Successfully integrated JEV analysis with the simulator and roadmap system.
- Passed all 74 simulator unit tests.
- Collaborated effectively with Peter and Russell on integration and testing.

**Peter:**
- 

**Russell:**
- Good amount of work got done this sprint, still a little left to do.

### Here's what we'd like to improve:

**Tony:**
- Improve communication between the backend and frontend teams.
- Run CI checks earlier to catch issues before submitting pull requests.
- Improve documentation for future development and maintenance. 

**Peter:**
- 

**Russell:**
- Improve communication with the frontend team to understand their workflow better so it's easier to work together.
- Better CI.

### Here are changes we plan to implement in the next sprint:

**Tony:**
- Improve simulator performance and reliability.
- Expand regression test coverage and strengthen error handling.
- Refine the simulation workflow based on client feedback.
- Maintain and improve the existing integration as new features are introduced.

**Peter:**
- 

**Russell:**
- Add the EAM tool I missed this sprint.
- Better CI.
