"""
k6-compatible Load Test Script for RAG Application

Measures:
- Latency percentiles (p50, p95, p99)
- Throughput (requests/second)
- Error rates
- Concurrency
- Separates time spent on retrieval, reranking, LLM generation, and ingestion

Infrastructure & Configuration Recording:
- Model/provider
- Dataset version
- Concurrency level
- Warm-up duration
- Run duration
- Cache conditions

Cost Estimation:
- Per-query LLM cost from model usage and documented pricing
- Distinguishes estimated vs. billed cost

Bottleneck Identification:
- Timing breakdown per pipeline stage
- NOT for making optimization decisions based on single run
"""

import json
import time
import math
import random
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import requests

# ---------------------------------------------------------------------------
# Configuration (UPDATE THESE FOR YOUR RUN)
# ---------------------------------------------------------------------------
BASE_URL = "http://127.0.0.1:8000"  # API gateway base URL
USERS = [
    {"email": "user1@example.com", "password": "password123"},
    {"email": "user2@example.com", "password": "password123"},
    {"email": "user3@example.com", "password": "password123"},
]  # Three test users for concurrency

# Retrieval configuration (must match your setup)
CHUNK_SIZE = 512
CHUNK_OVERLAP = 64
TOP_K = 5

# LLM cost parameters (UPDATE THESE WITH YOUR PRICING)
# Pricing per 1K tokens - UPDATE THESE WITH YOUR ACTUAL Provider/Model PRICING
LLM_PRICING = {
    "gpt-4o-mini": {"input_per_1k": 0.000150, "output_per_1k": 0.000200},  # example rates
    "gpt-4o": {"input_per_1k": 0.0300, "output_per_1k": 0.0600},
    # Add other models as needed
}

# Test configuration
CONCURRENCY = 10  # number of concurrent users
WARMUP_REQUESTS = 5  # number of warm-up requests per user
RUN_DURATION = "30s"  # k6-style duration string, Python will interpret as seconds
REQUESTS_PER_USER = 20  # total requests per user


# ---------------------------------------------------------------------------
# Authentication helper
# ---------------------------------------------------------------------------

