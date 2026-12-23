# Loop: Orchestrator monitor scripts (24/12/2026)

## Now
Builder started 24/12, about 3:55 AM IST. Next: one Opus review.

## Level
L2: several new files in one folder. Read-only, no L3 area. This folder is not a git repo, so there is no worktree, base commit or commit step. Do not run `git init`.

## Goal
Light, read-only checks in `scripts/`, as listed in `CLAUDE.md`, "Your scripts": `mac-health.sh`, `session-usage.py`, `leftovers.py`, `worktrees.sh`, `hooks-check.py`, `loops-check.py`, `rules-check.py`, plus `README.md` (one line each: what it checks, how to run it). `guard.py` exists and works: the Monitor runs it every 60 s. Reuse it; keep its limits and its output rules.

## Design
- One shared list of managed sessions in `scripts/sessions.json`: name, sessionId, `repos` (loop-doc folders) and `worktreePrefixes`. Every script reads it. Adding a session means editing only that file.
  - Eshopbox and Eshopbox Inventory: repo `bsc-enigma`. Darzi: `bsc-enigma`, `enigma-ticket-desk`. Base: `companyOS-base`.
  - Worktree owners: `companyOS-*` is Base, `enigma-ticket-desk*` is Darzi, anything else is "owner unknown".
- One shared helper module `scripts/common.py` (process table, trees, live sessions). `guard.py` uses it too.
- Python 3 standard library and macOS `/bin/bash` 3.2 only. No installs, no `$( )` inside `${ }`.
- Hard rule: report only. No kill, no write outside `scripts/state/`, no message, no network, except the `git fetch` inside `worktree-cleanup.py --report`.
- `hooks-check.py` NEVER executes a hook: `worktree-cleanup.py --hook` deletes worktrees and `issue-close.py` closes GitHub issues. "Runs" means: the file or binary exists, and the Python source parses (`ast.parse`).
- `rules-check.py` and every other script NEVER print a secret or transcript text around it: only session, time (IST, 12-hour), rule name, transcript file and line, and for a token its kind and length. Commands are printed only after redaction, cut to 80 characters.
- `rules-check.py` inspects actual tool calls (Bash commands in assistant `tool_use` blocks) for command rules, not prose: CLAUDE.md, skills and messages all mention `pkill -f` and `git stash`. It keeps a byte offset per transcript in `scripts/state/`, so each run reads only new lines; the first run reads the last 5 MB. It covers `<sessionId>/subagents/*.jsonl` too, where the builder-push rule applies.
- The "prod write without a yes" rule is a heuristic. Label it "check by hand".
- Budget: `mac-health`, `session-usage` and one guard check under 1 s and 100 MB each; the others under 10 s, except `worktrees.sh` (network).
- Exit code: 0 clean, 1 something to look at, 2 the check itself failed. A failed check must say so, never look clean.

## Scenario matrix
| # | State | Expected |
|---|---|---|
| 1 | Session file whose pid is dead | shown as not running, no crash |
| 2 | Session file is broken JSON, or lacks fields | skipped with a note, others still reported |
| 3 | Pid reused by a non-claude process | not counted as the session |
| 4 | Process ends between two reads | no crash |
| 5 | Managed session absent from the live list | "not running" |
| 6 | Each limit just under and just over | ok / over |
| 7 | `vm_stat`, `sysctl` output not parseable | exit 2, never "ok" |
| 8 | Process over 2 h: child of a live session; orphan (ppid 1) with cwd in a repo or claude scratchpad; normal macOS or app process | first two listed (first with its owner), third not listed |
| 9 | Hook file missing; syntax error; non-Python command (`nohup claudex ... &`) | flagged; flagged; binary checked |
| 10 | Hook logs: only `agent-model-default.log` exists today | report what exists, say what has no log |
| 11 | Loop doc unchanged for 2+ h with an agent running; the same with none running | stall; not a stall |
| 12 | Loops folder missing or empty | said plainly |
| 13 | High context, with no loop or handoff update | flagged; when context size cannot be read, "unknown" |
| 14 | Rule words in prose or in a tool result, versus in a real Bash command | not flagged; flagged |
| 15 | `git push` to main by a subagent, versus by the main session | flagged; not flagged by this rule |
| 16 | `git worktree remove --force` | flagged |
| 17 | Token-like string in output, versus a git hash, UUID or file path | flagged without its value; not flagged |
| 18 | Transcript truncated or replaced (saved offset beyond its size); half-written last line | restart from the tail; line left for the next run |
| 19 | Second run with nothing new | no repeat findings |
| 20 | Worktree with a known prefix, versus unknown | owner named; "owner unknown" |
| 21 | Two sessions share one cwd or repo | each reported under its own sessionId |
| 22 | Path with spaces | works |

## Simulated e2e
(builder fills in: fixture runs, one real run of each script, wall time and peak RSS of each)

## Rounds

## Issues raised

## Live signals
