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
    if cwd:
        return Path(cwd).resolve()
    return Path(os.getcwd()).resolve()


def project_root_from_hook(data: dict[str, Any] | None = None) -> Path:
    """Prefer CLAUDE_PROJECT_DIR; fall back to hook JSON cwd; then process cwd."""
    data = data or {}
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env).resolve()
    hook_cwd = data.get("cwd") or data.get("working_directory")
    if hook_cwd:
        return Path(str(hook_cwd)).resolve()
    return Path(os.getcwd()).resolve()


def as_str_list(value: Any) -> list[str]:
    """Coerce YAML scalars/lists into a clean list of strings (never char-lists)."""
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, list):
        out: list[str] = []
        for item in value:
            if item is None:
                continue
            text = str(item).strip()
            if text:
                out.append(text)
        return out
    text = str(value).strip()
    return [text] if text else []


def safe_int(value: Any, default: int) -> int:
    try:
        if value is None or value is False:
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def memory_root(root: Path | None = None) -> Path:
    return (root or project_root()) / MEMORY_DIRNAME


def ensure_layout(root: Path | None = None) -> Path:
    base = memory_root(root)
    for sub in (DECISIONS, LESSONS, ARCHIVE):
        (base / sub).mkdir(parents=True, exist_ok=True)
    viol = base / VIOLATIONS
    if not viol.exists():
        atomic_write_text(viol, "{}\n")
    idx = base / INDEX
    if not idx.exists():
        write_json(idx, {"schema": SCHEMA_VERSION, "items": []})
    gitignore = base / ".gitignore"
    if not gitignore.exists():
        atomic_write_text(
            gitignore,
            "# Never commit secrets. Memory files are plain text.\n"
            "*.env\n*.pem\n*.key\ncredentials.json\n",
        )
    readme = base / "README.md"
    if not readme.exists():
        atomic_write_text(
            readme,
            "# Never Say It Twice memory\n\n"
            "Owned by the Never Say It Twice Claude Code plugin.\n"
            "Holds decisions, lessons, and enforcement counters for this project.\n"
            "Do not store secrets, tokens, or `.env` values here.\n",
        )
    return base


