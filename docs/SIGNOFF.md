# Release Sign-off - v____

One page per release. Copy this file to `docs/signoff-vX.Y.Z.md`, fill it in on staging (port 8502), and commit it with the decision. The automatic part comes from CI and `eval_scores.json`; never type scores in by hand.

| Item | Value |
|---|---|
| Version (`VERSION` file and tag) | |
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

-

## 4. Decision

| | |
|---|---|
| Go / No-go | |
| Conditions or reasons | |
| Name | |
| Date | |

Go = start the pilot (docs/MOP.md, Release and rollout). No-go = say why, fix, make a new version.
