"""Optional pybind11 extension loader and C++ market-core API."""
from __future__ import annotations

try:
    from autotrader import _native as _extension
except ImportError:  # Source-only installations remain usable without a C++ compiler.
    _extension = None


def available() -> bool:
    return _extension is not None


def version() -> str | None:
    return None if _extension is None else str(_extension.version())


def _require_extension():
    if _extension is None:
        raise RuntimeError("Native core is not built; see cpp/README.md")
    return _extension


def _construct(class_name: str, values: dict):
    instance = getattr(_require_extension(), class_name)()
    for name, value in values.items():
        setattr(instance, name, value)
    return instance


def book_imbalance(bid_sizes: list[int], ask_sizes: list[int]) -> float:
    return float(_require_extension().book_imbalance(bid_sizes, ask_sizes))


def quote_event(**values):
    return _construct("QuoteEvent", values)


def bar_event(**values):
    return _construct("BarEvent", values)


def signal_event(**values):
    return _construct("SignalEvent", values)


def order_parameters(**values):
    return _construct("OrderParameters", values)


def validate_quote(quote) -> None:
    _require_extension().validate_quote(quote)


def validate_bar(bar) -> None:
    _require_extension().validate_bar(bar)


def validate_signal(signal) -> None:
    _require_extension().validate_signal(signal)


def validate_order(order) -> None:
    _require_extension().validate_order(order)


def StreamProcessor(capacity: int = 4096):
    return _require_extension().StreamProcessor(capacity)
