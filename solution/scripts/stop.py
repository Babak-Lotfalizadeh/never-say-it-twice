#!/usr/bin/env python3
"""Stop: refresh memory index, retire stale rules, flag CLAUDE.md hygiene."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nst_lib import (  # noqa: E402
    active_items,
    find_claude_md_conflicts,
    load_all,
    project_root,
    read_stdin_json,
    rebuild_index,
)


def main() -> int:
    _ = read_stdin_json()
    root = project_root()
    active = active_items(root, persist=True)
    rebuild_index(root)
    all_items = load_all(root)
    retired = [i for i in all_items if i.status in ("retired", "stale", "superseded")]
    conflicts = find_claude_md_conflicts(root)

    notes = []
    if retired:
        recent = [i for i in retired if i.retired_reason][-5:]
        if recent:
            notes.append(
                "Retired/stale rules this session cares about: "
                + "; ".join(f"{i.id}[{i.status}] {i.title}" for i in recent)
            )
    if conflicts:
        notes.append(
            "CLAUDE.md hygiene: "
            + " | ".join(conflicts[:5])
            + ". Use clean-instructions to replace outdated lines (do not append contradictions)."
        )
    notes.append(
        f"Never Say It Twice: {len(active)} active memories under .never-say-it-twice/. "
        "Remember agreements with why; retire when done; enforce only where they belong."
    )
    payload = {
        "hookSpecificOutput": {
            "hookEventName": "Stop",
            "additionalContext": "\n".join(notes)[:9500],
        }
    }
    sys.stdout.write(json.dumps(payload))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.stderr.write(f"never-say-it-twice stop warning: {exc}\n")
        sys.stdout.write("{}")
        raise SystemExit(0)
