#!/usr/bin/env python3
"""PostToolUseFailure: auto-capture a lesson stub from the failure."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nst_lib import (  # noqa: E402
    extract_tool_path,
    learn_lesson,
    project_root_from_hook,
    read_stdin_json,
    redact,
)


def summarize_error(tool: str, tool_input: dict, error: str, root) -> tuple[str, str, str]:
    err = redact((error or "").strip())
    path = extract_tool_path(tool_input, root) or ""
    cmd = str(tool_input.get("command") or "")
    sig_src = err or cmd or tool
    # Compact signature: first meaningful line + key tokens.
    first = next((ln.strip() for ln in sig_src.splitlines() if ln.strip()), tool)
    first = re.sub(r"\s+", " ", first)[:160]
    title = f"Failure in {tool}" + (f" on {path}" if path else "")
    if "test" in (cmd + err).lower():
        title = "Test failure: " + first[:80]
    elif "npm" in cmd or "pnpm" in cmd or "yarn" in cmd:
        title = "Package/script failure: " + first[:80]
    why = f"Tool {tool} failed. {first}"
    return title[:120], why[:400], first


def main() -> int:
    data = read_stdin_json()
    tool = str(data.get("tool_name") or data.get("tool") or "unknown")
    tool_input = data.get("tool_input") or data.get("input") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}
    error = str(
        data.get("error")
        or data.get("message")
        or data.get("tool_error")
        or data.get("stderr")
        or ""
    )
    # Some hosts nest the result.
    result = data.get("tool_result") or data.get("result") or {}
    if not error and isinstance(result, dict):
        error = str(result.get("error") or result.get("stderr") or result.get("output") or "")

    root = project_root_from_hook(data)
    title, why, sig = summarize_error(tool, tool_input, error, root)
    path = extract_tool_path(tool_input, root)
    scope = []
    if path:
        # Scope lesson to the directory of the file, when known.
        p = Path(path)
        scope = [str(p.parent).lstrip("./") + "/**" if str(p.parent) not in ("", ".") else str(p)]

    item = learn_lesson(
        title,
        why,
        scope=scope,
        failure_signature=sig,
        body=f"Auto-captured from PostToolUseFailure.\n\n```\n{redact(error)[:1500]}\n```",
        who="system",
        root=root,
    )
    context = (
        f"Never Say It Twice recorded lesson {item.id}: {item.title}. "
        f"Why/how the project really works: {item.why}. "
        "Next session will be reminded so this failure is not repeated. "
        "Enrich the lesson with the learn-failure skill if you learn a clearer root cause."
    )
    payload = {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUseFailure",
            "additionalContext": context,
        }
    }
    sys.stdout.write(json.dumps(payload))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.stderr.write(f"never-say-it-twice post_tool_failure warning: {exc}\n")
        sys.stdout.write("{}")
        raise SystemExit(0)
