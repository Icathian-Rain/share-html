# Agent Collaboration

This repo can be maintained by two lightweight agents:

- Local coding agent: edits code, runs local checks, and pushes branches or commits to GitHub.
- Server deployment agent: pulls approved GitHub changes onto the server, deploys, validates, and records deployment state.

`DEPLOY_STATUS.md` is the shared coordination file. Keep it in GitHub so both agents can read the same source of truth without relying on chat history.

## Workflow

1. The local coding agent implements a change and runs `uv sync --dev` plus `uv run pytest -q`.
2. The local coding agent updates `DEPLOY_STATUS.md` with the branch, expected commit, validation results, and any config or migration notes.
3. The local coding agent pushes the branch or asks a human to merge it.
4. The server deployment agent pulls the target GitHub branch or commit, deploys it, and runs the server health check.
5. The server deployment agent updates `DEPLOY_STATUS.md` with the deployed commit, deployment time, smoke-test result, blockers, and rollback target.

## Rules

- Do not deploy unpushed local-only changes.
- Do not overwrite another agent's active status entry without first recording what changed.
- If validation fails, leave the failed command and short error summary in `DEPLOY_STATUS.md`.
- Treat secrets and host-specific credentials as server configuration, not repository content.
