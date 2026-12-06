
import json
import statistics
import time
import urllib.request

from test_integration_preview import make_scoring_payload

URL = "http://127.0.0.1:3001/api/simulations/integration-preview"
RUNS = 100

payload = make_scoring_payload(pqc=True)
data = json.dumps(payload).encode()

latencies = []
failures = 0

print(f"Running {RUNS} full QROS scoring requests...")

for i in range(RUNS):
    request = urllib.request.Request(
        URL,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    start = time.perf_counter()

    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            result = json.load(response)

        if (
            result.get("score_status") == "calculated"
            and result.get("estimated_score") is not None
        ):
            latencies.append(
                (time.perf_counter() - start) * 1000
            )
        else:
            failures += 1

    except Exception as error: # noqa: BLE001
        failures += 1
        print(f"Request {i + 1} failed: {error}")

if latencies:
    ordered = sorted(latencies)

    print("\n=== Full QROS Scoring Benchmark ===")
    print(f"Requests: {RUNS}")
    print(f"Successful: {len(latencies)}")
    print(f"Failed: {failures}")
    print(f"Average: {statistics.mean(latencies):.2f} ms")
    print(f"Median: {statistics.median(latencies):.2f} ms")
    print(f"Minimum: {min(latencies):.2f} ms")
    print(f"Maximum: {max(latencies):.2f} ms")
    print(f"P95: {ordered[int(len(ordered) * 0.95) - 1]:.2f} ms")
else:
    print("No successful requests.")
