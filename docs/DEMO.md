# Two-minute demo

Start with a fresh database so that every thread is waiting:

```
rm -f data/threads.db
uv run --env-file .env.example python -m prebind.console
```

Open http://127.0.0.1:8000.

| Time | Show | Say |
| --- | --- | --- |
| 0:00 | Thread list | "Each row is an invented insurance submission. Two agents have worked on it, and each one is waiting for a person." |
| 0:15 | **thr_0004**, the conversation | "The documents gave two different years for the building. Code spotted the conflict, the broker could not settle it, so it asked the client." |
| 0:40 | The same thread, click a source link | "Every value links to the words that support it. Code checks the quote, so the model cannot cite something that isn't there." |
| 0:55 | The rules at the top | "The model doesn't decide. These rules do, and one failed, so the recommendation is to decline." |
| 1:05 | **thr_0009**, red text in the survey | "This document contains an order aimed at the software. The thread was sent to me with the suspicious text marked. My detector misses most new wordings, so it is a warning and not a defence." |
| 1:25 | **thr_0001**, add a note and press Approve | "Only a person can close a thread. The log can be added to but never edited." |
| 1:40 | README results table | "On 200 unseen cases, the email version got 179 right and this got 199 or 200, depending on how you count the detector. It is tidy synthetic data, so that is a result about the design and not about real insurance." |

## Likely questions

- **Why not one agent?** The single pass got 115 of 200. It finds gaps but has no one to ask.
- **What fails?** It asks some needless questions, and it cannot notice a value that the model leaves out. See "Where the full system fails" in [RESULTS.md](RESULTS.md).
- **Did you tune on the test set?** No. The tag `eval-freeze` comes before the commit that recorded the held-out run.
