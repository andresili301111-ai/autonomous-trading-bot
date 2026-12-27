# Native C++ core

This optional extension is deliberately small. Python remains the orchestrator;
C++ receives validated integer batches for pure numerical work only. It does not
own exchange connections, secrets, model promotion, risk policy, or orders.

Build from the repository root:

```bash
python -m pip install 'pybind11>=2.12' cmake
cmake -S cpp -B build/native
cmake --build build/native --config Release
python -c 'from autotrader.native import available, book_imbalance; print(available(), book_imbalance([8, 2], [3, 7]))'
```

The first primitive computes normalized order-book depth imbalance from
non-negative integer quantities. Inputs must use a consistent integer scale.
No float prices or order quantities cross this boundary. Extend the native core
only after profiling demonstrates a measurable benefit and Python/native
parity tests exist.
