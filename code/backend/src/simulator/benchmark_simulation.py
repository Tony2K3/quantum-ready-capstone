import json
import statistics
import time
import urllib.request

URL = "http://127.0.0.1:3001/api/simulations/integration-preview"
RUNS = 100

payload = {
    "baseline_score": 80,
    "existing_node_ids": ["edge-gw-01"],
    "node_id": "vendor-01",
    "integration": {
        "name": "Benchmark Vendor",
        "integration_type": "API Service",
        "connected_to": ["edge-gw-01"],
        "pqc_supported": True,
        "encryption": "ML-KEM-768",
        "tls_version": "1.3",
        "crypto_agility": True,
        "migration_plan": True,
    },
    "node_details": {},
}

latencies = []
failures = 0

print(f"Running {RUNS} simulation requests...")

for i in range(RUNS):
    request = urllib.request.Request(
        URL,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    start = time.perf_counter()

    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            result = json.load(response)

            if (
                response.status == 200
                and result.get("node_validation_status")
                == "insufficient_data"
            ):
                latency = (time.perf_counter() - start) * 1000
                latencies.append(latency)
            else:
                failures += 1

    except Exception as error: # noqa: BLE001
        failures += 1
        print(f"Request {i + 1} failed: {error}")

if latencies:
    sorted_latencies = sorted(latencies)

    print("\n=== Simulation Benchmark Results ===")
    print(f"Requests: {RUNS}")
    print(f"Successful: {len(latencies)}")
    print(f"Failed: {failures}")
    print(f"Average: {statistics.mean(latencies):.2f} ms")
    print(f"Median: {statistics.median(latencies):.2f} ms")
    print(f"Minimum: {min(latencies):.2f} ms")
    print(f"Maximum: {max(latencies):.2f} ms")
    print(
        f"P95: {sorted_latencies[int(len(latencies) * 0.95) - 1]:.2f} ms"
    )
else:
    print("No successful requests.")