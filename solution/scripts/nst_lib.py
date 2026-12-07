#!/usr/bin/env python3
"""Shared library for Never Say It Twice project memory.

All durable state lives under <project>/.never-say-it-twice/ as plain files.
No network calls. Stdlib only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from fnmatch import fnmatch
from pathlib import Path
from typing import Any, Iterable

MEMORY_DIRNAME = ".never-say-it-twice"
DECISIONS = "decisions"
LESSONS = "lessons"
ARCHIVE = "archive"
VIOLATIONS = "violations.json"
INDEX = "index.json"
INDEX_MD = "INDEX.md"
SCHEMA_VERSION = 1

SECRET_RE = re.compile(
    r"("
    r"sk-(?:ant-)?[A-Za-z0-9_-]{20,}"
    r"|(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{30,}"
    r"|github_pat_[A-Za-z0-9_]{30,}"
    r"|npm_[A-Za-z0-9]{30,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|xox[abprs]-[A-Za-z0-9-]{10,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|[Bb]earer [A-Za-z0-9._~+/-]{20,}"
    r"|[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@"
    r")",
    re.I,
)

ENV_ASSIGN_RE = re.compile(
    r"\b([A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASS|CREDENTIALS?|AUTH|API[_-]?KEY)[A-Z0-9_]*)\s*=\s*([^\s\"']+)",
    re.I,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_stamp() -> str:
    return utc_now().strftime("%Y%m%dT%H%M%SZ")


def iso_now() -> str:
    return utc_now().replace(microsecond=0).isoformat().replace("+00:00", "Z")


def redact(text: str) -> str:
    if not text:
        return text
    out = SECRET_RE.sub("[redacted-secret]", text)
    out = ENV_ASSIGN_RE.sub(r"\1=[redacted-secret]", out)
    return out


def project_root(cwd: str | Path | None = None) -> Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env).resolve()
    return Path(cwd or os.getcwd()).resolve()


def memory_root(root: Path | None = None) -> Path:
    return (root or project_root()) / MEMORY_DIRNAME


def ensure_layout(root: Path | None = None) -> Path:
    base = memory_root(root)
    for sub in (DECISIONS, LESSONS, ARCHIVE):
        (base / sub).mkdir(parents=True, exist_ok=True)
    viol = base / VIOLATIONS
    if not viol.exists():
        viol.write_text("{}\n", encoding="utf-8")
    idx = base / INDEX
    if not idx.exists():
        write_json(idx, {"schema": SCHEMA_VERSION, "items": []})
    gitignore = base / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text(
            "# Never commit secrets. Memory files are plain text.\n"
            "*.env\n*.pem\n*.key\ncredentials.json\n",
            encoding="utf-8",
        )
    readme = base / "README.md"
    if not readme.exists():
        readme.write_text(
            "# Never Say It Twice memory\n\n"
            "Owned by the Never Say It Twice Claude Code plugin.\n"
            "Holds decisions, lessons, and enforcement counters for this project.\n"
            "Do not store secrets, tokens, or `.env` values here.\n",
            encoding="utf-8",
        )
    return base


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def slugify(text: str, limit: int = 40) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "item").strip().lower()).strip("-")
    return (s or "item")[:limit]


def new_id(prefix: str, title: str) -> str:
    digest = hashlib.sha1(f"{title}-{iso_now()}".encode()).hexdigest()[:6]
    return f"{prefix}-{utc_stamp()}-{digest}"


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end < 0:
        return {}, text
    raw = text[4:end]
    body = text[end + 5 :]
    meta: dict[str, Any] = {}
    key: str | None = None
    list_key: str | None = None
    nested_map = False
    for line in raw.splitlines():
        if not line.strip():
            continue
        if line.startswith("  - ") and list_key:
            target = meta
            if nested_map and key and isinstance(meta.get(key), dict):
                target = meta[key]
                target.setdefault(list_key, []).append(_parse_scalar(line[4:].strip()))
            else:
                meta.setdefault(list_key, []).append(_parse_scalar(line[4:].strip()))
            continue
        if ":" in line and not line.startswith(" "):
            key, val = line.split(":", 1)
            key = key.strip()
            val = val.strip()
            list_key = None
            nested_map = False
            if val == "[]":
                meta[key] = []
            elif val == "{}":
                meta[key] = {}
            elif val == "":
                # Ambiguous until next indented line; default to map for known nested keys.
                if key in ("match", "meta"):
                    meta[key] = {}
                    nested_map = True
                else:
                    meta[key] = []
                    list_key = key
            else:
                meta[key] = _parse_scalar(val)
        elif line.startswith("  ") and key:
            nested = line.strip()
            if ":" not in nested:
                continue
            nk, nv = nested.split(":", 1)
            nk, nv = nk.strip(), nv.strip()
            if not isinstance(meta.get(key), dict):
                meta[key] = {}
            nested_map = True
            if nv == "":
                meta[key][nk] = []
                list_key = nk
            else:
                meta[key][nk] = _parse_scalar(nv)
                list_key = None
    return meta, body


def _parse_scalar(val: str) -> Any:
    if val in ("null", "Null", "~", ""):
        return None
    if val in ("true", "True"):
        return True
    if val in ("false", "False"):
        return False
    if re.fullmatch(r"-?\d+", val):
        return int(val)
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        parts = [p.strip() for p in inner.split(",")]
        return [_parse_scalar(p) for p in parts]
    return val


def dump_frontmatter(meta: dict[str, Any]) -> str:
    lines = ["---"]
    for key in sorted(meta.keys()):
        val = meta[key]
        if isinstance(val, list):
            if not val:
                lines.append(f"{key}: []")
            else:
                lines.append(f"{key}:")
                for item in val:
                    lines.append(f"  - {_dump_scalar(item)}")
        elif isinstance(val, dict):
            if not val:
                lines.append(f"{key}: {{}}")
            else:
                lines.append(f"{key}:")
                for nk, nv in val.items():
                    lines.append(f"  {nk}: {_dump_scalar(nv)}")
        else:
            lines.append(f"{key}: {_dump_scalar(val)}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def _dump_scalar(val: Any) -> str:
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, list):
        if not val:
            return "[]"
        return "[" + ", ".join(_dump_scalar(v) for v in val) + "]"
    s = str(val)
    if any(c in s for c in ":#{}[]&*!|>'\"%@`") or s == "" or s.strip() != s:
        return json.dumps(s)
    return s


@dataclass
class MemoryItem:
    id: str
    kind: str  # decision | lesson
    title: str
    why: str = ""
    who: str = "user"
    when: str = field(default_factory=iso_now)
    scope: list[str] = field(default_factory=list)
    until: str | None = None
    until_files_missing: list[str] = field(default_factory=list)
    until_branch_merged: str | None = None
    status: str = "active"  # active | retired | superseded | stale
    source: str = "explicit"
    enforce: bool = False
    block_after: int = 2
    match_tools: list[str] = field(default_factory=lambda: ["Edit", "Write", "Bash"])
    bash_patterns: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    supersedes: str | None = None
    retired_reason: str | None = None
    failure_signature: str | None = None
    body: str = ""
    path: Path | None = None

    def to_meta(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "why": self.why,
            "who": self.who,
            "when": self.when,
            "scope": list(self.scope),
            "until": self.until,
            "until_files_missing": list(self.until_files_missing),
            "until_branch_merged": self.until_branch_merged,
            "status": self.status,
            "source": self.source,
            "enforce": self.enforce,
            "block_after": self.block_after,
            "match": {
                "tools": list(self.match_tools),
                "bash_patterns": list(self.bash_patterns),
            },
            "tags": list(self.tags),
            "supersedes": self.supersedes,
            "retired_reason": self.retired_reason,
            "failure_signature": self.failure_signature,
        }

    def render(self) -> str:
        meta = self.to_meta()
        body = (self.body or "").rstrip() + "\n"
        return dump_frontmatter(meta) + "\n" + body

    @classmethod
    def from_file(cls, path: Path) -> "MemoryItem":
        text = path.read_text(encoding="utf-8")
        meta, body = parse_frontmatter(text)
        match = meta.get("match") or {}
        if not isinstance(match, dict):
            match = {}
        return cls(
            id=str(meta.get("id") or path.stem),
            kind=str(meta.get("kind") or ("lesson" if "lessons" in str(path) else "decision")),
            title=str(meta.get("title") or path.stem),
            why=str(meta.get("why") or ""),
            who=str(meta.get("who") or "user"),
            when=str(meta.get("when") or ""),
            scope=list(meta.get("scope") or []),
            until=meta.get("until"),
            until_files_missing=list(meta.get("until_files_missing") or []),
            until_branch_merged=meta.get("until_branch_merged"),
            status=str(meta.get("status") or "active"),
            source=str(meta.get("source") or "explicit"),
            enforce=bool(meta.get("enforce") or False),
            block_after=int(meta.get("block_after") or 2),
            match_tools=list(match.get("tools") or ["Edit", "Write", "Bash"]),
            bash_patterns=list(match.get("bash_patterns") or []),
            tags=list(meta.get("tags") or []),
            supersedes=meta.get("supersedes"),
            retired_reason=meta.get("retired_reason"),
            failure_signature=meta.get("failure_signature"),
            body=body.strip(),
            path=path,
        )


def item_path(base: Path, item: MemoryItem) -> Path:
    folder = LESSONS if item.kind == "lesson" else DECISIONS
    return base / folder / f"{item.id}-{slugify(item.title)}.md"


def save_item(item: MemoryItem, root: Path | None = None) -> Path:
    base = ensure_layout(root)
    item.title = redact(item.title)
    item.why = redact(item.why)
    item.body = redact(item.body or "")
    if item.retired_reason:
        item.retired_reason = redact(item.retired_reason)
    if item.failure_signature:
        item.failure_signature = redact(item.failure_signature)
    path = item.path or item_path(base, item)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(item.render(), encoding="utf-8")
    item.path = path
    rebuild_index(root)
    return path


def load_all(root: Path | None = None) -> list[MemoryItem]:
    base = ensure_layout(root)
    items: list[MemoryItem] = []
    for folder in (DECISIONS, LESSONS):
        for path in sorted((base / folder).glob("*.md")):
            try:
                items.append(MemoryItem.from_file(path))
            except Exception:
                continue
    return items


def parse_until(until: str | None) -> datetime | None:
    if not until:
        return None
    text = until.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def path_exists_in_project(root: Path, pattern: str) -> bool:
    # Glob relative to project. If nothing matches, the scoped place is gone.
    if any(ch in pattern for ch in "*?["):
        return any(root.glob(pattern))
    return (root / pattern).exists()


def branch_merged(root: Path, branch: str) -> bool:
    # Best-effort: treat missing local branch + main containing tip as merged, else False.
    import subprocess

    try:
        # If branch ref is gone locally, assume merged/deleted.
        r = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", f"refs/heads/{branch}"],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            return True
        tip = r.stdout.strip()
        c = subprocess.run(
            ["git", "-C", str(root), "merge-base", "--is-ancestor", tip, "HEAD"],
            capture_output=True,
            text=True,
        )
        return c.returncode == 0
    except Exception:
        return False


def refresh_status(item: MemoryItem, root: Path) -> MemoryItem:
    if item.status in ("retired", "superseded"):
        return item
    until_dt = parse_until(item.until)
    if until_dt and utc_now() >= until_dt:
        item.status = "retired"
        item.retired_reason = item.retired_reason or f"Expired at {item.until}"
        return item
    if item.until_files_missing:
        # Retire when ALL listed files/globs are missing (condition met).
        if all(not path_exists_in_project(root, p) for p in item.until_files_missing):
            item.status = "retired"
            item.retired_reason = item.retired_reason or (
                "until_files_missing condition met: " + ", ".join(item.until_files_missing)
            )
            return item
    if item.until_branch_merged:
        if branch_merged(root, item.until_branch_merged):
            item.status = "retired"
            item.retired_reason = item.retired_reason or (
                f"Branch {item.until_branch_merged} merged or removed"
            )
            return item
    # Stale if every scoped path is gone while still active.
    if item.scope and all(not path_exists_in_project(root, p) for p in item.scope):
        item.status = "stale"
        item.retired_reason = item.retired_reason or "Scoped paths no longer exist in the project"
    return item


def active_items(root: Path | None = None, persist: bool = True) -> list[MemoryItem]:
    proj = root or project_root()
    items = load_all(proj)
    changed = False
    out: list[MemoryItem] = []
    for item in items:
        before = item.status
        item = refresh_status(item, proj)
        if item.status != before and persist and item.path:
            save_item(item, proj)
            changed = True
        if item.status == "active":
            out.append(item)
    if changed:
        rebuild_index(proj)
    return out


def rebuild_index(root: Path | None = None) -> None:
    proj = root or project_root()
    base = ensure_layout(proj)
    items = load_all(proj)
    payload = {
        "schema": SCHEMA_VERSION,
        "updated": iso_now(),
        "items": [
            {
                "id": i.id,
                "kind": i.kind,
                "title": i.title,
                "status": i.status,
                "scope": i.scope,
                "path": str(i.path.relative_to(proj)) if i.path else None,
                "enforce": i.enforce,
            }
            for i in items
        ],
    }
    write_json(base / INDEX, payload)
    lines = [
        "# Never Say It Twice — memory index",
        "",
        f"Updated: {iso_now()}",
        "",
        "## Active",
        "",
    ]
    active = [i for i in items if i.status == "active"]
    if not active:
        lines.append("_None yet._")
    else:
        for i in active:
            scope = ", ".join(i.scope) if i.scope else "project-wide"
            lines.append(f"- **{i.id}** ({i.kind}): {i.title} — _{i.why}_ [{scope}]")
    lines.extend(["", "## Retired / stale", ""])
    other = [i for i in items if i.status != "active"]
    if not other:
        lines.append("_None._")
    else:
        for i in other:
            lines.append(f"- **{i.id}** [{i.status}]: {i.title} — {i.retired_reason or ''}")
    lines.append("")
    (base / INDEX_MD).write_text("\n".join(lines), encoding="utf-8")


def glob_match(path: str, patterns: Iterable[str]) -> bool:
    if not patterns:
        return True
    norm = path.lstrip("./")
    for pat in patterns:
        p = pat.lstrip("./")
        if fnmatch(norm, p) or fnmatch(Path(norm).name, p):
            return True
        # directory prefix: src/settings matches src/settings/foo.ts
        if not any(ch in p for ch in "*?[") and (norm == p or norm.startswith(p.rstrip("/") + "/")):
            return True
    return False


def item_applies_to_path(item: MemoryItem, path: str | None) -> bool:
    if not item.scope:
        return True
    if not path:
        return True  # unknown path: keep in session summary, but enforcement uses path
    return glob_match(path, item.scope)


def item_matches_tool(item: MemoryItem, tool: str, tool_input: dict[str, Any]) -> bool:
    tools = item.match_tools or ["Edit", "Write", "Bash"]
    if tool not in tools and not any(t.lower() == tool.lower() for t in tools):
        return False
    if tool in ("Edit", "Write", "MultiEdit"):
        path = tool_input.get("file_path") or tool_input.get("path") or ""
        if item.scope and path and not glob_match(path, item.scope):
            return False
        return True
    if tool == "Bash":
        cmd = str(tool_input.get("command") or "")
        if item.bash_patterns:
            return any(re.search(pat, cmd) for pat in item.bash_patterns)
        # Without bash patterns, block destructive edits only when command clearly targets scoped paths.
        if item.scope:
            return any(s.rstrip("/") in cmd for s in item.scope)
        return False
    return False


def load_violations(root: Path | None = None) -> dict[str, Any]:
    base = ensure_layout(root)
    data = read_json(base / VIOLATIONS, {})
    return data if isinstance(data, dict) else {}


def save_violations(data: dict[str, Any], root: Path | None = None) -> None:
    base = ensure_layout(root)
    write_json(base / VIOLATIONS, data)


def record_violation(item_id: str, detail: str, root: Path | None = None) -> int:
    data = load_violations(root)
    entry = data.get(item_id) or {"count": 0, "events": []}
    entry["count"] = int(entry.get("count") or 0) + 1
    events = list(entry.get("events") or [])
    events.append({"when": iso_now(), "detail": redact(detail)[:300]})
    entry["events"] = events[-20:]
    data[item_id] = entry
    save_violations(data, root)
    return entry["count"]


def violation_count(item_id: str, root: Path | None = None) -> int:
    data = load_violations(root)
    entry = data.get(item_id) or {}
    return int(entry.get("count") or 0)


def remember(
    title: str,
    why: str,
    *,
    who: str = "user",
    scope: list[str] | None = None,
    until: str | None = None,
    until_files_missing: list[str] | None = None,
    until_branch_merged: str | None = None,
    enforce: bool = False,
    block_after: int = 2,
    bash_patterns: list[str] | None = None,
    match_tools: list[str] | None = None,
    tags: list[str] | None = None,
    body: str = "",
    source: str = "explicit",
    supersedes: str | None = None,
    root: Path | None = None,
) -> MemoryItem:
    proj = root or project_root()
    item = MemoryItem(
        id=new_id("d", title),
        kind="decision",
        title=title.strip(),
        why=why.strip(),
        who=who,
        when=iso_now(),
        scope=scope or [],
        until=until,
        until_files_missing=until_files_missing or [],
        until_branch_merged=until_branch_merged,
        status="active",
        source=source,
        enforce=enforce,
        block_after=block_after,
        match_tools=match_tools or ["Edit", "Write", "Bash"],
        bash_patterns=bash_patterns or [],
        tags=tags or [],
        supersedes=supersedes,
        body=body.strip(),
    )
    if supersedes:
        for existing in load_all(proj):
            if existing.id == supersedes and existing.status == "active":
                existing.status = "superseded"
                existing.retired_reason = f"Superseded by {item.id}"
                save_item(existing, proj)
    save_item(item, proj)
    return item


def learn_lesson(
    title: str,
    why: str,
    *,
    scope: list[str] | None = None,
    failure_signature: str | None = None,
    body: str = "",
    who: str = "system",
    root: Path | None = None,
) -> MemoryItem:
    # Deduplicate by similar signature/title.
    proj = root or project_root()
    sig = (failure_signature or title).strip().lower()
    for existing in load_all(proj):
        if existing.kind != "lesson" or existing.status != "active":
            continue
        existing_sig = (existing.failure_signature or existing.title).strip().lower()
        if existing_sig == sig or existing.title.lower() == title.strip().lower():
            existing.why = why.strip() or existing.why
            if body:
                existing.body = (existing.body + "\n\n" + body.strip()).strip()
            save_item(existing, proj)
            return existing
    item = MemoryItem(
        id=new_id("l", title),
        kind="lesson",
        title=title.strip(),
        why=why.strip(),
        who=who,
        when=iso_now(),
        scope=scope or [],
        status="active",
        source="failure",
        enforce=False,
        failure_signature=failure_signature,
        body=body.strip(),
        match_tools=["Edit", "Write", "Bash"],
    )
    save_item(item, proj)
    return item


def retire(item_id: str, reason: str, root: Path | None = None) -> MemoryItem | None:
    proj = root or project_root()
    for item in load_all(proj):
        if item.id == item_id or (item.path and item.path.name.startswith(item_id)):
            item.status = "retired"
            item.retired_reason = reason.strip() or "Retired"
            save_item(item, proj)
            return item
    return None


def format_injection(items: list[MemoryItem], *, limit: int = 30) -> str:
    if not items:
        return (
            "Never Say It Twice: no active project memory yet. "
            "When the user agrees a lasting rule, call the remember skill "
            f"or write under {MEMORY_DIRNAME}/decisions/."
        )
    lines = [
        "Never Say It Twice — active project memory (respect these; do not re-ask):",
        "",
    ]
    for item in items[:limit]:
        scope = ", ".join(item.scope) if item.scope else "whole project"
        until = f"; until {item.until}" if item.until else ""
        enforce = " [ENFORCED: repeated breaks are blocked]" if item.enforce else ""
        lines.append(f"- [{item.kind}/{item.id}] {item.title}")
        lines.append(f"  why: {item.why}")
        lines.append(f"  who: {item.who}; when: {item.when}; where: {scope}{until}{enforce}")
        if item.kind == "lesson" and item.failure_signature:
            lines.append(f"  failure signature: {item.failure_signature}")
        if item.body:
            snippet = " ".join(item.body.strip().split())[:240]
            lines.append(f"  note: {snippet}")
    if len(items) > limit:
        lines.append(f"... and {len(items) - limit} more in {MEMORY_DIRNAME}/INDEX.md")
    lines.append("")
    lines.append(
        "If a rule no longer applies, retire it (retire skill) instead of stacking a contradiction. "
        "If something fails for a project-specific reason, record a lesson (learn-failure skill)."
    )
    return "\n".join(lines)


def relevant_for_prompt(items: list[MemoryItem], prompt: str) -> list[MemoryItem]:
    words = {w.lower() for w in re.findall(r"[a-zA-Z0-9_./-]{3,}", prompt or "")}
    if not words:
        return items
    scored: list[tuple[int, MemoryItem]] = []
    for item in items:
        hay = " ".join(
            [
                item.title,
                item.why,
                item.body,
                " ".join(item.scope),
                " ".join(item.tags),
                item.failure_signature or "",
            ]
        ).lower()
        score = sum(1 for w in words if w in hay)
        # Always keep enforced decisions.
        if item.enforce:
            score += 5
        if item.kind == "lesson":
            score += 1
        if score > 0 or not item.scope:
            scored.append((score, item))
    scored.sort(key=lambda t: (-t[0], t[1].when), reverse=False)
    scored.sort(key=lambda t: -t[0])
    # Prefer relevant; fall back to all if nothing matched.
    picked = [i for s, i in scored if s > 0] or items
    return picked[:20]


def find_claude_md_conflicts(root: Path | None = None) -> list[str]:
    proj = root or project_root()
    claude = proj / "CLAUDE.md"
    if not claude.exists():
        return []
    text = claude.read_text(encoding="utf-8")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    issues: list[str] = []
    # Duplicate lines
    seen: dict[str, int] = {}
    for ln in lines:
        key = ln.lower()
        seen[key] = seen.get(key, 0) + 1
    for key, count in seen.items():
        if count > 1 and len(key) > 20:
            issues.append(f"Duplicate instruction ({count}x): {key[:80]}")
    # Active memory vs CLAUDE.md contradictions: naive "don't X" / "always X" pairs
    lower = text.lower()
    for item in active_items(proj, persist=False):
        title_l = item.title.lower()
        if "don't" in title_l or "do not" in title_l or "never" in title_l:
            # look for opposite encouragement
            affirmative = re.sub(r"\b(don't|do not|never)\b", "", title_l).strip()
            if affirmative and affirmative in lower and ("always" in lower or "must" in lower):
                issues.append(
                    f"Possible contradiction between CLAUDE.md and memory {item.id}: {item.title}"
                )
    return issues[:20]


def read_stdin_json() -> dict[str, Any]:
    raw = sys.stdin.read()
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def emit(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj))
    sys.stdout.flush()


def hook_ok_context(event: str, context: str, **extra: Any) -> None:
    payload: dict[str, Any] = {
        "hookSpecificOutput": {
            "hookEventName": event,
            "additionalContext": context[:9500],
        }
    }
    payload.update(extra)
    emit(payload)


def extract_tool_path(tool_input: dict[str, Any]) -> str | None:
    for key in ("file_path", "path", "filePath"):
        if tool_input.get(key):
            return str(tool_input[key])
    edits = tool_input.get("edits")
    if isinstance(edits, list) and edits:
        first = edits[0] if isinstance(edits[0], dict) else {}
        if first.get("file_path"):
            return str(first["file_path"])
    return None
