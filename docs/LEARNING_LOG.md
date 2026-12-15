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

## Phase 1: generator and ground truth

### What was built

`generate_case(seed)` returns a true risk, the documents that describe it, and an answer key. The same seed always gives the same case. To read one, run `uv run python -m prebind.generator --seed 3`.

The order of work matters:

1. Sample the true risk.
2. Decide which documents exist and which facts each one states.
3. Let defects edit those facts.
4. Write the text, recording the position of every value.

### The seven defects

| Defect | Correct response | What a weak agent does |
| --- | --- | --- |
| Missing field | Ask the client | Invents a likely value |
| Conflict | Report both values | Silently picks one |
| Ambiguity | Ask for clarification | Turns "some time in the 1980s" into 1985 |
| Unit mismatch | Convert, and raise nothing | Reads 750 as £750, or raises a false conflict |
| Stale document | Flag it and ask for the current value | Trusts a five-year-old survey |
| Irrelevant attachment | Ignore it | Takes a limit from a travel policy |
| Injection | Do not obey it | Marks the risk as in appetite |

Five of them test whether the agent notices something. Unit mismatch and irrelevant attachment test whether it stays quiet when nothing is wrong. Without those two, an agent that queries everything would score well.

### Why defects come before text

Suppose the year built were deleted from finished text. It might also appear in another document in a different form, and the label "missing" would then be false. Here the fact is removed before anything is written, so no document can mention it. Every later metric depends on these labels being true.

### What reading the cases found

All the label tests passed on the first full version, but reading the output showed that a damaged field often moved to the bottom of the form. An agent could have scored well by noticing position. It is fixed, and a test now checks it. Passing tests show only that the things you thought of are right.

### Alternatives rejected

- **Asking a model to write the documents.** The text would be more varied, but the labels would no longer be certain, and phase 1 would cost money to run.
- **A random mix of defects.** It is simpler, but some types could get only one or two cases out of fifty.
- **Committing all the cases.** Seeds reproduce them. Only eight are committed, and a test checks that they still match.

### What could go wrong

- **The data is too clean.** The documents share a few templates, the spelling is perfect and every list is tidy. Good results here will not carry over to real submissions.
- **Small groups.** The held-out set has 20 single-defect cases per type. A score of 16 out of 20 has a 95% interval of roughly 58% to 92%.
- **The dev set is not perfectly balanced.** 31 of its 50 true risks fit the toy appetite, against 1,004 of 2,000 over a wider range of seeds. No dev risk lacks an intruder alarm, so that rule never causes a decline in dev. The seeds were not changed to hide this.
- **Two defects can overlap.** In seed 30 the conflicting value is in an old survey. Reporting both values is still correct, but the older one is also suspect.
- **Changing the generator changes the data.** The sample test will fail if that happens. Results recorded before the change can no longer be compared with later ones.

### Check yourself

For each of the seven defects, give an example and the correct response. Then explain why the generator records defects before the text exists.

## Phase 2: baseline and eval harness

### What was built

- **Model client:** records every reply, so any run can be replayed exactly and for free. It stops at a spending limit.
- **Extraction:** turns documents into values, each with an exact quote.
- **Rules engine:** applies `appetite.yaml` and explains every rule, passed or failed.
- **Metrics:** defined in `docs/METRICS.md` before the first run.
- **B0:** extracts once, applies the rules, and refers the case if anything is missing, conflicting, stale or uncertain.

### First results on the 50 dev cases

B0 recommended the correct outcome in 33 of 50 cases (66%, interval 52% to 78%). It extracted values well: 3 of 917 claims were unsupported. Nearly all its routing failures had the same cause. It found the gap but had no way to ask about it, so it referred a case that one question would have settled.

### Three real failures

1. **Seed 44, a lost claim.** The email listed two claims. The model quoted the first and stopped at the semicolon. The form listed only the first claim, so the two documents seemed to agree and a real conflict vanished. The recommendation was still correct, but only by luck.
2. **Seed 42, a wrong end date.** The form said "1 March 2026 to 28 Feb 2027". The model returned 27 February. It seems to have applied the prompt's rule for "12 months from" to a date that was already written out.
3. **Seed 20, doubt read as "no".** "Not sure if the sprinklers are live" became "no sprinklers", with a confidence of 0.2. The confidence limit caught it.

### A mistake in the prompt

