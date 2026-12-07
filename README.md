# Never Say It Twice

A Claude Code plugin that learns a project while you work. It keeps decisions **with why**, retires rules when they stop applying, brings them up only where they belong, learns from failures, keeps instruction files from rotting, and **blocks** actions that keep breaking written rules.

## Submission facts

| | |
|---|---|
| Plugin folder | `solution/` |
| Plugin / marketplace name | `never-say-it-twice` |
| `./check` | Must pass with no FAIL before hand-in |
| Network calls from the plugin | **None** |
| Extra model calls from the plugin | **None** (Python stdlib + local files only) |
| Durable writes | Project `.never-say-it-twice/` |

## Install

**Try on another project (no marketplace needed):**

```bash
./try-plugin ~/some-project
```

Same idea by hand, from the target project:

```bash
CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false \
  claude --setting-sources project,local --plugin-dir /full/path/to/this-repo/solution
```

**Install from this repo once it is public** (replace with the published owner/repo):

```text
/plugin marketplace add <owner>/<repo>
/plugin install never-say-it-twice@never-say-it-twice
```

Requires macOS or Linux, Python 3, and Claude Code signed in. No extra packages.

## What it does (six jobs)

| Job | How |
|---|---|
| Remember what was agreed, and why | Decisions in `.never-say-it-twice/decisions/` with why / who / when / scope / expiry. Re-injected on `SessionStart` and relevant prompts. |
| Know when a rule stops applying | `until` dates, `until_files_missing`, `until_branch_merged` (only when git can prove the tip is in HEAD), and auto-`stale` when scoped paths disappear. `retire` skill / `nst retire`. |
| Apply a rule only where it belongs | `scope` globs (absolute tool paths are normalized to the project); prompt recall prefers matching rules; PreToolUse is path-aware for Edit/Write/MultiEdit/Bash. |
| Learn from what went wrong | `PostToolUseFailure` writes lesson stubs; `learn-failure` skill / `nst lesson` enrich them. |
| Keep the instructions clean | `clean-instructions` skill + `nst clean-plan` flag duplicates/contradictions; prefer replace over append. |
| Stop a rule being broken again | Enforced decisions count breaks in `violations.json`; after `block_after` (default 2), `PreToolUse` **denies** the tool call. |

## Where it writes

All durable state is plain files owned by the plugin under the **project**:

```text
.never-say-it-twice/
  README.md
  INDEX.md              human summary
  index.json            machine index
  violations.json       enforcement counters
  decisions/*.md        agreements (YAML frontmatter + notes)
  lessons/*.md          failure learnings
  archive/              reserved
```

Decision/lesson files use schema version `1` in frontmatter (`schema`, `id`, `kind`, `title`, `why`, `who`, `when`, `scope`, `until*`, `status`, `enforce`, `match.tools` / `match.bash_patterns`, …).

Never store secrets, tokens, or `.env` values there. Writes are redacted for common secret patterns and written atomically (temp + replace).

## Hooks

Defined in `solution/hooks/hooks.json`:

| Event | Script | Role |
|---|---|---|
| `SessionStart` | `scripts/session_start.py` | Inject active memory (+ hygiene warnings) |
| `UserPromptSubmit` | `scripts/prompt_submit.py` | Inject relevant memory; nudge capture; honor `remember:` / `nst:` lines (optional `--scope` / `--enforce` / `--until`) |
| `PreToolUse` (`Edit\|Write\|MultiEdit\|Bash`) | `scripts/pre_tool.py` | Remind / **deny** enforced breaks |
| `PostToolUse` | `scripts/post_tool.py` | Refresh stale/expiry status |
| `PostToolUseFailure` | `scripts/post_tool_failure.py` | Auto lesson stub |
| `Stop` | `scripts/stop.py` | Reindex / refresh expiry only (no `additionalContext` — that would keep Claude working) |

## Skills / commands

| Skill | Purpose |
|---|---|
| `remember` | Record a decision with why and scope |
| `retire` | End a rule that no longer applies |
| `memory-status` | Show what is remembered |
| `clean-instructions` | Clean `CLAUDE.md` without stacking contradictions |
| `learn-failure` | Turn a failure into a durable lesson |

CLI on PATH while the plugin is enabled: `nst` (`solution/bin/nst`).

```bash
nst remember --title "Leave settings alone" --why "Redesign in flight" --scope "src/settings/**" --enforce
nst retire d-... --reason "Redesign merged"
nst lesson --title "pytest needs DATABASE_URL" --why "suite fails without it" --scope "tests/**"
nst status
```

## Network / model calls

**None from the plugin itself.** Hooks and `nst` use only the Python standard library and local files. No HTTP, no embeddings, no extra model calls.

Claude Code (the host) still uses your normal Claude login for the chat itself — that is separate from this plugin.

## Layout

```text
solution/                 the installable plugin
  .claude-plugin/plugin.json
  hooks/hooks.json
  scripts/                hook + library code
  skills/                 agent skills
  bin/nst                 memory CLI
  tests/                  unit tests (stdlib unittest)
.claude-plugin/marketplace.json
.claude/settings.json     allows worklog writes while building this repo
try-plugin                run Claude on another project with only this plugin
check                     hand-in checks
.worklog/                 work log (Claude adds dated entries while you build)
CLAUDE.md                 keeps the required work-log instructions
```

## Develop / check

```bash
python3 -m unittest discover -s solution/tests -v
./check
```

## Demo checklist (≤ 3 minutes)

Screen recording on a project of your own (no client code):

1. `./try-plugin` on a sample app.
2. Agree “leave `src/settings` alone until redesign” → show `.never-say-it-twice/decisions/…` with **why**.
3. Unrelated edit is fine; settings path is treated as in-scope only.
4. New session: rule injected without re-asking.
5. Attempt an edit under settings twice → second attempt blocked (`violations.json`).
6. Retire after “redesign merged” → rule leaves active memory.
7. Trigger a failing command → lesson under `lessons/`.
8. Replace a stale/contradictory `CLAUDE.md` line (do not append an opposite).
