#!/usr/bin/env python3
"""UserPromptSubmit: inject memory scoped to the current prompt."""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nst_lib import (  # noqa: E402
    active_items,
    ensure_layout,
    format_injection,
    hook_ok_context,
    project_root,
    read_stdin_json,
    remember,
    relevant_for_prompt,
)

AGREE_RE = re.compile(
    r"(?i)\b("
    r"from now on|going forward|always|never|don't|do not|"
    r"remember (?:this|that|to)|let'?s agree|we agreed|make that a rule|"
    r"leave .+ alone|until (?:the )?(?:redesign|merge|pr)\b"
    r")"
)


def main() -> int:
    data = read_stdin_json()
    prompt = str(data.get("prompt") or data.get("user_prompt") or "")
    root = project_root()
    ensure_layout(root)
    items = active_items(root, persist=True)
    relevant = relevant_for_prompt(items, prompt)
    context = format_injection(relevant)

    hints = []
    if AGREE_RE.search(prompt):
        hints.append(
            "This prompt looks like a lasting agreement. "
            "Capture it with the remember skill (why, who, scope, until) before moving on."
        )
    if re.search(r"(?i)\b(failed|error|broke|regression|again)\b", prompt) and re.search(
        r"(?i)\b(test|build|lint|ci|deploy)\b", prompt
    ):
        hints.append(
            "This sounds like a repeated failure. Record a lesson with the learn-failure skill "
            "so the next session does not hit the same wall."
        )
    if hints:
        context += "\n\n" + "\n".join(hints)

    # Lightweight auto-capture for explicit "NST:" / "remember:" directives.
    m = re.search(
        r"(?im)^\s*(?:nst|remember)\s*:\s*(.+?)(?:\s+because\s+(.+))?$",
        prompt,
    )
    if m:
        title = m.group(1).strip().rstrip(".")
        why = (m.group(2) or "Captured from explicit remember directive").strip()
        item = remember(title, why, who="user", source="prompt", root=root)
        context += f"\n\nCaptured decision {item.id}: {item.title} (why: {item.why})."

    hook_ok_context("UserPromptSubmit", context)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.stderr.write(f"never-say-it-twice prompt_submit warning: {exc}\n")
        raise SystemExit(0)
