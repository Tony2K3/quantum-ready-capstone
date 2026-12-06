
import type { FastifyInstance } from "fastify";

const SIMULATION_SERVICE_URL =
  process.env.SIMULATION_SERVICE_URL ?? "http://127.0.0.1:8000";

export async function registerSimulationRoutes(app: FastifyInstance) {
  app.get("/api/simulations/scenarios", async (_request, reply) => {
    try {
      const response = await fetch(
        `${SIMULATION_SERVICE_URL}/api/simulations/scenarios`,
        { signal: AbortSignal.timeout(10000) }
      );

      const body = await response.json();
      return reply.code(response.status).send(body);
    } catch {
      return reply.code(502).send({
        error: "Simulation service unavailable",
      });
    }
  });

  app.post("/api/simulations", async (request, reply) => {
    try {
      const response = await fetch(
        `${SIMULATION_SERVICE_URL}/api/simulations`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(request.body),
          signal: AbortSignal.timeout(30000),
        }
      );

      const body = await response.json();
      return reply.code(response.status).send(body);
    } catch {
      return reply.code(502).send({
        error: "Simulation service unavailable",
      });
    }
  });

  app.post("/api/simulations/demo", async (_request, reply) => {
    try {
      const response = await fetch(
        `${SIMULATION_SERVICE_URL}/api/simulations/demo`,
        {
          method: "POST",
          signal: AbortSignal.timeout(30000),
        }
      );

      const body = await response.json();
      return reply.code(response.status).send(body);
    } catch {
      return reply.code(502).send({
        error: "Simulation service unavailable",
      });
    }
  });

  // Lightweight integration simulation preview
  app.post("/api/simulations/preview", async (request, reply) => {
    try {
      const response = await fetch(
        `${SIMULATION_SERVICE_URL}/api/simulations/preview`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify(request.body),
          signal: AbortSignal.timeout(10000),
        }
      );

      const body = await response.json();

      return reply.code(response.status).send(body);
    } catch (error) {
      app.log.error(
        { err: error },
        "Lightweight simulation preview failed"
      );

      return reply.code(502).send({
        error: "Simulation service unavailable",
      });
    }
  });

  // Incremental QROS scoring
  app.post("/api/simulations/incremental-score", async (request, reply) => {
    try {
      const response = await fetch(
        `${SIMULATION_SERVICE_URL}/api/simulations/incremental-score`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify(request.body),
          signal: AbortSignal.timeout(10000),
        }
      );

      const body = await response.json();
      return reply.code(response.status).send(body);
    } catch (error) {
      app.log.error(
        { err: error },
        "Incremental scoring request failed"
      );

      return reply.code(502).send({
        error: "Simulation service unavailable",
      });
    }
  });

  // Unified vendor integration preview with QROS scoring
  app.post("/api/simulations/integration-preview", async (request, reply) => {
    try {
      const response = await fetch(
        `${SIMULATION_SERVICE_URL}/api/simulations/integration-preview`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify(request.body),
          signal: AbortSignal.timeout(30000),
        }
      );

      const body = await response.json();

      return reply.code(response.status).send(body);
    } catch (error) {
      app.log.error(
        { err: error },
        "Unified integration preview request failed"
      );

      return reply.code(502).send({
        error: "Simulation service unavailable",
      });
    }
  });
    // JEV integration preview using shared roadmap scoring
  app.post(
    "/api/simulations/jev/integration-preview",
    async (request, reply) => {
      try {
        const response = await fetch(
          `${SIMULATION_SERVICE_URL}/api/simulations/jev/integration-preview`,
          {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
            },
            body: JSON.stringify(request.body),
            signal: AbortSignal.timeout(120000),
          }
        );

        const body = await response.json();

        return reply.code(response.status).send(body);
      } catch (error) {
        app.log.error(
          { err: error },
          "JEV integration preview request failed"
        );

        return reply.code(502).send({
          error: "JEV simulation service unavailable",
        });
      }
    }
  );
}
