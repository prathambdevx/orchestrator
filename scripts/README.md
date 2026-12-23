# Orchestrator scripts

All are read-only. Exit code: 0 clean, 1 look at it, 2 the check itself failed. Times are IST.
The managed sessions live in `sessions.json`; add a session there only.

| Script | Checks | Run |
|---|---|---|
| `guard.py` | Limits every 60 s; prints only a 3-minute breach, a recovery or an error (`--once` for one check). | `python3 scripts/guard.py` |
| `mac-health.sh` | Load, memory, swap, pressure, session RSS, top 10 processes. | `scripts/mac-health.sh` |
| `session-usage.py` | CPU, RSS, active subagents and heavy jobs per session. | `python3 scripts/session-usage.py` |
| `leftovers.py` | Processes over 2 h: under a session, or orphaned in a repo or scratchpad. Never kills. | `python3 scripts/leftovers.py` |
| `worktrees.sh` | Leftover git worktrees by owner (`--report` only; uses `git fetch`). | `scripts/worktrees.sh` |
| `hooks-check.py` | Hooks in `settings.json` exist and parse; hook logs; tokens in settings. Never runs a hook. | `python3 scripts/hooks-check.py` |
| `loops-check.py` | Loop docs, stalls, high context with no loop or handoff update. | `python3 scripts/loops-check.py` |
| `rules-check.py` | New transcript lines: tokens, `pkill -f`, `git stash`, forced worktree removal, prod writes, builder push to main. | `python3 scripts/rules-check.py` |

Tests: `python3 -B -m unittest discover -s scripts/tests`. State is in `scripts/state/` (safe to delete).

`resolve-session.py` (helper): maps a manager name or alias (or `--all`) to the live SendMessage name; exits 1 on NOT RUNNING or AMBIGUOUS. Run `python3 scripts/resolve-session.py --all`.
