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
    load_all,
    project_root_from_hook,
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
    root = project_root_from_hook(data)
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
    # Examples:
    #   remember: Leave settings alone because redesign in flight --scope src/settings/** --enforce
    #   nst: Never force-push main because team policy
    m = re.search(
        r"(?im)^\s*(?:nst|remember)\s*:\s*(.+)$",
        prompt,
    )
    if m:
        raw_line = m.group(1).strip()
        scope: list[str] = []
        enforce = False
        until = None
        # Pull trailing flags before splitting because/why.
        for sm in re.finditer(r"--scope\s+(\S+)", raw_line, flags=re.I):
            scope.append(sm.group(1).strip("\"'"))
        if re.search(r"--enforce\b", raw_line, flags=re.I):
            enforce = True
        um = re.search(r"--until\s+(\S+)", raw_line, flags=re.I)
        if um:
            until = um.group(1)
        cleaned = re.sub(r"\s--(?:scope|until)\s+\S+", "", raw_line, flags=re.I)
        cleaned = re.sub(r"\s--enforce\b", "", cleaned, flags=re.I).strip()
        parts = re.split(r"\s+because\s+", cleaned, maxsplit=1, flags=re.I)
        title = parts[0].strip().rstrip(".")
        why = (parts[1].strip() if len(parts) > 1 else "Captured from explicit remember directive")
        if title:
            existing = None
            for cand in load_all(root):
                if (
                    cand.kind == "decision"
                    and cand.status == "active"
                    and cand.title.strip().lower() == title.lower()
                ):
                    existing = cand
                    break
            if existing:
                context += (
                    f"\n\nDecision already active as {existing.id}: {existing.title} "
                    f"(why: {existing.why}). Not duplicating."
                )
            else:
                item = remember(
                    title,
                    why,
                    who="user",
                    scope=scope,
                    until=until,
                    enforce=enforce,
                    source="prompt",
                    root=root,
                )
                context += (
                    f"\n\nCaptured decision {item.id}: {item.title} (why: {item.why}"
                    + (f"; scope: {', '.join(item.scope)}" if item.scope else "")
                    + ("; enforced" if item.enforce else "")
                    + ")."
                )

    hook_ok_context("UserPromptSubmit", context)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.stderr.write(f"never-say-it-twice prompt_submit warning: {exc}\n")
        raise SystemExit(0)
