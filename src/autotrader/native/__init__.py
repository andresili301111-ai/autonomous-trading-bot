"""Optional pybind11 extension loader and safe availability probe."""
from __future__ import annotations

try:
    from autotrader import _native as _extension
except ImportError:  # Source-only installations remain usable without a C++ compiler.
    _extension = None


def available() -> bool:
    return _extension is not None


def version() -> str | None:
    return None if _extension is None else str(_extension.version())


def book_imbalance(bid_sizes: list[int], ask_sizes: list[int]) -> float:
    if _extension is None:
        raise RuntimeError('Native core is not built; see cpp/README.md')
    return float(_extension.book_imbalance(bid_sizes, ask_sizes))

