# Native C++ Core

Python remains the system orchestrator and owns exchange I/O, strategy/ML, independent risk authorization, persistence, and order execution. The C++17 module is an optional low-level market-data and event-processing component.

## Reused upstream components

- pybind11 (BSD-style): Python/C++ bindings.
- CCXT remains the upstream exchange API implementation in the Python layer.
- Hummingbot is an architecture reference only; no framework-coupled connector source is copied into this repository.

## Implemented native surface

- Typed QuoteEvent, SignalEvent, and OrderParameters structures.
- Validation for event timestamps, sequence IDs, finite prices/quantities, quote spread sanity, signal confidence and side.
- Structural order checks, including positive finite quantity/price, supported side/position side, leverage capped at 2x, and directionally consistent optional stop-loss/take-profit prices.
- Thread-safe bounded StreamProcessor queue with single-event and batched quote/signal ingestion, backpressure, bounded drain, and dropped-event accounting.
- Existing integer order-book depth imbalance primitive.

The native checks are structural preflight checks only. They do not replace the independent Python PortfolioRiskPolicy, venue precision/lot-size checks, capability checks, account-state checks, or exchange-side stop orders. The processor is in-memory and is not a durable event broker.

## Build and test

```bash
python -m pip install -e ".[dev,native]"
cmake -S cpp -B build/native -DCMAKE_BUILD_TYPE=Release
cmake --build build/native --config Release --parallel 2
python -m pytest -q
python benchmarks/native_stream_benchmark.py --events 100000
```

The benchmark compares local native queue ingestion/drain with Python deque operations and includes Python/C++ binding overhead. It is not a market-data network latency or exchange execution benchmark. Record results on target hardware before deciding whether more logic belongs in C++.
