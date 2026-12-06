
import json
import statistics
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from test_integration_preview import make_scoring_payload

URL = "http://127.0.0.1:3001/api/simulations/integration-preview"

TOTAL_REQUESTS = 100
CONCURRENCY_LEVELS = [1, 10, 25, 50]

payload = make_scoring_payload(pqc=True)
request_data = json.dumps(payload).encode("utf-8")


def send_request():
    request = urllib.request.Request(
        URL,
        data=request_data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    start = time.perf_counter()

    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            result = json.load(response)
            status = response.status

        latency_ms = (time.perf_counter() - start) * 1000

        success = (
            status == 200
            and result.get("score_status") == "calculated"
            and result.get("estimated_score") is not None
        )

        return success, latency_ms, None

    except Exception as error: # noqa: BLE001
        latency_ms = (time.perf_counter() - start) * 1000
        return False, latency_ms, str(error)


def benchmark(concurrency):
    print(
        f"\nRunning {TOTAL_REQUESTS} requests "
        f"with concurrency={concurrency}..."
    )

    latencies = []
    failures = []

    start = time.perf_counter()

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [
            executor.submit(send_request)
            for _ in range(TOTAL_REQUESTS)
        ]

        for future in as_completed(futures):
            success, latency, error = future.result()

            if success:
                latencies.append(latency)
            else:
                failures.append(error or "Unexpected API response")

    total_time = time.perf_counter() - start
    throughput = TOTAL_REQUESTS / total_time

    print(f"Successful: {len(latencies)}")
    print(f"Failed: {len(failures)}")
    print(f"Total time: {total_time:.2f} s")
    print(f"Throughput: {throughput:.2f} requests/sec")

    if latencies:
        ordered = sorted(latencies)
        p95_index = max(
            0,
            int(len(ordered) * 0.95 + 0.999999) - 1
        )

        print(
            f"Average latency: "
            f"{statistics.mean(latencies):.2f} ms"
        )
        print(
            f"Median latency: "
            f"{statistics.median(latencies):.2f} ms"
        )
        print(
            f"P95 latency: "
            f"{ordered[p95_index]:.2f} ms"
        )
        print(
            f"Maximum latency: "
            f"{max(latencies):.2f} ms"
        )

    if failures:
        print("Sample errors:")
        for error in failures[:3]:
            print(f"  - {error}")


if __name__ == "__main__":
    print("=== QROS Concurrent Load Benchmark ===")

    for level in CONCURRENCY_LEVELS:
        benchmark(level)

    print("\nBenchmark completed.")
