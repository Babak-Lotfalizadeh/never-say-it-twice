#!/usr/bin/env python3
"""Stop: refresh memory index and retire stale rules.

Important: do NOT return hookSpecificOutput.additionalContext here.
Claude Code treats Stop additionalContext as a continue signal (Claude keeps
working). This hook is side-effect only.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nst_lib import (  # noqa: E402
    active_items,
    project_root_from_hook,
    read_stdin_json,
    rebuild_index,
)


def main() -> int:
    data = read_stdin_json()
    root = project_root_from_hook(data)
    active_items(root, persist=True)
    rebuild_index(root)
    # Side effects only — empty JSON lets Claude stop normally.
    sys.stdout.write("{}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.stderr.write(f"never-say-it-twice stop warning: {exc}\n")
        sys.stdout.write("{}")
        raise SystemExit(0)