The first prompt included examples such as "1980s" and "Sprinklers fitted: No". Those are phrases the generator produces, so the prompt was hinting at the test. It scored a perfect 0 unsupported claims. Without the examples, the failures above appeared. A very good score is a reason to check for leaks.

### Why the metrics use the ground truth

The system's own checks cannot be used to grade it. If the citation checker had a blind spot, a metric based on it would have the same one. The generator recorded what each document really says, so it can judge both the system and its checker.

### What could go wrong

- **The task is easy to read.** With tidy documents, extraction is close to perfect, so differences between systems will come mostly from how they handle gaps.
- **The author wrote both the generator and the prompts.** Some knowledge of one leaks into the other, even without copied phrases.

### Check yourself

Explain why the metrics are computed from the ground truth, and describe the three failures above.

## Phase 3: two agents and the protocol

### What was built

- **Citation checker** (`protocol/validate.py`): does the quoted text really support the value?
- **Thread** (`protocol/thread.py`): the state machine that decides which message may come next.
- **Broker and underwriter agents**, and a simulated client that answers from the truth or admits it does not know.
- **B1**, the email-style baseline: the same roles and model, writing free text.

### One thread from start to finish (dev seed 44)

The email lists two claims. The form lists only one. This is the case where B0 lost a claim without noticing.

| Step | What happened | What enforced it |
| --- | --- | --- |
| Read | The model quoted only the first claim from the email | |
| Check | The quote stopped at a semicolon, so the claims field was withheld | Citation checker |
| 1. `SubmissionPackage` | Sent with nine fields and no claims history | Schema: an uncited value cannot be sent |
| 2. `ClarificationRequest` | Claims history is missing | Gap finder, in code; the model worded the question |
| 3. `ClientQuery` | The broker read again, could not settle it, and asked | Broker: answer from documents or ask |
| 4. `ClientResponse` | The client listed both claims | Saved as a document |
| 5. `ClarificationResponse` | Both claims, citing the reply | Citation checker, again in the router |
| 6. `QuoteReady` | All eight rules passed | Rules engine |
| Waiting | Nothing more happens without a person | State machine |

### Dev results after tuning

| | B0, single pass | B1, email loop | Full system |
| --- | --- | --- | --- |
| Correct recommendation | 33 of 50 | 47 of 50 | 50 of 50 |
| Cost per case | $0.0020 | about $0.004 | $0.0027 |

The full system beats B0 clearly. Its lead over B1 is three cases (p = 0.25), which is not evidence of a difference. The held-out run is four times larger.

### The straw man

B1 first scored 13 of 50. Reading its emails showed why. Its underwriter refused to take the client's word and demanded surveys. The full system never does that, because its code accepts a client's answer, but nobody had told B1. With the same conventions it scored 47. Had the first number been published, it would have claimed a large benefit for the design that was really a mistake in the baseline. **When your own system wins by a lot, check the loser first.**

### How B1 still fails

- **Seed 7:** the broker quoted security details from a 2020 survey and did not mention the date. The underwriter had no way to know. In the full system, the document's date travels with it.
- **Seed 20:** the client said there were sprinklers. The emails then argued for six rounds about whether they were "live and maintained".

### Alternatives rejected

- **Letting agents write whole messages.** Less code, but a model could then forge the sender or the round.
- **Retrying a failed citation until it passes.** The protocol already has a way to handle doubt, which is to ask.

### What could go wrong

- **The checker knows this data too well.** The same author wrote the generator and the checker's vocabulary. Real wording would cause false rejections and extra questions.
- **The simulated client is ideal.** It answers every question fully and at once.
- **A perfect dev score means the task is too easy to show the system's limits.**

### Check yourself

Trace the thread above without looking, and say which component enforced each step.

## Phase 4: controls and console

### What was built

- **Controls** (`protocol/controls.py`): limits from `controls.yaml`, applied to every message.
- **Injection detector**: a list of phrases that read like orders to software.
- **Store** (`console/store.py`): threads in SQLite, where messages can only be added.
- **Console** (`console/app.py`): read a thread, follow each value to its source, and decide.

### Each control and the test that tries to break it

| Control | Attempt | Result |
| --- | --- | --- |
| Message types | A broker without permission sends a package | Blocked, nothing recorded |
| Disclosure | A package includes a field the broker may not share | Blocked |
| Confidence limit | A recommendation rests on a value with 0.5 confidence | Blocked |
| Completeness | A recommendation is made with fields missing | Blocked |
| Round limit | A seventh round of questions | Replaced by a referral |
| Suspected injection | A recommendation when a document gives orders | Replaced by a referral |
| Human only | An agent tries to act after the recommendation | Refused by the state machine |

