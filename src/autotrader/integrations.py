"""Catalog of optional upstream engines and their intended integration boundaries.

No upstream source is vendored here. Integrations are optional and must be
implemented behind these boundaries after compatibility and license review.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class IntegrationRole(str, Enum):
    EVENT_DRIVEN_ENGINE = "event-driven-engine"
    BROKER_GATEWAY = "broker-gateway"
    RESEARCH_BACKTEST_ENGINE = "research-backtest-engine"


@dataclass(frozen=True, slots=True)
class UpstreamProject:
    name: str
    repository: str
    license_id: str
    role: IntegrationRole
    integration_mode: str
    status: str
    rationale: str


UPSTREAM_PROJECTS: tuple[UpstreamProject, ...] = (
    UpstreamProject(
        name="NautilusTrader",
        repository="https://github.com/nautechsystems/nautilus_trader",
        license_id="LGPL-3.0",
        role=IntegrationRole.EVENT_DRIVEN_ENGINE,
        integration_mode="Optional external engine adapter; no source vendoring.",
        status="RESEARCHED_NOT_CONNECTED",
        rationale=(
            "Rust-native deterministic event-driven core with Python strategy "
            "orchestration. Strong candidate for a later event-engine backend."
        ),
    ),
    UpstreamProject(
        name="VeighNa (vn.py)",
        repository="https://github.com/vnpy/vnpy",
        license_id="MIT",
        role=IntegrationRole.BROKER_GATEWAY,
        integration_mode="Optional gateway adapter; each gateway is reviewed separately.",
        status="RESEARCHED_NOT_CONNECTED",
        rationale=(
            "Python trading framework with gateway ecosystem, strategy modules, "
            "and local paper-trading capabilities. Broker connectivity is not enabled."
        ),
    ),
    UpstreamProject(
        name="QuantConnect LEAN",
        repository="https://github.com/QuantConnect/Lean",
        license_id="Apache-2.0",
        role=IntegrationRole.RESEARCH_BACKTEST_ENGINE,
        integration_mode="External process/service adapter considered; no C# code copied.",
        status="RESEARCHED_NOT_CONNECTED",
        rationale=(
            "Multi-asset algorithmic trading engine with Python and C# support. "
            "Its C# runtime and data model make a clean boundary preferable to copying."
        ),
    ),
)


def get_upstream_project(name: str) -> UpstreamProject:
    """Find a reviewed upstream project by its display name."""
    normalized = name.casefold().strip()
    for project in UPSTREAM_PROJECTS:
        if project.name.casefold() == normalized:
            return project
    raise KeyError(f"Unknown upstream project: {name}")
