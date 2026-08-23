"""Wire DTOs for the decision-service."""
from __future__ import annotations

from pydantic import BaseModel


class DecisionRequest(BaseModel):
    """A candidate-action ranking request."""

    action_type: str
    context: dict = {}


class DecisionFactor(BaseModel):
    """One named contribution to the score: what was observed, and what it cost."""

    code: str
    effect: float
    detail: str


class DecisionResponse(BaseModel):
    """The ranked candidate action with confidence and the reasoning behind it.

    `factors` is additive: existing callers read `confidence` and `rationale` and are unaffected.
    It exists so an audit reviewer can see WHICH fact carried a decision, rather than a sentence
    that could have been produced by any input.
    """

    action: str
    confidence: float
    rationale: str
    factors: list[DecisionFactor] = []