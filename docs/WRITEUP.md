# Do two agents beat one email thread?

## The question

A submission for business property insurance arrives as an email, a form and perhaps a survey. They leave things out and disagree with each other. Someone has to notice, ask, and wait. I wanted to know whether two agents exchanging structured messages could do this more reliably than a single pass over the documents, or than the same agents writing ordinary emails, and where they would fail.

## The design

A broker agent holds the documents. An underwriter agent holds the checklist. They talk only through nine types of message, and code checks each one before it is accepted.

The main choice was to give the model as little authority as possible. It reads documents and words questions. Code decides whether a quote supports a value, which fields have gaps, what the rules say, and when to stop. A person makes the final decision.

## How it was tested

A generator wrote invented submissions with known defects and an exact answer key. I tuned on 50 cases, froze everything, then ran 200 new cases once. The email baseline used the same model, documents, client and round limit.

## What happened

- The single pass was right in 115 of 200 cases. It can spot a gap but cannot settle it.
- The email loop was right in 179.
- The full system was right in 200, or 199 with its injection detector switched off.

The first reading was no better in the full system than in the single pass. The gain came from what followed. In free text, a vague value or an old survey turns into a confident sentence, and the doubt is lost. In a typed message, the doubt stays visible to code.

## What I learned

**Check the loser first.** The email baseline first scored 13 of 50. Its prompts lacked conventions that my own system had built in. With them it scored 47. Publishing the first number would have been a false claim.

**A perfect score needs explaining.** The 200 includes 24 cases credited to a detector that had already seen the attack wordings. On new wordings it caught 6 of 60. The defence that worked was not designed for attacks at all: when a document states a false value, it conflicts with the true one, and code asks.

**Checking what a model says does not reveal what it omits.** In one case it reported one side of a conflict. Every check passed, and the recommendation underneath was wrong. It was sent to a person only because the document also contained an injection.

## What it does not show

The documents are tidy, the client is honest and instant, and one author wrote both the data and the system. It was one model and one run. I would next test documents written by other people, and have a second model look for omissions.
