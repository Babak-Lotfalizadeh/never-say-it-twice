#!/usr/bin/env python3
"""PostToolUse: light observation; refresh stale detection after edits."""
from __future__ import annotations

import json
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
    # Touch status refresh so moved/deleted scoped paths retire or go stale.
    active_items(root, persist=True)
    rebuild_index(root)
    sys.stdout.write("{}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.stderr.write(f"never-say-it-twice post_tool warning: {exc}\n")
        sys.stdout.write("{}")
        raise SystemExit(0)
