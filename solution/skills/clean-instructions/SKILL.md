---
name: clean-instructions
description: Keep CLAUDE.md and related instruction files short and non-contradictory by replacing outdated lines instead of stacking new ones. Use when instructions duplicate, conflict, or grow stale relative to project memory.
---

# Keep the instructions clean

Instruction files rot when every remark is appended. Replace outdated lines; keep them short.

## Steps

1. Run hygiene scan:

```bash
nst clean-plan
nst list --active
```

2. Open `CLAUDE.md` (and nearby instruction files the project uses).
3. For each conflict or duplicate:
   - **Replace** the outdated line with the current truth, or delete it.
   - If the durable rule belongs in memory, ensure it exists via `nst remember` / `nst retire` and remove the stale copy from `CLAUDE.md`.
4. Do **not** append “Ignore the previous rule about X”.
5. Keep project-specific lasting rules in `.never-say-it-twice/` when they have why/scope/expiry; keep `CLAUDE.md` for short, always-on guidance only.
6. Show the user a short diff of what you changed and ask them to accept edits as usual.

## Rules

- Never store secrets in `CLAUDE.md` or memory.
- Prefer one clear sentence over two that disagree.
- After edits, run `nst clean-plan` again.
