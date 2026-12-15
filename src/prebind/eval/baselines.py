"""The systems that the two-agent design is compared with."""

from prebind.agents.extraction import extract
from prebind.agents.gaps import complete_risk_values, find_gaps
from prebind.agents.policy import evaluate
from prebind.eval.context import Context
from prebind.eval.metrics import CaseResult
from prebind.generator import Case
from prebind.llm.client import BadReply
from prebind.schemas.documents import DocumentInfo
from prebind.schemas.messages import ReferralReason, SubmissionPayload
from prebind.schemas.risk import Risk


def run_b0(case: Case, ctx: Context) -> CaseResult:
    """B0, single pass: extract once, then apply the rules, or refer if anything is missing.

    It uses the same extraction and gap checks as the full system, so any difference between
    them comes from the dialogue.
    """
    try:
        extraction, completion = extract(ctx.llm, case.documents)
    except BadReply as error:
        return CaseResult(
            system="b0",
            seed=case.seed,
            outcome="referral",
            referral_reason=ReferralReason.INVALID_AGENT_OUTPUT,
            calls=1,
            input_tokens=error.completion.input_tokens,
            output_tokens=error.completion.output_tokens,
            seconds=error.completion.seconds,
        )
    infos = tuple(DocumentInfo(**d.model_dump(exclude={"text"})) for d in case.documents)
    package = SubmissionPayload(documents=infos, assertions=extraction.assertions)
    gaps = find_gaps(package, ctx.checklist, ctx.controls.min_confidence, case.submitted_on)
    if gaps:
        passed = None
    else:
        risk = Risk.model_validate(complete_risk_values(package))
        passed = all(r.passed for r in evaluate(risk, ctx.appetite))
    return CaseResult(
        system="b0",
        seed=case.seed,
        outcome="referral" if passed is None else "quote" if passed else "decline",
        handoff=extraction.assertions,
        final=extraction.assertions,
        raised=tuple(g.field for g in gaps),
        calls=1,
        input_tokens=completion.input_tokens,
        output_tokens=completion.output_tokens,
        seconds=completion.seconds,
        rejected=extraction.rejected,
    )
