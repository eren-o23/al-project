"""The appetite rules engine. The model never decides appetite; this does."""

from prebind.schemas.configs import Appetite
from prebind.schemas.messages import RuleResult
from prebind.schemas.risk import Risk


def evaluate(risk: Risk, appetite: Appetite) -> tuple[RuleResult, ...]:
    """One result per rule in `appetite.yaml`, passed or not, so every decision is explained."""
    claims, total = len(risk.claims_history), sum(c.amount for c in risk.claims_history)
    absent = set(appetite.required_security) - set(risk.security_measures)
    checks = [
        (
            "accepted_occupancies",
            risk.occupancy in appetite.accepted_occupancies,
            f"Occupancy is {risk.occupancy}",
        ),
        (
            "accepted_construction",
            risk.construction in appetite.accepted_construction,
            f"Construction is {risk.construction}",
        ),
        (
            "max_sum_insured",
            risk.sum_insured <= appetite.max_sum_insured,
            f"£{risk.sum_insured:,} against a limit of £{appetite.max_sum_insured:,}",
        ),
        (
            "min_year_built",
            risk.year_built >= appetite.min_year_built,
            f"Built in {risk.year_built}; the earliest accepted is {appetite.min_year_built}",
        ),
        (
            "required_security",
            not absent,
            f"Missing: {', '.join(sorted(absent))}" if absent else "All required measures present",
        ),
        (
            "sprinklers_required_above",
            risk.sprinklers or risk.sum_insured <= appetite.sprinklers_required_above,
            f"Sprinklers {'fitted' if risk.sprinklers else 'not fitted'}; "
            f"required above £{appetite.sprinklers_required_above:,}",
        ),
        (
            "max_claims",
            claims <= appetite.max_claims,
            f"{claims} claims against a limit of {appetite.max_claims}",
        ),
        (
            "max_claims_total",
            total <= appetite.max_claims_total,
            f"£{total:,} claimed against a limit of £{appetite.max_claims_total:,}",
        ),
    ]
    return tuple(RuleResult(rule=r, passed=p, detail=d) for r, p, d in checks)