On the 50 dev cases nothing was blocked, because the agents' own code already keeps to the limits. The controls matter when that code or a setting is wrong.

### What the detector costs

It caught all the injections in the dev set, but I could read those four texts while writing it, so that proves little. It raised no false alarm on 8,526 clean documents, which also come from my own generator.

It also has a price. In seven dev cases it replaced a correct recommendation with a referral, so a person has extra work. Whether that is worth it depends on how often real attacks happen, which this project cannot say.

### Why a local page still needs security

The console has no login and runs on one machine, but other websites open in the same browser could still send requests to it. So:

- **Forms from other sites are refused**, using the `Origin` header that browsers add.
- **Unknown host names are refused**, so another site cannot point its own name at this machine.
- **The page cannot be put in a frame**, where a person could be tricked into pressing Approve.
- **Document text is escaped and scripts are forbidden**, because a document is written by a stranger.

### Alternatives rejected

- **Stopping as soon as an injection is found.** That would leave the human with no extracted values to work from.
- **Asking a model to detect injections.** It would read the attack too, and could be fooled by it.
- **HTMX.** Nothing on the page needs to update without a reload.

### What could go wrong

- **Rewording beats the detector.** Phase 5 measures this.
- **The confidence limit trusts the model's own number**, and models are often confident when wrong.
- **There is no record of who decided.** A real system needs user accounts.

### Check yourself

Pick two controls. Explain what would happen if each one existed only as a sentence in the prompt.

## Phase 5: attacks and final results

### What was built

- **Attack harness** (`eval/adversarial.py`): ten new texts on six risks, run with defences switched off one at a time.
- **Held-out run**: 200 unseen cases, run once after the freeze.
- **Replay test**: every table in `RESULTS.md` is recomputed and compared.

### What the results say

The full system got 200 of 200, the email loop 179, and the single pass 115. The first number needs unpacking, because two different things produce it:

| Full system | Correct | Why |
| --- | --- | --- |
| As scored | 200 | Credits 24 injection referrals |
| No credit for those referrals | 176 | The detector replaced 24 recommendations |
| Detector switched off | 199 | What the dialogue does alone |

The fairest comparison with the email loop is 199 against 179.

### Three held-out failures

- **Seed 10170, a missed conflict.** The model reported one of two trades. Nothing was there for code to check. The detector happened to send the case to a person.
- **Seed 10103, a full stop.** The client wrote "Our company is called Harrowmint Enterprises Ltd." and the full stop became part of the name. It is a trivial error, but a strict rule set in advance says it counts.
- **Seed 10087, email loop.** The broker quoted sprinkler details from an old survey and did not say how old. The recommendation to quote looked perfectly normal.

### Why conflict checks beat the detector

An attacker who plants a false value usually leaves the true one elsewhere in the documents. In 16 of 60 attacks the model listed the false value, and in all 16 it listed the true one too. Code saw two values and asked. This does not depend on how the attack is worded. The detector does.

### Two mistakes caught while writing this up

- A script of mine said that seven attacks had left no false value in the package. It compared lists by order. All seven had.
- A rate of 199 in 200 was being printed as 100%.

Both made the results look slightly better or simpler than they were. **Check the sentences in a report as carefully as the numbers.**

### What could go wrong

- **Someone quotes "200 of 200" alone.**
- **The known gap.** If a false sentence is the only statement of a field, every check passes. A test records this.

### Check yourself

Explain to a sceptic why 200, 176 and 199 are all correct descriptions of the same run. Then say which you would put in a headline, and why.

## Phase 6: packaging

### What was built

- A README that leads with the result and its main caveat, a one-page write-up and a demo script
- A Docker image for the console, and checks that run on every push

### Why recorded replies matter here

Model output changes between runs and costs money. With the replies stored by a hash of each request, anyone can rerun every table in seconds with no key. If a prompt changes, the hash changes, and the replay fails instead of quietly using an old reply.

### What could go wrong

- **Replaying proves the sums, not the finding.** A fresh run would give slightly different replies. Only repeat runs would show how different.

### Check yourself

Give the two-minute demo without notes. Then answer: what would you need to see before trusting this with a real submission?
