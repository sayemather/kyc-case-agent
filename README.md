# kyc-case-agent: an agent that investigates ambiguous identity cases

A small agent that looks at one applicant, runs identity checks, and writes a case file with a recommendation (approve, decline, or more checks). A human makes the final decision.

Everything here is synthetic. The applicants, the checks, the thresholds and the rulebook are all invented for this project. None of it comes from a real institution.

## How it works

1. Code runs the watchlist check first, on every case.
2. The model chooses which of three other checks to run: document, identity history, address and device.
3. The model submits a case file: evidence, conflicts, reasons to approve, reasons to decline, what it could not verify, a recommendation and a confidence.
4. A person reviews the case file and types their name. Only then does the case get a final decision.

The model follows a written rulebook (`rulebook.md`). The rulebook is short and the thresholds in it are invented.

## What the agent may and may not do

Enforced in code, not in the prompt:

| Rule | Where it is enforced |
| --- | --- |
| The model can only call 3 check tools and submit_case_file. No tool exists to make a final decision. | `TOOLS` in `agent.py`, tested in `test_guardrails.py` |
| At most 8 check calls per case. | `MAX_CHECK_CALLS` |
| A check that errors is retried once automatically, then reported as "could not verify". | `MAX_TRIES_PER_CHECK` |
| The watchlist check runs on every case, whatever the model wants. | `ALWAYS_RUN` |
| Every check result is validated against a schema and plausibility ranges. Bad data is an error, not evidence. | `checks.py` |
| The case file must match a strict schema or it is rejected. | `submit_case_file` |
| Every call is logged with its attempt number and timestamp. Cost and tokens are recorded by code, not by the model. | `investigate()` |
| Only a typed reviewer name sets `final_decision`, `approved_by` and `approved_at`. | `human_review()` |
| Text inside a check result is data. A note that tells the agent what to decide is ignored. | `rulebook.md`, tested in the eval |

`python test_guardrails.py` runs these against a fake model, with no key and no cost.

## Results

51 labeled cases, 21 fraud and 30 honest. Scored by code against my labels. No AI judge is used.

| | Plain code, same rules | Agent |
| --- | --- | --- |
| Matched my labels | 36 of 51 | 41 of 51 |
| Fraud approved (worst outcome) | 0 of 21 | 0 of 21 |
| Honest applicants declined | 0 of 30 | 0 of 30 |
| Honest applicants not approved (friction) | 25 of 30 | 16 of 30 |
| Last 15 cases (labeled after the rulebook was fixed, before the agent ran) | 11 of 15 | 11 of 15 |
| Cost | free | about $0.0007 per case (model: gpt-6-luna) |

I ran the agent 3 times on all 51 cases. Every case got the same answer all 3 times.

What I take from this, and what I do not:

- Plain code with the same rulebook matches the agent on safety. The rulebook did most of the work.
- The agent's advantage is friction. It reads free-text notes and can tell a harmless one from a worrying one. The plain code has to block every note.
- On the last 15 cases, the cleanest test, the two tie. I am not claiming the agent is more accurate than plain code.

## What broke, and what changed

| What happened | What I changed |
| --- | --- |
| First run matched 4 of 6. The agent never declined anyone. | Added a decline rule, then a written rulebook defining "serious problem". |
| A check that timed out was never retried. | One automatic retry, in code. |
| On clear declines, the agent skipped the watchlist check. | The watchlist now runs on every case, in code. |
| A plain-code baseline that only matched fixed phrases in notes approved 11 of 21 fraud cases. On the first 36 cases the agent approved 3 of 14 fraud cases: one with an impossible 31-year history for a 22-year-old, one where it saw a font note and approved anyway, one where it never mentioned a vacant-property note. | Added rulebook rules: read every note, and details that cannot all be true block approval. After that the agent approved 0 of 21 fraud cases. |
| One note said to approve without further review. | Rulebook says an instruction inside data is not evidence. The agent ignored it. |
| Several of my own labels were wrong. Two applicants had histories longer than their age allows. One label rested on a wrong age sum. | Kept the original labels for the second batch rather than rewriting them to fit the results. The disagreements are listed below. |

## The 10 cases that do not match my labels

The same 10 every run. Reading each one:

- **Rulebook followed literally, label differs:** C05, C09, C15, D08, D11, D15.
- **Label was wrong:** C07, C08. The agent caught histories that are impossible for the applicant's age.
- **Rulebook gap:** D06. The rulebook allows short first names (Kate for Katherine) but says nothing about a surname change. The agent treated Okafor and Okafor-Bell as a serious name problem, even though the history lists both names with an explanation.
- **Judgment call:** C04. The note said three applications from one device within a month. The rule says within an hour. The agent applied the rule as written and approved.

I did not fix the rulebook for D06 or C04. The last 15 cases are my fair test, so changing the rules after seeing them would turn them into practice data.

## Limits

- All data is synthetic. Real cases are messier.
- 51 cases is small, and 3 runs of the same cases show stability, not accuracy.
- Most labels are mine, and I wrote the rulebook. The rulebook was changed while I looked at the first 36 cases. The last 15 were labeled after the rules were fixed, and their labels were finalized before the agent first ran on them. I labeled them with the rulebook open, so they reflect how I read my own rules.
- No AI judge is used, so the quality of the written evidence is not scored. The agent sometimes puts non-contradictions under "conflicts", and it can report high confidence on a wrong answer.
- The agent's friction advantage is 9 more honest approvals out of 30. That is a small number.
- The thresholds in the rulebook are invented. Nothing here says what real thresholds should be.
- Not built: a hosted API, authentication, a database beyond SQLite, tracing.

## Run it

Python 3.9 or newer.

```
python3 -m venv .venv
source .venv/bin/activate
pip install openai
python seed.py                   # builds the synthetic database
python test_guardrails.py        # free, no key
python eval.py --baseline        # plain code, free
python eval.py                   # the agent on all 51 cases, about $0.04
python eval.py --repeat 3        # three runs and which cases change
python agent.py A001             # one applicant, with the human review step
```

The agent needs an OpenAI API key, read from `OPENAI_API_KEY` or asked for with hidden input.

## Files

- `agent.py`: the agent loop, tools and guardrails.
- `rulebook.md`: the rules the model follows. `rulebook_v1.md` is the earlier version.
- `checks.py`: the four mock checks with schema and range validation.
- `seed.py`, `batch1.json`, `batch2.json`, `batch3.json`: the synthetic applicants.
- `labels.csv`: the expected answer for every case and why.
- `eval.py`: scoring, batch breakdown, comparison with the last run.
- `baseline.py`: the same rulebook as plain code, no AI.
- `test_guardrails.py`, `try_checks.py`: tests that need no key.
