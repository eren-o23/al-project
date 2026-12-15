"""Finds what code can be certain is wrong with a package. No model involved."""

from datetime import date

from prebind.schemas.configs import Checklist
from prebind.schemas.documents import DocumentKind
from prebind.schemas.messages import (
    ClarificationItem,
    Issue,
    SubmissionPayload,
    distinct_values,
)


def find_gaps(
    package: SubmissionPayload, checklist: Checklist, min_confidence: float, today: date
) -> list[ClarificationItem]:
    stale = {
        d.doc_id
        for d in package.documents
        if d.kind is DocumentKind.SURVEY
        and d.dated
        and (today - d.dated).days > checklist.max_survey_age_days
    }
    gaps = []
    for field in checklist.required_fields:
        found = [a for a in package.assertions if a.field is field]
        if not found:
            issue, detail = Issue.MISSING, "No document states this."
        elif distinct_values(found) > 1:
            issue, detail = Issue.CONFLICT, "The documents give different values."
        elif all(a.citation.doc_id in stale for a in found):
            issue, detail = Issue.STALE, "The only source is an out-of-date survey."
        elif max(a.confidence for a in found) < min_confidence:
            issue, detail = Issue.LOW_CONFIDENCE, "The value is uncertain."
        else:
            continue
        evidence = tuple(a.citation for a in found)
        gaps.append(ClarificationItem(field=field, issue=issue, detail=detail, evidence=evidence))
    return gaps


def complete_risk_values(package: SubmissionPayload) -> dict[str, object]:
    """One value per field, for a package that `find_gaps` has passed."""
    return {a.field.value: a.value for a in package.assertions}
