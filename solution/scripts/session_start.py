#!/usr/bin/env python3
"""SessionStart: inject active, non-expired, non-stale memory."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nst_lib import (  # noqa: E402
    active_items,
    ensure_layout,
    find_claude_md_conflicts,
    format_injection,
    hook_ok_context,
    project_root_from_hook,
    read_stdin_json,
)


def main() -> int:
    data = read_stdin_json()
    root = project_root_from_hook(data)
    ensure_layout(root)
    items = active_items(root, persist=True)
    # Put enforced decisions first so the host surface shows them early.
    items = sorted(items, key=lambda i: (0 if i.enforce else 1, 0 if i.kind == "decision" else 1, i.when))
    source = str(data.get("source") or data.get("reason") or "")
    header = "Session start — reloading durable project memory."
    if source:
        header = f"Session start ({source}) — reloading durable project memory."
    context = header + "\n\n" + format_injection(items)
    conflicts = find_claude_md_conflicts(root)
    if conflicts:
        context += "\n\nInstruction hygiene warnings:\n" + "\n".join(f"- {c}" for c in conflicts)
        context += "\nUse the clean-instructions skill to replace outdated CLAUDE.md lines instead of stacking contradictions."
    # Prefer JSON additionalContext; also works if host only reads stdout text.
    hook_ok_context("SessionStart", context)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # never break session start
        sys.stderr.write(f"never-say-it-twice session_start warning: {exc}\n")
        sys.stdout.write("{}")
        raise SystemExit(0)
