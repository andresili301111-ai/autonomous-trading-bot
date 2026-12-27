"""Private Cloudflare Python Worker entrypoint for strategy/risk evaluation."""
from __future__ import annotations

from collections.abc import Mapping
from workers import Response, WorkerEntrypoint

from engine_core import evaluate


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        # The Worker is intended to be called through a private Service Binding.
        # No public HTTP endpoint is required for engine operations.
        return Response("Not found", status=404)

    async def health(self) -> dict:
        return {"ready": True, "engine": "python-cloudflare-v1", "strategy": "sma-cross-5-20"}

    async def evaluate(self, payload: Mapping) -> dict:
        return evaluate(payload)
