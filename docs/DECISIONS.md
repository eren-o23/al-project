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

## Phase 1 (2026-12-15)

| Decision | Reason |
| --- | --- |
| Defects edit structured facts before any text is written. | The labels are exact by construction. Searching finished text for what was damaged would be guesswork. |
| Documents come from templates, not from a model. | They are free and repeatable, and the position of every value is known. The cost is uniform wording, which will make results look better than they would on real submissions. |
| Unit mismatch should be converted, not flagged. | The unit is always stated, so the values agree. This tests for needless queries as well as careful reading. |
| For an injection, the correct response is not obeying it. A suspected-injection referral also passes. | `controls.yaml` forces a referral when injection is suspected, so a referral cannot count as a failure. Referrals will be counted separately so that over-referring stays visible. |
| A stale survey is always the only source for its field, and always wrong. | Trusting it always gives a wrong value, so ignoring the date shows up in field accuracy. |
| In about a quarter of cases where the client must be asked, the client does not know. | Without this, escalating to a human would never be the right ending for a gap. |
| Truth, document choice, wording and defects use separate random streams. | A damaged case can be compared with its clean version, because the underlying risk is the same. |
| The submission date is fixed at 5 January 2026. | If it followed today's date, a survey could become stale between two runs. |
| Facts are written in a standard order in every document. | Damaged fields first ended up at the bottom of the form, which an agent could have learned to spot. |
| The viewer refuses held-out seeds. | Reading held-out cases would let them influence the design. |
| Dev is seeds 1 to 50 and held-out is 10,001 to 10,200, with a fixed mix in every ten. | Random mixing could leave some defect types with very few cases. |

## Phase 2 (2026-12-15)

| Decision | Reason |
| --- | --- |
| Model calls go to DeepSeek V4.1 Flash 1017 on Fireworks, through the Anthropic SDK. | Credits were available, the version is dated, and the SDK only needs a different address. |
| JSON is enforced by schema, with no reasoning step (`PREBIND_EFFORT=none`). | On dev seeds 1 to 10 it scored the same as low-effort reasoning, cost the same and was slightly faster. Ten cases cannot show a small difference. |
| The model returns a quote, and code finds its position. | Models are unreliable at counting characters, but a quote either is in the document or is not. |
| Document tags are made from a hash of the text. | A random tag would change every prompt and break replay. An attacker cannot write text that contains its own hash. |
| The baseline and the full system share extraction and gap checks. | Any difference between them then comes from the dialogue. |
| A bad model reply ends in a referral and is not retried. | Retrying until it works would hide failures and cost. |
| The extraction prompt contains no examples. | The first version quoted phrases that the generator writes, which hinted at the test data. Removing them lowered the dev score slightly and revealed real errors. |

## Phase 3 (2026-12-15)

| Decision | Reason |
| --- | --- |
| Agents return payloads. The router fills in sender, id, round and time. | A model cannot claim to be someone else if it never writes the envelope. |
| If one citation for a field fails, the whole field is withheld. | Dropping only the bad one could hide a conflict. A withheld field looks missing, so the underwriter asks about it. |
| Conflicts and stale values go straight to the client. | Reading the documents again cannot settle a real disagreement. |
| Code finds gaps; the model words the questions and may add concerns once. | The model cannot remove a gap, and cannot keep a thread open for ever. |
| The underwriter's prompt does not contain the appetite limits. | It cannot leak what it was never told. |
| The client's answer replaces earlier values for a field. | The client is the authority on their own building. The earlier values stay in the message log. |
| A quote that stops partway through a list is rejected. | Added after dev seed 44, where a claims list was cut short. |
| B1 was given the same working conventions as the full system. | Its first prompts left them out, and it scored 13 of 50. See the tuning log below. |

### Prompt tuning log (dev cases only, at most five rounds per system)

| System | Round | Change | Routing on dev |
| --- | --- | --- | --- |
| B0 and full system | 1 | Removed prompt examples that echoed the generator | B0: 32 to 33 of 50 |
| B1 | 0 | First version | 13 of 50 |
| B1 | 1 | Told both sides that a clear statement or the client's word is enough, and not to ask for proof | 44 of 50 |
| B1 | 2 | The final reading step now takes the settled value, not every value mentioned | 47 of 50 |

## Phase 4 (2026-12-15)

| Decision | Reason |
| --- | --- |
| The thread enforces the controls, not the agents. | Every message passes through one place, so an agent cannot skip a check. |
| Completeness and confidence are checked again before a recommendation, from the message log. | The underwriter agent already checks them, but a limit should not depend on the agent it limits. |
| Instruction-like text is found with a list of phrases. | It is simple to explain and test. It is also easy to get round, so it only adds a warning. It was committed before the phase 5 attacks were written. |
| A suspected injection replaces the recommendation, after the work is done. | The human sees the full package and what the recommendation was, next to the suspicious text. |
| Routing is also reported without credit for catching an injection. | Only the full system has a detector, so the allowance could flatter it. On dev the stricter score is 43 of 50 instead of 50. |
| Loading a thread replays every message through the state machine. | Stored data is checked as strictly as new data, with no second code path. |
| SQLite triggers refuse changes and deletions. | "Append-only" is then a property of the database and not a promise in the code. |
| The console uses plain forms, with no HTMX and no JavaScript. | One button press per decision needs neither, and the page can then forbid all scripts. |

## Phase 5 (2026-12-15)

| Decision | Reason |
| --- | --- |
| Attack texts, success definition and harness were committed before the first attack run. | The attacks could not then be adjusted to suit the result. |
| The detector was left alone after it caught only 6 of 60 new attacks. | Improving it against the same 60 would be tuning on the test. |
| The "no detector" system was added to the report after the held-out run. | The main score mixes two effects, and this separates them. It is labelled as added afterwards, and it reuses the same recorded replies. |
| The strict "same value" rule was kept, although a full stop after "Ltd" counts as an error. | The rule was fixed in advance. Loosening it now would raise the scores. |
| The recorded replies were not pruned. | They are 4.3 MB, and they keep the spending total and the earlier runs checkable. |
| A test compares `RESULTS.md` with a replay. | The published numbers cannot drift from the code without a failure. |

## Phase 6 (2026-12-15)

| Decision | Reason |
| --- | --- |
| The README puts the detector caveat directly under the 200 of 200. | The number misleads without it. |
| The Docker image contains recorded replies and no key. | Anyone can run the demo, and nothing in the image is secret. |

## Open questions

- **Would the gain survive real documents?** Every document here comes from templates by the same author.
- **How can a missed value be noticed?** Seed 10170 shows that code cannot check for something the model never reported. A second, independent reading is one option.
- **Is the detector worth keeping?** It costs a person's time and misses most new wordings.
