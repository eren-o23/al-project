# Learning log

One entry per phase: what was built, why, what was rejected, and what could go wrong.

## Phase 0: spec and scaffolding

### What was built

- **Schemas** (`src/prebind/schemas/`): the risk, documents, messages and configs as Pydantic models.
- **Configs** (`configs/`): toy appetite rules, the required-information checklist, and agent controls.
- **Tests**: unit tests for all of the above, which pass, and acceptance tests for later components, which are expected to fail for now.

There is no agent, model call or generator yet.

### The nine messages

| Message | From → to | In one sentence |
| --- | --- | --- |
| `SubmissionPackage` | broker → underwriter | Here is what the documents say, with a citation for each value. |
| `ClarificationRequest` | underwriter → broker | These specific fields are missing, conflicting or unclear. |
| `ClarificationResponse` | broker → underwriter | For each field: the answer, a real conflict, or unknown. |
| `ClientQuery` | broker → client | The documents do not say, so please tell me. |
| `ClientResponse` | client → broker | Here is my reply, which becomes a citable document. |
| `Referral` | broker, underwriter or system → human | This needs a person, for this reason. |
| `QuoteReady` | underwriter → human | Every rule passed, so I recommend quoting. |
| `Decline` | underwriter → human | At least one rule failed, so I recommend declining. |
| `HumanAction` | human → system | Approve, edit or reject. Only this can close a thread. |

A typical thread runs: package, request, query to the client, client's reply, response, recommendation, human action.

### Why strict schemas matter

A model produces text, and text can say anything. A schema turns that into something code can accept or reject. Three examples:

1. `Assertion` has no optional citation, so an uncited value cannot be represented.
2. `QuoteReady` containing a failed rule is invalid, so a recommendation cannot contradict its own reasons.
3. `HumanAction` accepts only `human` as its sender, so an agent cannot approve its own work.

### What a schema cannot do

A schema sees one message at a time. It can check that a citation has a sensible span, but not that the document says what is claimed. It also cannot tell whether a message is allowed at this point in a thread, and it trusts the `sender` value it is given. The router built in phase 3 must therefore set `sender` itself and never copy it from model output.

### Alternatives rejected

- **One value per field plus a `has_conflict` flag.** Something would have to choose which value goes in the slot, and the flag could be forgotten. A list of assertions makes a conflict visible in the data.
- **One loose message class with optional fields.** It is less code, but nearly any combination would be valid.
- **Letting the underwriter read the documents.** It might catch more broker errors, but it would expose the recommending agent to injected text.

### What could go wrong

- **Too strict.** A valid but unusual trade, such as a florist, has no `Occupancy` value. Real submissions would hit this often.
- **False conflicts.** Text values must match exactly for now, so a change in capitals looks like a conflict.
- **Wrong guesses in the future tests.** They name functions that do not exist yet. Expect some names to change.
- **Expected failures hiding mistakes.** Such a test stops at its first import, so errors further down stay invisible. To reduce this, the phase 1, 3 and 4 tests were run once against temporary stub modules to confirm that they fail. The two phase 2 tests were not.

### Check yourself

Without looking: name all nine messages, who sends each, and which one closes a thread. Then explain why the client's reply is stored as a document.
