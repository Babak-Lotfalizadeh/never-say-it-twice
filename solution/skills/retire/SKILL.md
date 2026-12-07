---
name: retire
description: Retire or mark stale a project rule that no longer applies. Use when a condition was met, code moved, a redesign landed, or the user says a rule is done.
---

# Retire a rule

End rules when their condition is met instead of leaving stale orders in context.

## When to use

- “You can touch that page again”, “the redesign merged”, “that constraint is done”.
- Scoped paths no longer exist; the instruction has gone stale.
- A new decision replaces an old one (prefer `--supersedes` on remember, or retire here).

## How

```bash
nst list --active
nst retire <id> --reason "Redesign merged; settings page is fair game again"
```

Automatic retirement also happens when:

- `until` date/time is reached
- every `until_files_missing` path is gone
- `until_branch_merged` is merged or deleted
- all `scope` paths disappear (status becomes `stale`)

## Rules

- Prefer retiring over adding a contradictory “ignore the old rule” line.
- Explain the reason in `--reason` so later sessions know why it ended.
- Point at `.never-say-it-twice/INDEX.md` after changes.
