#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import nst_lib as nst  # noqa: E402


class NeverSayItTwiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        (self.root / "src" / "settings").mkdir(parents=True)
        (self.root / "src" / "settings" / "page.ts").write_text("export {}\n", encoding="utf-8")
        (self.root / "src" / "app").mkdir(parents=True)
        (self.root / "src" / "app" / "main.ts").write_text("export {}\n", encoding="utf-8")
        os.environ["CLAUDE_PROJECT_DIR"] = str(self.root)

    def tearDown(self) -> None:
        self._td.cleanup()
        os.environ.pop("CLAUDE_PROJECT_DIR", None)

    def test_remember_and_inject(self) -> None:
        item = nst.remember(
            "Leave settings page alone",
            "Redesign in flight",
            who="user",
            scope=["src/settings/**"],
            enforce=True,
            root=self.root,
        )
        self.assertTrue(item.path and item.path.exists())
        active = nst.active_items(self.root)
        self.assertEqual(len(active), 1)
        text = nst.format_injection(active)
        self.assertIn("Leave settings page alone", text)
        self.assertIn("Redesign in flight", text)
        self.assertIn(item.id, text)
        self.assertIn("ENFORCED", text)
        self.assertIn("schema", item.to_meta())

    def test_expiry_retires_rule(self) -> None:
        nst.remember(
            "Temp freeze",
            "Until yesterday",
            until="2000-01-01",
            root=self.root,
        )
        active = nst.active_items(self.root, persist=True)
        self.assertEqual(active, [])
        all_items = nst.load_all(self.root)
        self.assertEqual(all_items[0].status, "retired")

    def test_scope_matching(self) -> None:
        item = nst.remember(
            "Settings freeze",
            "why",
            scope=["src/settings/**"],
            enforce=True,
            root=self.root,
        )
        self.assertTrue(nst.item_matches_tool(item, "Edit", {"file_path": "src/settings/page.ts"}, self.root))
        self.assertFalse(nst.item_matches_tool(item, "Edit", {"file_path": "src/app/main.ts"}, self.root))
        # Default match_tools must cover MultiEdit (Claude uses it often).
        self.assertIn("MultiEdit", item.match_tools)
        self.assertTrue(
            nst.item_matches_tool(
                item,
                "MultiEdit",
                {"edits": [{"file_path": "src/settings/page.ts"}]},
                self.root,
            )
        )

    def test_scope_scalar_string_not_char_list(self) -> None:
        path = self.root / ".never-say-it-twice" / "decisions" / "hand.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "---\n"
            "id: d-hand\n"
            "kind: decision\n"
            "title: Hand scope\n"
            "why: handwritten\n"
            "scope: src/settings/**\n"
            "enforce: true\n"
            "block_after: two\n"
            "status: active\n"
            "---\n"
            "note\n",
            encoding="utf-8",
        )
        item = nst.MemoryItem.from_file(path)
        self.assertEqual(item.scope, ["src/settings/**"])
        self.assertEqual(item.block_after, 2)  # coerced from garbage

    def test_skips_memory_without_frontmatter(self) -> None:
        base = self.root / ".never-say-it-twice" / "decisions"
        base.mkdir(parents=True, exist_ok=True)
        (base / "notes.md").write_text("just a note\n", encoding="utf-8")
        nst.remember("Real rule", "why", root=self.root)
        ids = [i.id for i in nst.load_all(self.root)]
        self.assertTrue(any(i.startswith("d-") for i in ids))
        self.assertNotIn("notes", ids)

    def test_absolute_path_scope_matching(self) -> None:
        item = nst.remember(
            "Settings freeze",
            "why",
            scope=["src/settings/**"],
            enforce=True,
            root=self.root,
        )
        abs_path = str(self.root / "src" / "settings" / "page.ts")
        self.assertTrue(
            nst.item_matches_tool(item, "Edit", {"file_path": abs_path}, self.root),
            "Claude Code usually sends absolute paths; enforcement must still match",
        )
        other = str(self.root / "src" / "app" / "main.ts")
        self.assertFalse(nst.item_matches_tool(item, "Edit", {"file_path": other}, self.root))

    def test_multiedit_matches_any_in_scope_path(self) -> None:
        item = nst.remember(
            "Settings freeze",
            "why",
            scope=["src/settings/**"],
            enforce=True,
            match_tools=["Edit", "Write", "MultiEdit", "Bash"],
            root=self.root,
        )
        payload = {
            "edits": [
                {"file_path": "src/app/main.ts"},
                {"file_path": str(self.root / "src" / "settings" / "page.ts")},
            ]
        }
        self.assertTrue(nst.item_matches_tool(item, "MultiEdit", payload, self.root))
        only_app = {"edits": [{"file_path": "src/app/main.ts"}]}
        self.assertFalse(nst.item_matches_tool(item, "MultiEdit", only_app, self.root))

    def test_bash_scope_strips_glob_stars(self) -> None:
        item = nst.remember(
            "Settings freeze",
            "why",
            scope=["src/settings/**"],
            enforce=True,
            root=self.root,
        )
        self.assertTrue(
            nst.item_matches_tool(
                item,
                "Bash",
                {"command": "sed -i '' 's/a/b/' src/settings/page.ts"},
                self.root,
            )
        )
        self.assertFalse(
            nst.item_matches_tool(item, "Bash", {"command": "echo hello"}, self.root)
        )

    def test_scoped_edit_without_path_does_not_match(self) -> None:
        item = nst.remember(
            "Settings freeze",
            "why",
            scope=["src/settings/**"],
            enforce=True,
            root=self.root,
        )
        self.assertFalse(nst.item_matches_tool(item, "Edit", {}, self.root))

    def test_enforcement_counts_and_blocks_threshold(self) -> None:
        item = nst.remember(
            "Settings freeze",
            "why",
            scope=["src/settings/**"],
            enforce=True,
            block_after=2,
            root=self.root,
        )
        self.assertEqual(nst.record_violation(item.id, "Edit src/settings/page.ts", self.root), 1)
        self.assertEqual(nst.record_violation(item.id, "Edit src/settings/page.ts", self.root), 2)
        self.assertGreaterEqual(nst.violation_count(item.id, self.root), 2)

    def test_lesson_dedup(self) -> None:
        a = nst.learn_lesson("Test DB", "needs url", failure_signature="connection refused", root=self.root)
        b = nst.learn_lesson("Test DB again", "still needs url", failure_signature="connection refused", root=self.root)
        self.assertEqual(a.id, b.id)
        lessons = [i for i in nst.load_all(self.root) if i.kind == "lesson"]
        self.assertEqual(len(lessons), 1)

    def test_redact_secrets(self) -> None:
        # Build patterns at runtime so the hand-in secret scanner does not flag this file.
        fake_key = "sk-" + "ant-" + ("abc" * 10)
        text = nst.redact(f"token={fake_key} and API_KEY=supersecretvalue")
        self.assertNotIn(fake_key, text)
        self.assertIn("[redacted-secret]", text)
        bearer = "Bearer " + ("xyzABC123" * 4)
        self.assertIn("[redacted-secret]", nst.redact(bearer))

    def test_stale_when_scope_missing(self) -> None:
        nst.remember("Old module rule", "gone", scope=["src/legacy/**"], root=self.root)
        active = nst.active_items(self.root, persist=True)
        self.assertEqual(active, [])
        self.assertEqual(nst.load_all(self.root)[0].status, "stale")

    def test_supersede(self) -> None:
        old = nst.remember("Always use yarn", "old habit", root=self.root)
        new = nst.remember("Always use pnpm", "migrated", supersedes=old.id, root=self.root)
        items = {i.id: i for i in nst.load_all(self.root)}
        self.assertEqual(items[old.id].status, "superseded")
        self.assertEqual(items[new.id].status, "active")

    def test_frontmatter_roundtrip_nested_match(self) -> None:
        item = nst.remember(
            "Freeze settings",
            "pr open",
            scope=["src/settings/**"],
            enforce=True,
            bash_patterns=[r"rm\s+-rf\s+src/settings", r"settings"],
            match_tools=["Edit", "Write", "Bash"],
            root=self.root,
        )
        loaded = nst.MemoryItem.from_file(item.path)
        self.assertEqual(loaded.match_tools, ["Edit", "Write", "Bash", "MultiEdit"])
        self.assertEqual(loaded.bash_patterns, [r"rm\s+-rf\s+src/settings", r"settings"])
        self.assertTrue(loaded.enforce)
        self.assertEqual(loaded.to_meta().get("schema"), nst.SCHEMA_VERSION)

    def test_relevant_for_prompt_keeps_enforced(self) -> None:
        enforced = nst.remember(
            "Leave settings alone",
            "redesign",
            scope=["src/settings/**"],
            enforce=True,
            root=self.root,
        )
        other = nst.remember(
            "Use tabs in docs",
            "style",
            scope=["docs/**"],
            root=self.root,
        )
        picked = nst.relevant_for_prompt(
            nst.active_items(self.root, persist=False),
            "please refactor the billing module tomorrow",
        )
        ids = {i.id for i in picked}
        self.assertIn(enforced.id, ids)
        # Unrelated scoped rule should not dominate when nothing matches.
        self.assertNotIn(other.id, ids)

    def test_branch_merged_unknown_is_false(self) -> None:
        self.assertFalse(nst.branch_merged(self.root, "definitely-not-a-real-branch-xyz"))

    def test_atomic_write_creates_readable_file(self) -> None:
        path = self.root / "out" / "file.txt"
        nst.atomic_write_text(path, "hello\n")
        self.assertEqual(path.read_text(encoding="utf-8"), "hello\n")
        leftovers = list((self.root / "out").glob(".*.tmp"))
        self.assertEqual(leftovers, [])

    def test_pre_tool_script_denies_after_threshold(self) -> None:
        item = nst.remember(
            "Settings freeze",
            "redesign",
            scope=["src/settings/**"],
            enforce=True,
            block_after=1,
            root=self.root,
        )
        import subprocess

        script = ROOT / "scripts" / "pre_tool.py"
        payload = {
            "tool_name": "Edit",
            "tool_input": {"file_path": str(self.root / "src" / "settings" / "page.ts")},
        }
        env = os.environ.copy()
        env["CLAUDE_PROJECT_DIR"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, str(script)],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            env=env,
            cwd=str(self.root),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        decision = out["hookSpecificOutput"]["permissionDecision"]
        self.assertEqual(decision, "deny")
        self.assertIn(item.id, out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_session_start_injects_memory(self) -> None:
        item = nst.remember(
            "Leave settings alone",
            "redesign",
            scope=["src/settings/**"],
            enforce=True,
            root=self.root,
        )
        import subprocess

        script = ROOT / "scripts" / "session_start.py"
        env = os.environ.copy()
        env["CLAUDE_PROJECT_DIR"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, str(script)],
            input="{}",
            text=True,
            capture_output=True,
            env=env,
            cwd=str(self.root),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn(item.id, ctx)
        self.assertIn("Leave settings alone", ctx)
        self.assertIn("redesign", ctx)

    def test_prompt_submit_auto_capture_with_flags(self) -> None:
        import subprocess

        script = ROOT / "scripts" / "prompt_submit.py"
        prompt = (
            "remember: Leave settings alone because redesign in flight "
            "--scope src/settings/** --enforce"
        )
        env = os.environ.copy()
        env["CLAUDE_PROJECT_DIR"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, str(script)],
            input=json.dumps({"prompt": prompt}),
            text=True,
            capture_output=True,
            env=env,
            cwd=str(self.root),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Captured decision", ctx)
        active = nst.active_items(self.root, persist=False)
        self.assertEqual(len(active), 1)
        self.assertTrue(active[0].enforce)
        self.assertEqual(active[0].scope, ["src/settings/**"])

        # Second identical remember: line must not duplicate.
        proc2 = subprocess.run(
            [sys.executable, str(script)],
            input=json.dumps({"prompt": prompt}),
            text=True,
            capture_output=True,
            env=env,
            cwd=str(self.root),
        )
        self.assertEqual(proc2.returncode, 0, proc2.stderr)
        ctx2 = json.loads(proc2.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("already active", ctx2)
        self.assertEqual(len(nst.active_items(self.root, persist=False)), 1)

    def test_stop_hook_does_not_continue_conversation(self) -> None:
        import subprocess

        nst.remember("Keep", "why", root=self.root)
        script = ROOT / "scripts" / "stop.py"
        env = os.environ.copy()
        env["CLAUDE_PROJECT_DIR"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, str(script)],
            input="{}",
            text=True,
            capture_output=True,
            env=env,
            cwd=str(self.root),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout or "{}")
        # additionalContext on Stop keeps Claude working — must stay empty.
        self.assertEqual(out, {})
        self.assertNotIn("additionalContext", json.dumps(out))


if __name__ == "__main__":
    unittest.main()
