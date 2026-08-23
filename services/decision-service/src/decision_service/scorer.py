"""Decision context (CDC section 4.5): rank a candidate action with a confidence value.

Deterministic by design - this sits in front of the safety core, and a scorer that answered
differently on two identical inputs would make the whole chain unreproducible.

WHAT CHANGED AND WHY
--------------------
The first version returned 0.9 for a catalogued action, minus 0.3 without a verified identity, and
0.2 otherwise, with one of two fixed sentences as its rationale. That is a lookup table, and its
"rationale" explained nothing: an audit row saying "catalogued action with sufficient context"
does not tell a reviewer which fact carried the decision.

Confidence is now the product of named FACTORS, each of which records what it saw and what it did.
Two consequences that matter:

  * **Entity completeness is scored.** Each action declares the payload fields it cannot be
    executed without. `EXECUTE_PAYMENT` with no amount is not a confident payment request - it is
    an under-specified one, and the honest response is to score it down so the caller is asked
    rather than escalated for a policy reason that misdescribes the problem.
  * **The rationale is assembled from the factors that actually fired**, so it names the reason.

This remains a scorer, NOT a gate. Policy issues the binding verdict; a high score here never
authorizes anything, and a low one asks a human instead of forcing an answer.
"""
from __future__ import annotations

from dataclasses import dataclass, field

KNOWN_ACTIONS = frozenset(
    {
        "EXECUTE_PAYMENT",
        "PAYMENT_DEFERRAL",
        "UNBLOCK_SIM",
        "REPLACE_SIM",
        "REACTIVATE_SIM",
        "TOP_UP",
        "CHANGE_PLAN",
        "ACTIVATE_ROAMING",
        "OPEN_DISPUTE",
        "ACTIVATE_LINE",
    }
)

# The payload fields an action is meaningless without. This is the structured-entity contract:
# the decision context knows what each intent must carry, so a half-captured request scores as
# incomplete instead of sailing through to policy and failing there for the wrong reason.
REQUIRED_ENTITIES: dict[str, tuple[str, ...]] = {
    "EXECUTE_PAYMENT": ("amount",),
    "TOP_UP": ("amount",),
    "PAYMENT_DEFERRAL": ("requested_days",),
    "CHANGE_PLAN": ("plan_code",),
    "ACTIVATE_ROAMING": ("enable",),
    "OPEN_DISPUTE": ("reason_code",),
    "REPLACE_SIM": (),
    "UNBLOCK_SIM": (),
    "REACTIVATE_SIM": (),
    "ACTIVATE_LINE": (),
}

BASE_CONFIDENCE = 0.9
UNKNOWN_ACTION_CONFIDENCE = 0.2

# Each penalty is the confidence cost of one adverse fact. They accumulate, so a request that is
# both unverified and under-specified scores below either alone - which is correct: it is worse.
PENALTY_UNVERIFIED = 0.30
PENALTY_MISSING_ENTITY = 0.25
PENALTY_FRAUD_FLAG = 0.40
PENALTY_FRUSTRATION = 0.15
PENALTY_CLARIFICATION_STRUGGLE = 0.15

# Three failed clarifications means the request was never understood, whatever the payload says.
CLARIFICATION_STRUGGLE_AT = 3


@dataclass(frozen=True)
class Factor:
    """One named contribution to the score: what was observed, and what it cost."""

    code: str
    effect: float           # negative lowers confidence; 0.0 records an observation only
    detail: str


@dataclass(frozen=True)
class Decision:
    """A candidate action ranked with a confidence, a rationale, and its reasoning."""

    action: str
    confidence: float
    rationale: str
    factors: list[Factor] = field(default_factory=list)


def missing_entities(action_type: str, context: dict) -> list[str]:
    """Required payload fields this request does not carry.

    A field present but None/empty counts as missing; `False` and `0` do not, because "roaming
    off" and "zero" are answers. That distinction is the whole reason this is not `if not value`.
    """
    missing = []
    for name in REQUIRED_ENTITIES.get(action_type, ()):
        value = context.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            missing.append(name)
    return missing


def _collect_factors(action_type: str, context: dict) -> list[Factor]:
    """Every adverse or notable fact about this request, in reporting order."""
    factors: list[Factor] = []

    if not context.get("identity_verified", False):
        factors.append(Factor(
            "IDENTITY_UNVERIFIED", -PENALTY_UNVERIFIED, "caller identity is not verified"
        ))

    absent = missing_entities(action_type, context)
    if absent:
        factors.append(Factor(
            "ENTITIES_MISSING",
            -PENALTY_MISSING_ENTITY,
            f"request is missing {', '.join(absent)}",
        ))

    if context.get("fraud_suspected", False):
        factors.append(Factor(
            "FRAUD_FLAG", -PENALTY_FRAUD_FLAG, "the account carries a fraud flag"
        ))

    if context.get("frustration", False):
        factors.append(Factor(
            "FRUSTRATION", -PENALTY_FRUSTRATION, "the caller is showing sustained frustration"
        ))

    attempts = int(context.get("clarification_attempts") or 0)
    if attempts >= CLARIFICATION_STRUGGLE_AT:
        factors.append(Factor(
            "CLARIFICATION_STRUGGLE",
            -PENALTY_CLARIFICATION_STRUGGLE,
            f"the request needed {attempts} clarification attempts",
        ))

    if context.get("is_vip", False):
        # Recorded, never scored. VIP status must not buy a higher confidence - it is a routing
        # and tone signal, and letting it move the number would be a fairness bug wearing a
        # business-rule costume.
        factors.append(Factor("VIP", 0.0, "VIP account (recorded, does not affect scoring)"))

    return factors


def _rationale(action_type: str, confidence: float, factors: list[Factor]) -> str:
    """A sentence that names the reasons, assembled from the factors that actually fired."""
    adverse = [f for f in factors if f.effect < 0]
    if not adverse:
        return f"{action_type} is catalogued and fully specified for a verified caller"
    reasons = "; ".join(f.detail for f in adverse)
    verb = "scored down" if confidence > 0 else "rejected"
    return f"{action_type} {verb} because {reasons}"


def recommend(action_type: str, context: dict) -> Decision:
    """Return a candidate action + confidence for ``action_type`` given ``context``."""
    if action_type not in KNOWN_ACTIONS:
        return Decision(
            action=action_type,
            confidence=UNKNOWN_ACTION_CONFIDENCE,
            rationale=f"'{action_type}' is not in the action catalogue",
            factors=[Factor("UNKNOWN_ACTION", 0.0, "action is not catalogued")],
        )

    factors = _collect_factors(action_type, context)
    confidence = max(0.0, BASE_CONFIDENCE + sum(f.effect for f in factors))
    confidence = round(confidence, 2)
    return Decision(
        action=action_type,
        confidence=confidence,
        rationale=_rationale(action_type, confidence, factors),
        factors=factors,
    )
