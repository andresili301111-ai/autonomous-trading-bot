"""Microbenchmark for native C++ stream ingestion versus Python deque.

Run after building the extension:
    python benchmarks/native_stream_benchmark.py --events 100000
This measures local enqueue/drain throughput only, not exchange latency.
"""
from __future__ import annotations

import argparse
import time
from collections import deque

from autotrader.native import StreamProcessor, quote_event


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", type=int, default=100_000)
    args = parser.parse_args()
    if args.events < 1:
        parser.error("--events must be positive")

    event = quote_event(
        venue="benchmark", symbol="BTC/USDT", timestamp_ns=1_800_000_000_000_000_000,
        sequence=1, bid=100.0, ask=100.1, bid_size=5, ask_size=7,
    )

    native = StreamProcessor(args.events)
    start = time.perf_counter()
    for _ in range(args.events):
        native.push_quote(event)
    native.drain()
    native_seconds = time.perf_counter() - start

    python_queue = deque()
    start = time.perf_counter()
    for _ in range(args.events):
        python_queue.append(event)
    while python_queue:
        python_queue.popleft()
    python_seconds = time.perf_counter() - start

    print(f"events={args.events}")
    print(f"native_enqueue_drain_seconds={native_seconds:.6f}")
    print(f"native_events_per_second={args.events / native_seconds:.0f}")
    print(f"python_deque_seconds={python_seconds:.6f}")
    print(f"python_events_per_second={args.events / python_seconds:.0f}")
    print("Note: includes Python/C++ binding overhead; not an exchange/network benchmark.")


if __name__ == "__main__":
    main()
