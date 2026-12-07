---
name: learn-failure
description: Turn a real project failure into a durable lesson so the next session does not fail the same way. Use after tests, builds, or commands fail for a project-specific reason.
---

# Learn from what went wrong

When something fails because of how *this* project works, remember the fix — not only the error text.

## Auto capture

`PostToolUseFailure` hooks already write a lesson stub under `.never-say-it-twice/lessons/`. Enrich it when you know the root cause.

## Record or update

```bash
nst lesson \
  --title "pytest needs DATABASE_URL" \
  --why "Integration tests read DATABASE_URL; without it the suite fails on connection" \
  --scope "tests/**" \
  --signature "connection refused" \
  --body "Export DATABASE_URL before pytest. See .env.example (never commit real values)."
```

## After recording

- On the next attempt, follow the lesson before retrying the same command.
- If the failure implies a lasting constraint, also `nst remember ... --enforce` so breaks can be blocked later.
- Scope the lesson to the folder/task it belongs to.

## Rules

- Redact secrets; never copy `.env` values into lessons.
- Deduplicate: same signature updates the existing lesson instead of creating noise.
