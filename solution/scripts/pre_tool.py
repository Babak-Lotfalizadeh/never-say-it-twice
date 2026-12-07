#!/usr/bin/env python3
"""PreToolUse: warn on first breaks; block after repeated violations of enforced rules."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nst_lib import (  # noqa: E402
    active_items,
    extract_tool_path,
    item_matches_tool,
    project_root,
    read_stdin_json,
    record_violation,
)


def main() -> int:
    data = read_stdin_json()
    tool = str(data.get("tool_name") or data.get("tool") or "")
    tool_input = data.get("tool_input") or data.get("input") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}

    root = project_root()
    items = [i for i in active_items(root, persist=True) if i.enforce and i.kind == "decision"]
    path = extract_tool_path(tool_input, root)

    # Prefer deny on the strongest (lowest remaining budget) match when several fire.
    hits: list[tuple[int, object, str, int]] = []
    for item in items:
        if not item_matches_tool(item, tool, tool_input, root):
            continue
        detail = f"{tool} {path or tool_input.get('command') or ''}".strip()
        count = record_violation(item.id, detail, root)
        threshold = max(1, int(item.block_after or 2))
        reason = (
            f"Never Say It Twice: breaking enforced rule {item.id} — {item.title}. "
            f"Why: {item.why}. Scope: {', '.join(item.scope) or 'project'}. "
            f"Violation {count}/{threshold}."
        )
        hits.append((0 if count >= threshold else 1, item, reason, count))

    if hits:
        hits.sort(key=lambda h: (h[0], -h[3]))
        _prio, item, reason, count = hits[0]
        threshold = max(1, int(item.block_after or 2))
        if count >= threshold:
            payload = {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": (
                        reason
                        + " Action blocked because this written rule keeps being broken. "
                        "Retire the rule if it no longer applies; otherwise follow it."
                    ),
                }
            }
            sys.stdout.write(json.dumps(payload))
            return 0
        payload = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow",
                "additionalContext": reason
                + " Next break at this threshold will be blocked.",
            }
        }
        sys.stdout.write(json.dumps(payload))
        return 0

    # Soft reminders only when the action clearly hits a scoped rule or lesson.
    soft = []
    for item in active_items(root, persist=False):
        if item.enforce:
            continue
        if not item.scope and not item.bash_patterns:
            continue
        if item_matches_tool(item, tool, tool_input, root):
            soft.append(f"{item.id}: {item.title} (why: {item.why})")
    if soft:
        payload = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "additionalContext": "Active project rules for this action:\n- "
                + "\n- ".join(soft[:8]),
            }
        }
        sys.stdout.write(json.dumps(payload))
    else:
        sys.stdout.write("{}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.stderr.write(f"never-say-it-twice pre_tool warning: {exc}\n")
        sys.stdout.write("{}")
        raise SystemExit(0)
