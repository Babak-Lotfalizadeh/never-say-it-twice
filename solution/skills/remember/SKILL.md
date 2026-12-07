---
name: remember
description: Record a lasting project decision with why, who, when, where (scope), and optional expiry/enforcement. Use when the user agrees a rule, habit, or constraint that later sessions must keep.
---

# Remember a decision

Capture agreements so the next session does not need them repeated.

## When to use

- The user says “from now on”, “always”, “never”, “leave X alone”, “until Y”, or otherwise agrees a lasting rule.
- You and the user settle a design choice that later work must respect.
- Prefer this over pasting another permanent line into `CLAUDE.md`.

## How to record

Prefer the plugin CLI (on PATH while the plugin is enabled):

```bash
nst remember \
  --title "Short rule in plain language" \
  --why "The real reason, not just the rule" \
  --who user \
  --scope "path/or/glob/**" \
  --until 2026-12-31 \
  --enforce
```

Useful flags:

- `--scope` (repeatable): folders/globs where the rule belongs. Omit only for true project-wide rules.
- `--until`: ISO date/time when the rule expires.
- `--until-files-missing`: retire when these paths/globs are gone.
- `--until-branch-merged`: retire when that branch is merged/removed.
- `--enforce`: count breaks; **block** the action after `--block-after` (default 2). Use this when “stop breaking again” matters (e.g. freeze a folder).
- `--bash-pattern`: regexes for Bash commands that break the rule (preferred over soft path heuristics).
- `--supersedes`: id of an older decision this replaces (marks the old one superseded).

Quick prompt capture (also works): a user line like
`remember: Leave settings alone because redesign --scope src/settings/** --enforce`
is stored automatically by the UserPromptSubmit hook.

If `nst` is unavailable, write a markdown file under `.never-say-it-twice/decisions/` with YAML frontmatter matching existing entries (`schema`, `id`, `kind: decision`, `title`, `why`, `who`, `when`, `scope`, `until`, `status: active`, `enforce`, `match`, …), then run `nst reindex`.

## Rules

- Always store **why**, **who**, and **when**.
- Prefer a concrete `--scope` so PreToolUse only fires where the rule belongs (absolute editor paths are normalized to the project).
- Never store secrets, tokens, or `.env` values.
- If this contradicts an older active rule, supersede or retire the old one — do not stack opposites.
- Tell the user the new id and where it was written.
