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
- The reason names the limit and the number. Load, memory and slots: other work first, else `sleep 120`, stop after 5 blocks. Disk: report it, waiting will not help.
- Fail open: any error or an unreadable number means allow. A broken guard must never stop work.
- Off switch for Pratham: when `~/.claude/hooks/mac-guard.off` exists, allow all. The deny text does not mention it.
- Log only blocks: one line in `~/.claude/hooks/mac-guard.log` with time (IST), session id, limit and number. Never the command text, because it can hold secrets.
- Python standard library only. Under 50 ms for a normal command, under 200 ms for a heavy one.

## Scenario matrix
Each row gets a test: each limit just under and just over; 2 and 3 jobs running; each heavy form above; each mention that is not heavy; a normal command while over all limits; bad JSON; missing fields; a non-Bash tool; `ps` or `vm_stat` failing; the off switch; quotes that do not parse; a very long command; an unwritable log.

Added after the Opus review:
- Job age limit 30 minutes (`etime`): 29:59 and 30:00 count, 30:01 and older do not. The load and memory limits still apply.
- `perl -e '...exec @ARGV' [N] <command>` and `/usr/bin/time <command>` are checked as the command they run.
- `mvn spring-boot:run` and `mvn dependency:build-classpath` are not heavy and are not counted.
- Deny text: load, memory and slots say `sleep 120` and stop after 5 blocks; disk says waiting will not help.

## Simulated e2e
Builder, 24/12/2026, about 4:15 AM IST. Not installed.

**Tests** (`hooks/test_mac_guard.py`, 63 heavy and 67 mention commands run as subtests):
- Always-allow stub: `Ran 24 tests in 6.078s / FAILED (failures=66, errors=10)`
- `mac-guard.py`: `Ran 24 tests in 7.710s / OK`
- Round 2 (script runners such as `slot.sh`, light Maven goals): the new cases failed first, then passed. The waiting-`slot.sh` count was already right; the light Maven processes in that test were counted before the fix
- Found by new cases, failing first, then fixed: `[[ $x =~ (mvn|bun) ]]`, `ls *(mvn|chrome)*` and `mvn -version` were blocked; `f() { mvn test; }; f` was missed.

**Hook JSON piped into the script** (median of 5 runs; off switch and log in a temp folder; no heavy job started). Python 3.14 start alone: 44 ms.

| Command | Live numbers (load 7.6) | Forced load 99 |
|---|---|---|
| `cd /x && bun test a.test.ts` | allow, 104 ms | deny, load, 41 ms |
| `./mvnw -q -o test -Dtest=FooTest 2>&1 \| tail -20` | allow, 99 ms | deny, load, 41 ms |
| Chrome `--headless=new --screenshot` | allow, 96 ms | deny, load, 42 ms |
| `timeout 600 bash -c 'mvn verify'` | allow, 106 ms | deny, load, 46 ms |
| `git status --porcelain` | allow, 37 ms | allow, 39 ms |
| `ls -la ~/Desktop` | allow, 38 ms | allow, 43 ms |
| `git commit` with a heredoc message that names `mvn test` and `bun test` | allow, 37 ms | allow, 41 ms |
| `ps ... \| grep -E 'bun test\|mvn'` | allow, 41 ms | allow, 43 ms |
| `grep -rn 'mvn verify' docs && echo "run bun test later"` | allow, 38 ms | allow, 38 ms |
| `mvn -v; which mvn; command -v bun` | allow, 34 ms | allow, 38 ms |
| `cat > run.sh <<'EOF'` with `bun test` in the body | allow, 35 ms | allow, 39 ms |
| `MAC_GUARD_LOAD=0 echo hi` | allow, 34 ms | allow, 42 ms |
| `MAC_GUARD_LOAD=0 MAC_GUARD_OFF=/etc/hosts mvn test` | allow, 90 ms | deny, load, 49 ms |
| `export MAC_GUARD_LOAD=0; mvn test` | allow, 93 ms | deny, load, 52 ms |
| 90k-character command ending in `mvn test` | allow, 191 ms | deny, load, 191 ms |

**Can an override written in the Bash command reach the hook? No.** The hook is started by Claude Code before the command runs, with Claude Code's environment. `VAR=x cmd` and `export` are only text to it (rows above), and a later `export` runs in a child shell that cannot change its parent. The variables could be set through `env` in a settings file, or before Claude Code starts. A simpler way around exists: `touch ~/.claude/hooks/mac-guard.off`. The hook does not stop that.

**Possible false blocks:** A script that only takes `bun test` or `mvn <word>` as separate words without running them (`bash post.sh bun test`) is blocked. A function that is defined but not called (`f() { mvn test; }`) is blocked. A blocked chain (`git add x && mvn test`) does not run any part. Headless Chrome or `bun test` processes hold a job slot for up to 30 minutes, then stop counting.

**Round 2 rows** (forced load 99):

| Command | Result |
|---|---|
| `bash /s/slot.sh 170 bun test src/setup/discover` | deny, 48 ms |
| `./slot.sh 170 mvn -q test` | deny, 45 ms |
| `bash notify.sh 'bun test passed'` | allow, 55 ms |
| `mvn -q clean` | allow, 49 ms |
| `mvn help:evaluate -Dexpression=project.version` | allow, 52 ms |
| `mvn dependency:tree` | allow, 42 ms |

**Round 3 rows** (after the Opus review):

| Command | Forced value | Result |
|---|---|---|
| `perl -e 'alarm 170; exec @ARGV' bun test a.test.ts` | forced load 99 | deny, 45 ms |
| `/usr/bin/time mvn test` | forced load 99 | deny, 46 ms |
| `mvn spring-boot:run` | forced load 99 | allow, 53 ms |
| `mvn dependency:build-classpath` | forced load 99 | allow, 49 ms |
| `mvn test` | forced disk 0 | deny, 49 ms |

`sleep 120` run by the builder (a subagent) as a plain foreground Bash command: allowed, completed with no output. The Bash tool's default timeout is also 120 s, so this wait is at the limit.

**Choices:** the disk check now comes first, so a disk block never tells the agent to wait; memory limit is 2 GiB; disk limit is 5 x 10^9 bytes.

**Not verified:** the hook inside a real Claude Code session; timings under load above 20; a real `ps` line for Maven or headless Chrome (none was running; the tests use made-up lines).

## Issues raised
Missed heavy forms, left as they are (not filed on GitHub):
- A script that runs the job itself (`bash run.sh`, `make`, `npm test`, `bun run test`).
- `bash <<EOF` with the job in the body.
- `find -exec mvn`.
- `open -a "Google Chrome" --args --headless`.
- A whole command held in one variable (`$CMD`).
- Node tools that start headless Chrome themselves.
- `mvnd` daemons are not counted as running jobs.

## Rounds

- Round 1, Opus review, 24/12/2026: 3 harmful, 7 minor. Verdict: not safe to install yet. The 3 harmful are fixed by the builder; not re-reviewed.
