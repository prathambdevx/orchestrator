# Loop: mac-guard hook (24/12/2026)

Pratham's yes, 24/12, about 4:07 AM IST, in the Orchestrator session: "if u think this would be use ful then yes", in reply to the text quoted under Goal.

## Now
Builder running. Next: one Opus review, then the Orchestrator installs it. The builder does not install it.

## Level
L2, treated with care: it runs before every Bash command in every session, so a bug can block all work.

## Goal
`hooks/mac-guard.py`, a PreToolUse hook for Bash.
- "It blocks new bun test, mvn and headless Chrome runs when load is over 20, free memory is under 2 GB or the disk is under 5 GB. The agent is told to wait and try again."
- "It allows only a few heavy jobs at once across all sessions. I suggest 3."
- "It never stops a running job, and normal commands still work."

## Design
- Input: the hook JSON on stdin. Block with exit 0 and `{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"..."}}`. Allow = exit 0 with no output.
- First a fast text check. A command that is not heavy returns at once, without measuring anything.
- Heavy = a command position (start, after `&&`, `;`, `|`, `(`, newline, `env X=1`, `timeout N`, `nice`, `bash -c '...'`) that runs `bun test`, `mvn` / `mvnw` / `./mvnw` (not `-v`, `--version`, `--help`), or Chrome/Chromium with `--headless`. Text that only mentions one (`echo`, `grep`, `git commit -m`, a heredoc body, `ps | grep`) is not heavy.
- Limits: 1-minute load over 20; free + inactive memory under 2 GB; `/System/Volumes/Data` under 5 GB free (10^9 bytes); 3 or more heavy jobs already running.
- Count heavy jobs from `ps`: `bun test` processes, maven java processes, and headless Chrome main processes (no `--type=`). A child of a counted job is not counted again.
- The reason names the limit and the number, and says: do other work, retry the same command in 2 to 3 minutes, do not loop in the background, do not work around this.
- Fail open: any error or an unreadable number means allow. A broken guard must never stop work.
- Off switch for Pratham: when `~/.claude/hooks/mac-guard.off` exists, allow all. The deny text does not mention it.
- Log only blocks: one line in `~/.claude/hooks/mac-guard.log` with time (IST), session id, limit and number. Never the command text, because it can hold secrets.
- Python standard library only. Under 50 ms for a normal command, under 200 ms for a heavy one.

## Scenario matrix
Each row gets a test: each limit just under and just over; 2 and 3 jobs running; each heavy form above; each mention that is not heavy; a normal command while over all limits; bad JSON; missing fields; a non-Bash tool; `ps` or `vm_stat` failing; the off switch; quotes that do not parse; a very long command; an unwritable log.

## Simulated e2e
(builder fills in)

## Rounds