def atomic_write_text(path: Path, text: str) -> None:
    """Write text atomically (temp file + replace) to avoid torn reads."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise


def write_json(path: Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def slugify(text: str, limit: int = 40) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "item").strip().lower()).strip("-")
    return (s or "item")[:limit]


def new_id(prefix: str, title: str) -> str:
    digest = hashlib.sha1(f"{title}-{iso_now()}".encode()).hexdigest()[:6]
    return f"{prefix}-{utc_stamp()}-{digest}"


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    if text.startswith("---\r\n"):
        text = "---\n" + text[5:]
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end < 0:
        # Closing fence at EOF: "\n---" with optional CR.
        m = re.search(r"\n---\r?$", text[4:], re.M)
        if not m:
            return {}, text
        end = 4 + m.start()
        raw = text[4:end]
        body = ""
    else:
        raw = text[4:end]
        body = text[end + 5 :]
    meta: dict[str, Any] = {}
    key: str | None = None
    list_key: str | None = None
    nested_map = False
    for line in raw.splitlines():
        if not line.strip():
            continue
        # List item at any indent: "  - x" or "    - x"
        list_item = re.match(r"^(\s+)- (.+)$", line)
        if list_item and list_key:
            value = _parse_scalar(list_item.group(2).strip())
            target = meta
            if nested_map and key and isinstance(meta.get(key), dict):
                target = meta[key]
            target.setdefault(list_key, []).append(value)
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
            if nested.startswith("- "):
                continue
            if ":" not in nested:
                continue
            nk, nv = nested.split(":", 1)
            nk, nv = nk.strip(), nv.strip()
            if not isinstance(meta.get(key), dict):
                meta[key] = {}
            nested_map = True
            if nv == "[]":
                meta[key][nk] = []
                list_key = None
            elif nv == "":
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
                    if isinstance(nv, list):
                        if not nv:
                            lines.append(f"  {nk}: []")
                        else:
                            lines.append(f"  {nk}:")
                            for item in nv:
                                lines.append(f"    - {_dump_scalar(item)}")
                    else:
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
    match_tools: list[str] = field(
        default_factory=lambda: ["Edit", "Write", "MultiEdit", "Bash"]
    )
    bash_patterns: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    supersedes: str | None = None
    retired_reason: str | None = None
    failure_signature: str | None = None
    body: str = ""
    path: Path | None = None

    def to_meta(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA_VERSION,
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
        if not text.lstrip().startswith("---"):
            raise ValueError(f"missing YAML frontmatter: {path.name}")
        meta, body = parse_frontmatter(text)
        if not meta:
            raise ValueError(f"empty YAML frontmatter: {path.name}")
        if not (meta.get("id") or meta.get("title") or meta.get("kind")):
            raise ValueError(f"memory frontmatter lacks id/title/kind: {path.name}")
        match = meta.get("match") or {}
        if not isinstance(match, dict):
            match = {}
        tools = as_str_list(match.get("tools")) or ["Edit", "Write", "MultiEdit", "Bash"]
        # Older files may omit MultiEdit; keep Edit/Write enforcement covering it.
        if "Edit" in tools or "Write" in tools:
            if "MultiEdit" not in tools:
                tools = list(tools) + ["MultiEdit"]
        return cls(
            id=str(meta.get("id") or path.stem),
            kind=str(meta.get("kind") or ("lesson" if "lessons" in path.parts else "decision")),
            title=str(meta.get("title") or path.stem),
            why=str(meta.get("why") or ""),
            who=str(meta.get("who") or "user"),
            when=str(meta.get("when") or ""),
            scope=as_str_list(meta.get("scope")),
            until=meta.get("until"),
            until_files_missing=as_str_list(meta.get("until_files_missing")),
            until_branch_merged=meta.get("until_branch_merged"),
            status=str(meta.get("status") or "active"),
            source=str(meta.get("source") or "explicit"),
            enforce=bool(meta.get("enforce") or False),
            block_after=max(1, safe_int(meta.get("block_after"), 2)),
            match_tools=tools,
            bash_patterns=as_str_list(match.get("bash_patterns")),
            tags=as_str_list(meta.get("tags")),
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
    atomic_write_text(path, item.render())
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
    """True only when we can prove the named branch's tip is already in HEAD.

    Missing/typo branches do NOT auto-retire (false retire hurts more than a
    leftover rule). Current checkout of that branch also does not count as merged.
    """
    import subprocess

    branch = (branch or "").strip()
    if not branch or ".." in branch or branch.startswith("-"):
        return False

    try:
        head_branch = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if head_branch.returncode == 0 and head_branch.stdout.strip() == branch:
            return False

        tip = None
        for ref in (f"refs/heads/{branch}", f"refs/remotes/origin/{branch}"):
            r = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "--verify", ref],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if r.returncode == 0:
                tip = r.stdout.strip()
                break
        if not tip:
            # Branch gone: do not guess. User can nst retire explicitly.
            return False

        head = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if head.returncode != 0:
            return False
        if tip == head.stdout.strip():
            return False

        c = subprocess.run(
            ["git", "-C", str(root), "merge-base", "--is-ancestor", tip, "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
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
    atomic_write_text(base / INDEX_MD, "\n".join(lines))


def normalize_project_path(path: str, root: Path | None = None) -> str:
    """Make a tool path comparable to scope globs (project-relative, /-separated)."""
    if not path:
        return ""
    text = str(path).strip().replace("\\", "/")
    # file:// URIs
    if text.startswith("file://"):
        text = text[7:]
    proj = (root or project_root()).resolve()
    candidate = Path(text)
    try:
        if candidate.is_absolute():
            return str(candidate.resolve().relative_to(proj)).replace("\\", "/")
    except (ValueError, OSError):
        # Outside project: keep basename-ish absolute form without forcing a match.
        pass
    # Strip leading ./ and optional absolute prefix that still contains the project path.
    text = text.lstrip("./")
    proj_s = str(proj).replace("\\", "/").rstrip("/") + "/"
    if text.startswith(proj_s):
        text = text[len(proj_s) :]
    return text


def scope_pattern_base(pattern: str) -> str:
    """Strip trailing globs so 'src/settings/**' → 'src/settings' for prefix/cmd checks."""
    p = (pattern or "").replace("\\", "/").lstrip("./")
    p = re.sub(r"(/\*\*)+$", "", p)
    p = re.sub(r"/\*$", "", p)
    return p.rstrip("/")


def glob_match(path: str, patterns: Iterable[str], root: Path | None = None) -> bool:
    if not patterns:
        return True
    norm = normalize_project_path(path, root)
    if not norm:
        return False
    for pat in patterns:
        p = pat.replace("\\", "/").lstrip("./")
        if fnmatch(norm, p) or fnmatch(Path(norm).name, p):
            return True
        base = scope_pattern_base(p)
        # directory prefix: src/settings matches src/settings/foo.ts
        if base and (norm == base or norm.startswith(base + "/")):
            return True
        # **/foo style
        if p.startswith("**/") and (fnmatch(norm, p[3:]) or fnmatch(Path(norm).name, p[3:])):
            return True
    return False


def collect_tool_paths(tool_input: dict[str, Any], root: Path | None = None) -> list[str]:
    """Gather every file path a tool call might touch (Edit/Write/MultiEdit)."""
    paths: list[str] = []
    for key in ("file_path", "path", "filePath"):
        if tool_input.get(key):
            paths.append(normalize_project_path(str(tool_input[key]), root))
    edits = tool_input.get("edits")
    if isinstance(edits, list):
        for edit in edits:
            if not isinstance(edit, dict):
                continue
            for key in ("file_path", "path", "filePath"):
                if edit.get(key):
                    paths.append(normalize_project_path(str(edit[key]), root))
    # Dedupe while preserving order
    seen: set[str] = set()
    out: list[str] = []
    for p in paths:
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return out


def item_applies_to_path(item: MemoryItem, path: str | None, root: Path | None = None) -> bool:
    if not item.scope:
        return True
    if not path:
        return True  # unknown path: keep in session summary; enforcement uses stricter match
    return glob_match(path, item.scope, root)


def bash_hits_scope(command: str, scope: list[str]) -> bool:
    """Heuristic: does a Bash command clearly target a scoped path?"""
    cmd = command or ""
    if not cmd or not scope:
        return False
    for pat in scope:
        base = scope_pattern_base(pat)
        if not base or len(base) < 3:
            continue
        # Prefer path-like tokens; avoid matching tiny fragments.
        if base in cmd:
            return True
        # Quoted / escaped variants
        if base.replace("/", r"\/") in cmd:
            return True
    return False


def item_matches_tool(
    item: MemoryItem,
    tool: str,
    tool_input: dict[str, Any],
    root: Path | None = None,
) -> bool:
    tools = item.match_tools or ["Edit", "Write", "MultiEdit", "Bash"]
    # MultiEdit is an Edit/Write family tool; treat it as covered by either.
    aliases = {tool}
    if tool == "MultiEdit":
        aliases.update({"Edit", "Write", "MultiEdit"})
    if not any(
        t in aliases or t.lower() == tool.lower() for t in tools
    ):
        return False
    if tool in ("Edit", "Write", "MultiEdit"):
        paths = collect_tool_paths(tool_input, root)
        if not item.scope:
            return True
        # Scoped rule: only match when we can see an in-scope path.
        if not paths:
            return False
        return any(glob_match(p, item.scope, root) for p in paths)
    if tool == "Bash":
        cmd = str(tool_input.get("command") or "")
        if item.bash_patterns:
            try:
                return any(re.search(pat, cmd) for pat in item.bash_patterns)
            except re.error:
                return False
        # Without bash patterns, match only when the command clearly targets scoped paths.
        if item.scope:
            return bash_hits_scope(cmd, item.scope)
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
        match_tools=match_tools or ["Edit", "Write", "MultiEdit", "Bash"],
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
        match_tools=["Edit", "Write", "MultiEdit", "Bash"],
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
            f"(or `nst remember`) so it is stored under {MEMORY_DIRNAME}/decisions/ "
            "with why, who, when, and scope — do not only reply in chat."
        )
    decisions = [i for i in items if i.kind == "decision"]
    lessons = [i for i in items if i.kind == "lesson"]
    enforced = [i for i in decisions if i.enforce]
    lines = [
        "Never Say It Twice — active project memory (respect these; do not re-ask):",
        f"Summary: {len(decisions)} decision(s), {len(lessons)} lesson(s)"
        + (f", {len(enforced)} enforced" if enforced else "")
        + f". Full index: {MEMORY_DIRNAME}/INDEX.md",
        "",
    ]
    for item in items[:limit]:
        scope = ", ".join(item.scope) if item.scope else "whole project"
        until = f"; until {item.until}" if item.until else ""
        enforce = " [ENFORCED: repeated breaks are blocked via PreToolUse]" if item.enforce else ""
        lines.append(f"- [{item.kind}/{item.id}] {item.title}")
        lines.append(f"  why: {item.why or '(missing — enrich with remember/learn-failure)'}")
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
        "If a rule no longer applies, retire it (retire skill / `nst retire`) instead of stacking a contradiction. "
        "If something fails for a project-specific reason, record a lesson (learn-failure skill)."
    )
    return "\n".join(lines)


def relevant_for_prompt(items: list[MemoryItem], prompt: str) -> list[MemoryItem]:
    """Prefer prompt-relevant memories; always keep enforced decisions and unscored project-wide rules."""
    if not items:
        return []
    words = {w.lower() for w in re.findall(r"[a-zA-Z0-9_./*-]{3,}", prompt or "")}
    # Path-ish tokens from the prompt boost scope hits.
    path_tokens = {w for w in words if "/" in w or w.endswith("**")}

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
        for pt in path_tokens:
            if item.scope and any(
                pt in s or scope_pattern_base(s) in pt or pt in scope_pattern_base(s)
                for s in item.scope
            ):
                score += 3
        # Always keep enforced decisions visible.
        if item.enforce:
            score += 10
        if item.kind == "lesson":
            score += 1
        # Project-wide (no scope) stays available as light context.
        if score > 0 or not item.scope or item.enforce:
            scored.append((score, item))

    if not words:
        # No tokens: keep enforced + project-wide + all (cap later).
        return items[:20]

    scored.sort(key=lambda t: (-t[0], t[1].when))
    picked = [i for s, i in scored if s > 0]
    if not picked:
        picked = list(items)
    # Deduplicate while preserving score order
    seen: set[str] = set()
    out: list[MemoryItem] = []
    for item in picked:
        if item.id in seen:
            continue
        seen.add(item.id)
        out.append(item)
        if len(out) >= 20:
            break
    return out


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


def extract_tool_path(tool_input: dict[str, Any], root: Path | None = None) -> str | None:
    paths = collect_tool_paths(tool_input, root)
    return paths[0] if paths else None