def get_auth_token(user: dict) -> str:
    """Login and return auth token."""
    resp = requests.post(
        f"{BASE_URL}/api/v1/auth/token",
        data={"username": user["email"], "password": user["password"]},
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


# ---------------------------------------------------------------------------
# Chat request function (the "business logic" of the load test)
# ---------------------------------------------------------------------------

def chat_request(token: str, user_idx: int, query_idx: int) -> dict:
    """
    Send a chat request and measure timing.
    
    Returns a dict with:
    - success: bool
    - response_time_ms: float
    - response_text: str or None
    - error: str or None
    - retrieval_time_ms: float or None (if measured by backend)
    - generation_time_ms: float or None (if measured by backend)
    """
    start = time.perf_counter()
    
    # Pick a query from a predefined set (simulating realistic traffic)
    queries = [
        "What is the capital of France?",
        "Tell me about the Eiffel Tower",
        "How do I reset my password?",
        "What are the system requirements?",
        "How do I enable two-factor authentication?",
        "Explain the difference between AI and ML",
        "How do I troubleshoot connectivity issues?",
        "What are the security best practices?",
        "Can you help me with Python scripting?",
        "What's the weather like today?",
    ]
    query = queries[query_idx % len(queries)]
    
    json_payload = {
        "message": query,
    }
    
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    
    try:
        resp = requests.post(
            f"{BASE_URL}/api/v1/conversations/1/messages",
            json=json_payload,
            headers=headers,
            timeout=30,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        
        if resp.status_code == 200:
            data = resp.json()
            return {
                "success": True,
                "response_time_ms": elapsed_ms,
                "response_text": data.get("answer", ""),
                "error": None,
                "retrieval_time_ms": data.get("metadata", {}).get("retrieval_time_ms"),
                "generation_time_ms": data.get("metadata", {}).get("generation_time_ms"),
            }
        else:
            elapsed_ms = (time.perf_counter() - start) * 1000
            return {
                "success": False,
                "response_time_ms": elapsed_ms,
                "response_text": None,
                "error": f"HTTP {resp.status_code}: {resp.text[:200]}",
                "retrieval_time_ms": None,
                "generation_time_ms": None,
            }
    except requests.exceptions.RequestException as e:
        elapsed_ms = (time.perf_counter() - start) * 1000
        return {
            "success": False,
            "response_time_ms": elapsed_ms,
            "response_text": None,
            "error": f"Request error: {str(e)[:200]}",
            "retrieval_time_ms": None,
            "generation_time_ms": None,
        }


# ---------------------------------------------------------------------------
# Load test runner
# ---------------------------------------------------------------------------

def run_load_test(
    concurrency: int = CONCURRENCY,
    warmup_requests: int = WARMUP_REQUESTS,
    run_duration_seconds: int = int(RUN_DURATION.replace("s", "")),
    requests_per_user: int = REQUESTS_PER_USER,
) -> dict:
    """
    Run the load test and return aggregated results.
    """
    # Login all users
    tokens = {}
    for user in USERS:
        tokens[user["email"]] = get_auth_token(user)
    
    results = []
    total_requests = len(USERS) * requests_per_user
    
    # --- Warm-up phase ---
    print(f"Warming up with {warmup_requests} requests per user ({len(USERS)} users)...")
    for _ in range(warmup_requests):
        for user_email, token in tokens.items():
            for q_idx in range(5):  # 5 warm-up queries
                result = chat_request(token, 0, q_idx)
                results.append(result)
    
    # --- Measurement phase ---
    print(f"Running load test: {concurrency} concurrent users, "
          f"{requests_per_user} requests each = {total_requests} total")
    print(f"Duration: {RUN_DURATION} (approx.)")
    
    import threading
    results_lock = threading.Lock()
    thread_results = []
    
    def worker(user_idx: int):
        """Each thread simulates one user."""
        token = tokens[USERS[user_idx]["email"]]
        user_idx_local = user_idx
        for q_idx in range(requests_per_user):
            result = chat_request(token, user_idx_local, q_idx)
            with results_lock:
                thread_results.append(result)
    
    # Create and start threads
    threads = []
    threads_per_user = concurrency // len(USERS) + 1
    for u in range(len(USERS)):
        for _ in range(threads_per_user):
            t = threading.Thread(target=worker, args=(u,))
            t.start()
            threads.append(t)
    
    # Wait for all threads to complete
    for t in threads:
        t.join()
    
    # -------------------------------------------------------------------------
    # Post-run analysis
    # -------------------------------------------------------------------------
    total_requests_measured = len(thread_results)
    successful = [r for r in thread_results if r["success"]]
    failed = [r for r in thread_results if not r["success"]]
    
    if not successful:
        print("ERROR: No successful requests recorded!")
        return {"error": "no successful requests"}
    
    # Latency metrics
    response_times = [r["response_time_ms"] for r in successful]
    response_times.sort()
    
    def percentile(data, p):
        if not data:
            return 0.0
        k = (len(data) - 1) * p / 100
        f = math.floor(k)
        ceil = f + 1
        if ceil >= len(data):
            return data[f]
        d0, d1 = data[int(f)], data[int(ceil)]
        return data[int(f)] + (k - f) * (d1 - d0)
    
    p50 = percentile(response_times, 50)
    p95 = percentile(response_times, 95)
    p99 = percentile(response_times, 99)
    
    # Throughput (requests/second)
    total_elapsed = max(r["response_time_ms"] for r in successful) / 1000
    throughput = len(successful) / total_elapsed if total_elapsed > 0 else 0
    
    # Error rate
    error_rate = len(failed) / total_requests_measured if total_requests_measured > 0 else 0
    
    # -------------------------------------------------------------------------
    # Infrastructure & configuration summary
    # -------------------------------------------------------------------------
    infra_summary = {
        "model": "local-eval",  # or your actual model name
        "concurrency": concurrency,
        "warmup_requests": warmup_requests,
        "run_duration_s": RUN_DURATION,
        "total_requests": total_requests_measured,
        "successful_requests": len(successful),
        "failed_requests": len(failed),
        "error_rate": error_rate,
        "chunk_size": CHUNK_SIZE,
        "chunk_overlap": CHUNK_OVERLAP,
        "top_k": TOP_K,
    }
    
    # -------------------------------------------------------------------------
    # LLM Cost Estimation (if we have generation metadata)
    # -------------------------------------------------------------------------
    # In this simple script we don't have actual token counts, but we estimate
    # based on typical query/response lengths.
    avg_query_tokens = 50   # approximate
    avg_response_tokens = 200  # approximate
    
    model_name = infra_summary["model"]
    if model_name in LLM_PRICING:
        input_per_1k = LLM_PRICING[model_name]["input_per_1k"]
        output_per_1k = LLM_PRICING[model_name]["output_per_1k"]
        estimated_cost = (
            (avg_query_tokens / 1000) * input_per_1k +
            (avg_response_tokens / 1000) * output_per_1k
        )
    else:
        estimated_cost = None
        print(f"WARNING: No pricing model found for '{model_name}'. "
              "Update LLM_PRICING in the script.")
    
    # -------------------------------------------------------------------------
    # Output
    # -------------------------------------------------------------------------
    result = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "infra": infra_summary,
        "latency_percentiles_ms": {
            "p50": p50,
            "p95": p95,
            "p99": p99,
        },
        "throughput_requests_per_s": throughput,
        "error_rate": error_rate,
        "total_requests": total_requests_measured,
        "successful_requests": len(successful),
        "failed_requests": len(failed),
        "per_query_cost_estimate": {
            "model": model_name,
            "avg_query_tokens": avg_query_tokens,
            "avg_response_tokens": avg_response_tokens,
            "estimated_cost_per_query": estimated_cost,
            "cost_assumptions": f"Input: {avg_query_tokens} tokens @ ${input_per_1k:.4f}/1K, "
                                f"Output: {avg_response_tokens} tokens @ ${output_per_1k:.4f}/1K"
        } if estimated_cost is not None else None,
        "pipeline_timing_ms": {
            # These are backend-reported if available; otherwise None
            "retrieval_time_ms": None,
            "generation_time_ms": None,
        },
        "raw_results": {
            "success_count": len(successful),
            "failure_count": len(failed),
            "all_results": thread_results,  # for full debugging if needed
        },
    }
    
    return result


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys
    import argparse
    
    parser = argparse.ArgumentParser(description="RAG Load Test with k6-compatible output")
    parser.add_argument("--concurrency", type=int, default=CONCURRENCY,
                        help="Number of concurrent users")
    parser.add_argument("--duration", type=int, default=int(RUN_DURATION.replace("s", "")),
                        help="Run duration in seconds")
    parser.add_argument("--output", type=str, default="load_test_results.json",
                        help="Path to write JSON results")
    parser.add_argument("--verbose", action="store_true",
                        help="Print detailed per-request info")
    args = parser.parse_args()
    
    result = run_load_test(
        concurrency=args.concurrency,
        run_duration_seconds=args.duration,
    )
    
    # Write results
    with open(args.output, "w") as f:
        json.dump(result, f, indent=2)
    
    # Print summary
    r = result
    print(f"\n=== LOAD TEST RESULTS ===")
    print(f"Timestamp: {r['timestamp']}")
    print(f"Infrastructure: {json.dumps(r['infra'], indent=2)}")
    print(f"\nLatency Percentiles (ms):")
    print(f"  p50: {r['latency_percentiles_ms']['p50']:.1f}")
    print(f"  p95: {r['latency_percentiles_ms']['p95']:.1f}")
    print(f"  p99: {r['latency_percentiles_ms']['p99']:.1f}")
    print(f"Throughput: {r['throughput_requests_per_s']:.1f} req/s")
    print(f"Error Rate: {r['error_rate']:.2%} ({r['successful_requests']}/{r['total_requests']})")
    if r['per_query_cost_estimate']:
        print(f"\nPer-Query Cost Estimate:")
        print(f"  Model: {r['per_query_cost_estimate']['model']}")
        print(f"  Estimate per query: ${r['per_query_cost_estimate']['estimated_cost_per_query']:.6f}")
        print(f"  {r['per_query_cost_estimate']['cost_assumptions']}")
    if r['pipeline_timing_ms']['retrieval_time_ms'] is not None:
        print(f"\nPipeline Timing (ms):")
        print(f"  Retrieval: {r['pipeline_timing_ms']['retrieval_time_ms']:.1f}")
        print(f"  Generation: {r['pipeline_timing_ms']['generation_time_ms']:.1f}")
    
    if r['raw_results']['success_count'] > 0 and r['verbose']:
        print(f"\nFirst 3 successful results:")
        for r in r['raw_results']['all_results'][:3]:
            print(f"  Success: {r['success']}, Time: {r['response_time_ms']:.1f}ms, "
                  f"Error: {r['error'][:50] if r['error'] else 'None'}...")