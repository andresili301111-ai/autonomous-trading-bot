"""Model lifecycle contracts with explicit validation/promotion boundaries."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class ModelCandidate:
    model_id: str
    artifact_digest: str
    training_data_end: str
    validation_score: float


@dataclass(frozen=True, slots=True)
class ModelHealth:
    model_id: str
    healthy: bool
    reason: str


class InferenceModel(Protocol):
    model_id: str
    def predict(self, features: Mapping[str, float]) -> Mapping[str, float]: ...


class ModelValidator(Protocol):
    def validate(self, candidate: ModelCandidate) -> ModelHealth: ...

