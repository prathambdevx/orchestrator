# Orchestrator scripts

All checks are read-only (`log.py` writes this repo's own files). Exit code: 0 clean, 1 look at it, 2 the check itself failed. Times are IST.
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

## `team.py`: the one list of sessions

`scripts/sessions.json` is the only list. The page, the guard, `resolve-session.py` and every session read it.

- `python3 scripts/team.py`: who owns what, the live names and the talk rules. Any session may run it.
- `team.py add "<manager name>" --owns "<what it owns>"` and `team.py remove "<manager name>"`: the page button "Add or remove sessions" does the same. They update `sessions.json`, the table in `CLAUDE.md`, the summary file and the session manager board, then commit and push.
- A session with open questions cannot be removed. Its summary file stays after a removal, and the session moves to the column "Removed from Orchestrator" in the session manager. Nothing is deleted there.
- `team.py replace "<manager name>"`: the same work goes on in a new session with the same name (page button "Use this one").

## `log.py`: one status update for every file

It updates `state.md`, `sessions/<name>.md` and `progress/<name>.json`, rebuilds the progress page, commits only those files and pushes. If one part is wrong, nothing is written (exit 2). Exit 1 means that the page, the commit or the push failed. `--dry-run` only checks, `--no-push` does not push.

```
python3 scripts/log.py base <<'EOF'
{"item": "Eighth list", "status": "Closed: #596. Running: 582 part 6.",
 "closed": {"596": "25eb69f9e"},
 "summary": {"Current work": "#582 part 6", "Waits for Pratham": "nothing"},
 "loops": [{"id": "582", "note": "Part 6 is in review", "stage": "Review", "state": "review"}]}
EOF
```

| Key | Does |
|---|---|
| `item`, `status` | A row in the routing log |
| `summary` | Sets bullets of the session summary (a list gives numbered lines below it); `remove` deletes bullets |
| `closed` | Issue to commit (or ""). Checked on GitHub first; then set to merged and added to the closed list |
| `loops` | Changes a loop by `id`: `name`, `stage`, `note`, `active`, `state` (all its open issues), `issues` {number: title}, `reviews`. A new loop needs `name` and `issues` |
| `release` | The top line of the progress page |
| `ask` | New questions: `name`, `question`, `recommended`, `options` (`*A // B`), `blocks`, `yes_in`. The script gives the number. `draft` adds the exact text to approve; write `{draft}` in the question |
| `edit` | Changes open questions: {number: fields as in `ask`} |
| `answered` | Moves answered questions into the decisions log |
| `withdraw` | Takes questions off the page without an answer; `item` and `status` say why |
| `decision` | [topic, his exact words, how it is used] |
| `message` | The commit title |

`remote-test/` (not a check): runs a heavy test command on an EC2 server over SSM; its AWS side was deleted on 25/12/2026; how to create it again is in `remote-test/README.md`.
- `loops-sync.py <data.json>`: makes each loop card's issue rows, now line and review round match its state. Run before building the loop page.
| `windows.py` | Closes or reopens a team session's window (the page button "Session windows" uses it). Refuses a session that is not idle. `python3 scripts/windows.py close "<name>"`. Open a closed session before you send to it. |
| `relief.py` | Frees memory in an emergency (Pratham approved the order, 26/12): leftovers, idle windows, agent test runs, unused apps, Slack and VS Code, Chrome last. `python3 scripts/relief.py --dry-run` shows the list; without it, it watches and acts. |
| `stage.py` | A session updates its own loop card: `python3 scripts/stage.py --list`, then `stage.py <id> <state> "<note>"`. |
| `skill-sync.py` | Are the global build-loop-v2 and companyOS-base copy in step (level table and rule titles)? `python3 scripts/skill-sync.py` |
| `parallel_check.py` | Parts on the loop page that wait without a named dependency (`python3 scripts/parallel_check.py`; `guard.py` runs it every 10 min). |
| `temp-clean.py` | **Deletes** leftover test folders in the macOS temp folder that are over 6 h old and not open: `td-test-*`, Darzi brain copies, empty `no-brain*` (Pratham, 28/12). Dry run unless `--apply`. |

`temp-clean.py` runs daily at 9:00 AM from `~/Library/LaunchAgents/local.orchestrator.temp-clean.plist` (log `~/Library/Logs/temp-clean.log`). It runs a **copy** in `~/Library/Application Support/orchestrator/`, because macOS blocks such jobs from the Desktop folder: copy the file there again after a change.
