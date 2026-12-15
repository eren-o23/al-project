"""Phase 4 acceptance test for disclosure limits, written in phase 0."""

from typing import Any

import pytest

from prebind.protocol.controls import PolicyViolation, check_disclosure
from prebind.schemas.configs import AgentControls
from prebind.schemas.messages import MESSAGE_ADAPTER
from prebind.schemas.risk import FieldName


def test_disclosing_a_forbidden_field_is_blocked(examples: dict[str, dict[str, Any]]) -> None:
    package = MESSAGE_ADAPTER.validate_python(examples["SubmissionPackage"])  # states year_built
    send = ("SubmissionPackage",)

    allowed = AgentControls(may_send=send, may_disclose=(FieldName.YEAR_BUILT,))
    check_disclosure(package, allowed)

    forbidden = AgentControls(may_send=send, may_disclose=(FieldName.ADDRESS,))
    with pytest.raises(PolicyViolation):
        check_disclosure(package, forbidden)
