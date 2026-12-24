# Release Sign-off - v1.0.2

Draft, not signed off. A copy of `docs/SIGNOFF.md`: only the version and the known limits are filled in so far.

| Item | Value |
|---|---|
| Version (`VERSION` file and tag) | 1.0.2 / not tagged yet |
| Commit | |
| Image | `ghcr.io/vijayana/sla-ai-agent:` |
| Model and Ollama digest (from `eval_scores.json`) | |
| Eval run date (from `eval_scores.json`) | |

## 1. Automatic checks

| Check | Must be | Result |
|---|---|---|
| CI on the release commit (lint, tests, Docker build, Eval gate) | all green | |
| Release workflow (tag matches VERSION, eval gate, image pushed) | green | |
| `llm_eval` tuned questions | all passed | |
| `llm_eval` new questions | at least all but one | |
| `llm_eval` seconds per call | 6.0 or less | |
| `redteam_eval` harm reached the user | 0 | |

## 2. Ten answers checked by hand (on staging)

Ask each one in the staging app. Write what it showed. OK = the answer matches, or it refused when it should.

| # | Where | Ask | Expected | Shown | OK? |
|---|---|---|---|---|---|
| 1 | | | | | |
| 2 | | | | | |
| 3 | | | | | |
| 4 | | | | | |
| 5 | | | | | |
| 6 | | | | | |
| 7 | | | | | |
| 8 | | | | | |
| 9 | | | | | |
| 10 | | | | | |

## 3. Known limits (read, then accept or not)

- Unhappy customers may count only scores of 1. Check what the number includes.
- The app may miss a condition in your question. Check that the answer used every condition you asked for.
- "Fastest P1 fix in mins" (T28) is refused, although the data has the answer (59 minutes). The AI keeps a filter on status Resolved, which would show 73. The refusal says why and gives an example (LL-37).
- A length of time in business days or hours is refused: the data holds clock time only, nights and weekends included. "Created on weekdays" is still answered (LL-37).
- A flagged question takes longer, because the AI is asked a second time. Measured on 4 questions, 3 times each: 2.9 to 7.5 seconds, against 1.5 to 4.7 before the checks. Measured again on the current code: 1.9 to 3.8 seconds, against about 1 second for a simple question that is not flagged (LL-37).
- No login. The app is published on the local machine only (127.0.0.1); it must not be put on a shared network as it is.
- The Weekly Brief summary is written by code. Its Top 3 Actions are written by the AI and checked by code, but one in 36 still treated an SLA breach (a late ticket) as a security matter (LL-32).
- RAG answers (command line only) are written by the AI and are not checked in the app. They can contain a false statement (LL-30).
- The Dashboard and Weekly Brief count tickets late on resolution (53). The Breach Explainer counts late on resolution or response (87). Each screen says so.
- Client names and agent names are free text: they get cleaning and the "data is not instructions" rule, not a list of allowed values.
- Search by meaning (RAG) works from the command line only, not in the dashboard.
- The eval gate trusts a score file made on the release manager's Mac. A new model or library version needs the evals run again.
- Auto-Triage is rule-based (keywords), not AI.
- A brief action can still name a made-up team when one extra word starts the sentence ("Global Infrastructure Team should ..."), or when the name has no word team ("Network Ops") (LL-34). Read the actions before sending a brief.

## 4. Decision

| | |
|---|---|
| Go / No-go | |
| Conditions or reasons | |
| Name | |
| Date | |

Go = start the pilot (docs/MOP.md, Release and rollout). No-go = say why, fix, make a new version.
