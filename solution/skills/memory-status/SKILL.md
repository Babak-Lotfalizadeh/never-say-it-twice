---
name: memory-status
description: Show what Never Say It Twice currently remembers for this project, including scope, why, enforcement, and retired rules. Use when asked what was agreed, what still applies, or where memory lives.
---

# Memory status

Inspect the durable project memory owned by this plugin.

## Commands

```bash
nst status
nst list --active
nst list
nst inject
```

## Where it lives

All files are under `.never-say-it-twice/` in the project root:

- `decisions/` — agreements with why / who / when / where / expiry
- `lessons/` — learnings from failures
- `violations.json` — break counts for enforced rules
- `INDEX.md` — human-readable summary
- `index.json` — machine index

## How to answer

1. Run `nst status` and `nst list --active`.
2. Summarize active decisions and lessons with **why** and **scope**.
3. Mention enforced rules and any violation counts if relevant.
4. Never dump secrets; memory is redacted on write, but still skim before quoting.
