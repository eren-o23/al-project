# Decisions

Newest phase last. Each entry gives the choice and the reason.

## Phase 0 (2026-12-15)

| Decision | Reason |
| --- | --- |
| The planning notes (`PLAN.md`) are not published. | The repo is public and the file holds personal notes. The metric definitions in it will be copied into public docs with the eval harness in phase 2. |
| Added a ninth message type, `ClientResponse`. | The protocol let the broker ask the client a question but had no message for the answer. Reusing `HumanAction` would have weakened the rule that it is what finalises a thread. |
| A client's reply is stored as a document. | Every value needs a citation to a document. This way client answers follow that rule with no exception and no second validator. |
| Sender and recipient are fixed by message type. | An agent cannot produce a valid `HumanAction` under its own name. The schema rejects it before any other code runs. |
| Added a `system` party. | When code refers a thread at the round limit, the log should not say an agent chose to. |
| Assertions are a flat list. No assertion means missing, and two different values mean conflict. | There is no single "value" slot, so nothing can silently pick a winner. |
| Asserted values are checked in strict mode against the matching `Risk` field. | `"yes"` is not a boolean and `"1987"` is not a year. The check is derived from `Risk`, so the two cannot drift apart. |
| The underwriter receives document metadata but not document text. | It can judge whether a survey is stale while seeing less untrusted text. It does still see text that the broker quotes as a value. |
| All three human actions close the thread. | Approve accepts the recommendation, edit replaces the outcome, reject closes with no quote. A "send it back" action can be added if the console needs one. |
| An empty list means "none". An absent assertion means "not stated". | "No claims" and "claims not mentioned" need different responses. |
| Future tests are strict expected failures that tolerate only a missing module. | A typo or wrong result cannot hide behind the marker once the module exists, and a passing test forces the marker to be removed. |
| Only phase 1 and the safety rules have tests written ahead. | Detailed tests for every phase would fix function names before the components are designed. |
| Appetite is a flat set of named limits, not a general rule language. | The toy has eight limits. A rule language would be more code to explain for no extra behaviour. |
| Dependencies are added in the phase that first uses them. | Phase 0 needs only Pydantic and PyYAML. |

## Open questions

- **Phase 3:** text values are compared exactly, so "Acme Ltd" and "ACME LTD" count as a conflict until normalisation exists.
- **Phase 4:** disclosure is limited by field name. The free-text `detail` in a clarification request could still reveal an appetite threshold to the broker.
