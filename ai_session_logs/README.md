# AI session logs — how to verify

The assessment requires **verifiable AI session logs / chat transcripts showing prompt
iterations and candidate steering**. The build ran inside ZCode (AI coding agent), which
keeps per-session transcripts.

## Where the raw logs are

- **This workspace's agent session**: ZCode → session history for this project folder
  (`Easy Ride Assessment`). Export the session transcript(s) to
  `ai_session_logs/raw/` before submission, e.g.
  `ZCode → session → Export/Save transcript → ai_session_logs/raw/session-01.jsonl`.
- Everything the AI wrote during the build is also **in git** — each conventional commit
  (`git log --oneline`) corresponds to an AI work increment, and `git show` contains the
  exact code the agent produced at each step.
- `STEERING_AUDIT.md` cross-references the concrete files where each steering decision
  landed, so the audit is verifiable against the code itself.

## What to submit

1. This folder with `STEERING_AUDIT.md` + exported raw transcript(s) under `raw/`.
2. The git history (push the repo; history is the second transcript).
