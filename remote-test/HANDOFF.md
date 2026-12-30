# remote-test handoff (from the Eshopbox session, 26/12/2026 about 4:30 AM IST)

Pratham, 26/12: "why are we discussing this tests, server test setup, in eshopbox session ... create new session and put all ur
context regarding this test and server test setup over there". This file is that context. README.md has the how-to.

## What exists now (all live)

| Part | State |
|---|---|
| Server | `i-00b2d013f3fcbb46c`, `c7i.4xlarge` (16 vCPU, 32 GB), 50 GB gp3, Ubuntu 24.04, Mumbai. Account **BSC dev 546820407290** (bsc-platform dev), profile `bsc-dev-admin` (added to `~/.aws/config`, SSO portal d-9f67523d2e, role AdministratorAccess). Own VPC `vpc-0e624f8060e499c2e` (10.77.0.0/16), SG `sg-08da2c6967107c031` (no inbound), IAM role/profile `remote-test` (inline `ssm-agent-only`). Tags Environment/Department/CreatedBy. |
| Cost | USD 0.714/h while running + USD 4.56/month disk. Idle stop after 20 min. Bills (Cost Explorer): dev Nov 192 / Dec 1-25 161, uat 172 / 163, prod 914 / 628 USD. |
| Server changes after create | user namespaces on (`/etc/sysctl.d/60-remote-test-userns.conf`), bubblewrap installed (also in bootstrap now), Bun per Mac version in `/srv/cache/bun-versions/<v>`. |
| Mac config | `~/.config/remote-test/config.json` (profile bsc-dev-admin), SSH key `~/.config/remote-test/id_ed25519`, venv `~/.local/share/remote-test/venv`, `~/.local/bin/remote-test`, `~/.local/bin/test-where`. |
| Switch | `test-where server|mac|status`, file `~/.config/remote-test/mode` (Pratham: one switch for budget). Default server. |
| Hook | `hooks/route-heavy.py` in `~/.claude/settings.json` PreToolUse Bash (Pratham's yes 26/12; backup `~/.claude/settings.json.bak-remote-test-2612`). companyOS-base* only. Routes: full suite (8 groups on server, `--shard 8 --setup <bun install>`), `bun test` with a folder or 3+ paths. Stays on Mac: 1-2 files, lint, typecheck, `bun build`, shadow `--out`, and `MAC_ONLY` (scripts/gates, no-company-data, mentions/boot/event-names/sync tests, root-files, setup-sh-*, updater-tools, route-check). No automatic Mac fallback for routed runs (Base asked): exit 75 with a clear line. `REMOTE_TEST=0` opts out. Mac mode: full suite as 2 groups locally. |
| mac-guard | `hooks/mac-guard.py` skips its limits for commands `route-heavy.goes_to_server()` routes (commit 6f6878c); remote-test's local fallback runs mac-guard's checks (baf828d). |
| Splitter | `shard_test.py`: groups by measured per-file time (`timings/companyOS-base.json`, from one full run), port pair together (required-secrets + sandbox-probes), timing-sensitive files alone at the end, own TMPDIR per group, own HOME per group on the server, one full suite at a time on the server (`/srv/cache/full-suite.lock`), a group with fewer files run than given counts as failed. Mac 2 groups, server 8 (Pratham). |
| Security review | Opus review + fix check done 25/12 (role trimmed, IMDS blocked for `runner`, per-job HOME, process-group cleanup, quoting, hook no auto-allow, strict tail). Rare minors listed in README. |

## Numbers so far

- Mac full suite: 15,946 tests in 3,365 s (~56 min), from Base's transcript.
- Server, 8 groups (unbalanced), 26/12: 1,551 files, 18,076 pass, 323 fail, **1,605 s (26.8 min)**. Balanced plan: 8 x ~10.1 min + 6.8 min alone, about 17 min (not yet run).
- Log: `/private/tmp/claude-501/s/194996678970/scratchpad/rt/base-shard8b.log`; fail names `base-shard8b-fails.txt` (same folder).
- Per-file run 1 (Bun 1.5.0, shared job HOME): 97 files, 39 pass alone, 58 fail alone: `base-perfile.txt`, `perfile-fails.txt`.
- Per-file run 2 (the 58 files, Bun 1.3.6, own HOME per file, bwrap): **8 pass, 50 fail**, `base-perfile2.txt`. Sent to Base. A first try was invalid (Bun 1.3.6 could not read 1.5.0's package cache); fixed with one cache per Bun version (d00977a).
- Root rerun on clean Ubuntu (root-owned copy at `/srv/cache/rootrun`, can be deleted): setup-sh-bun 6/9, updater-tools 8/4, route-check 14/1 (db.tunnel WARN line), setup-sh-rootfiles 5/1 (needs git), root-files 4/37. Base keeps these on the Mac. Logs `rootrun2.out`, `rootrun3.out`.

## Agreed with Base (enigma-ticket-desk-d5)

- Full suite stays on the server; Base always also runs the repo-wide list, scripts/gates, lint and typecheck on the Mac for the same commit. Clean = both.
- Base builds `bun run test:full` in companyOS-base (`--groups N` / `TEST_GROUPS`, default 2, server 8, same rules). When it is on main: switch the hook and server to call it (one copy of the logic).
- **Do not start a full run until Base says the final main is ready (about 8:00-10:00 AM IST 26/12).**
- Later: a git setup on the server (origin/main files as a base commit, branch on top) so lint/typecheck can run there.

## Pratham's request for the new session (26/12, about 4:35 AM IST, exact words)

"use deck skill to make a small deck to epxlain me this cocnept of tests , core, memory , ram ,hardware, how many timers we can keep enabled in a server , base icnrease watcher till 1year, upto 1000 timers soemthing effect on that on core,memory ,hardware basically i want OS level understanding , i will  see this deck in morning"

Skill `technical-deck`. Facts already measured: one Base test group = one bun process, up to ~2 GB RAM, under one core (mostly waiting, 7% CPU on 16 cores with 8 groups); Mac 10 cores, 16 GB, ~5 GB free with agents; server 16 vCPU, 32 GB. Base's "watcher up to 1 year, up to 1000 timers" must be read in Base's code (companyOS-base `src/watch/`) before any claim.

## Open points

1. The BSC SSO login expires about **11:22 AM IST 26/12**; after that routed runs fail until `aws sso login --profile bsc-dev-admin` (Pratham).
2. SSM Run Command is flaky ("Instances not in a valid state" now and then, while SSH-over-SSM jobs work). `infra/infra.py update-scripts` has not pushed the 4-slot `job.sh` yet (server still 3 slots). Retry; root cause not found.
3. Server-only failures to separate for Base: missing `.git` (gates, setup-sh-rootfiles), Linux /tmp ownership (root-files), Bun version (fixed: Mac's Bun now), shared HOME (fixed per group).
4. The 25/12 DevX setup is deleted and verified; do not use profile devx-consultancy-admin for this.

## Test Server session, 26/12 about 4:40-5:10 AM IST

- `/tmp` on the server is now RAM (tmpfs, 4 GB, fstab and bootstrap.sh). Job folders stay on disk: Bun 1.3.6 compiles a zero-filled program when the repo or output is on tmpfs.
- `shard_test.py` runs `scripts/build.test.ts` as its own group with `TD_TMP_BASE` on disk (5da54cb). Base agreed; full run waits for Base's "final main is ready".
- 50-file rerun: 7 pass, 43 fail (`rt/base-perfile3.txt`, logs `rt/perfile3-logs/`). shadow-follow and shadow-waiting must run alone.
- `strace` installed on the server. An orphan full-suite job (SSH gone, job still running) was stopped at 4:37 AM: job.sh does not notice a dropped client. Not fixed.
- Deck: `~/Desktop/HTML View/tests-cores-memory-deck/tests-cores-memory.html`.
- **Final run (Base's rule, 26/12):** from the companyOS-base checkout, `~/Desktop/Repos/orchestrator/remote-test/final-run <out folder>`. It runs `test:full` with 8 groups, then each failed or unrun file alone; `FINAL-FAILED` lines are the findings. Accepted: autocat.e2e, shadow-follow, shadow-waiting, codefix/shadow (and whatever new list Base sends); bundle-shapes counts from the Mac.
- 26/12 about 12:12 PM: worktrees get git history (repo name from the common git dir), merge-base works; job.sh has 6 slots (deployed). Flow page: ~/Desktop/HTML View/mac-to-test-server.html
- Routing alarm: `python3 -I route_check.py` (exit 1 + one line: hook not set up, or a session's latest heavy run of the last hour ran on the Mac). Run by the Orchestrator's Mac guard.
- TLA jar for Base's updater model check: `/srv/cache/tla/tla2tools-1.8.0.jar` (sha256 28db9aef..., copied 26/12; copy again after a rebuild of the server).
- 26/12 about 10:40 PM: job places stay at 6 (tried 8 for a few minutes, then reverted): with 6 held, 5-min sample CPU averaged about 54%, peaked 92%, load peaked 31 on 16 vCPU (8 cores); memory max 6.8 of 30 GB. job.sh now logs each job's wait to /var/lib/remote-test/waits.log (server).
- 27/12 about 1:15 AM: server /tmp (tmpfs, shared by all jobs) filled 4 GB and failed job 20261227-005507-47bc2dd9. Now 10 GB (/etc/fstab); job.sh gives each job TMPDIR=/tmp/j-<id>, removes it at the end, and sweeps /tmp entries unchanged since the oldest live job started (not *.lock). The main disk was not full (13%).
- 29/12 1:18 AM: idle stop is 15 min (was 20; timer every 2 min, so 15-17 min). The route-heavy hook adds no --fallback-local: if the server cannot start, a run fails, it does not move to the Mac. Half size (c7i.2xlarge) waits for Pratham's yes in the Test Server session; with it, set 3 job places in job.sh. 27-28/12 sar (10-min samples): peak RAM 10.8 GB, so 8 GB sizes do not fit.
- 29/12 1:31 AM: server is c7i.2xlarge (8 vCPU, 16 GB), on Pratham's 'yes resize now' in the Test Server session. Job places 3, /tmp 6 GB. A stop is undone within seconds by any waiting Mac client (ensure_running), so resize.py-style changes must change the type the moment it is stopped. Sampler: remote-test-sample.service writes /var/log/remote-test-sample.log. Promised Base: tell it before any restart and wait for its ok.
- 29/12 2:40 AM: server back to c7i.4xlarge, 6 job places, /tmp 10 GB, TEMPORARY until companyOS-base v0.3.46 is released (Pratham, question 330: 'full size until the release, then half'). After Base says it is released: get Base's ok, then scratchpad resize (stop, type c7i.2xlarge the moment it is stopped, start), job.sh back to 3 places, /tmp 6 GB. README and infra.py already say the half size.
- 29/12 4:25 AM: 10 job places until v0.3.46 is released (Base asked). Back to 6 at once, without a new request, if 5-min load > 40 twice or free memory < 4 GB; then tell Base. At the release resize, set 3.
- To do, after v0.3.46 (Base, 29/12 4:31 AM): each start runs git fetch --depth=N into a new temp folder and packs in Python (15-30 s, 40-50% of a Mac core each; 72-86 s runs for <10 s of tests). Idea: cache the packed history per commit, or keep a bare repo on the server and send only new commits plus uncommitted files. Measure where the time goes first.
- 29/12 2:16 PM: Pratham (from the Orchestrator page): test runs back to the Mac, server stopped. `test-where mac` now also covers direct `remote-test` calls. Back: `test-where server` (the server is still c7i.4xlarge; half size was agreed for after 0.3.46).
- 29/12 2:28 PM: back on the server until v0.3.46 is released, then off (question 342, answered in Base's session). On Base's "released": `test-where mac`, stop the instance (stop only). No half-size step.

## 29/12 3:40 PM: after the Mac restart (3:29 PM)
- Server, switch and idle timer fine. No local watcher or daemon of the test server exists, so nothing to restart.
- Two uploads cut off by the restart left `job.sh` stuck in `tar` (no slot held), which blocks the idle stop. Stopped both by PID.
- Cause, not fixed: sshd `ClientAliveInterval 0`, and `tar` in `server/job.sh` has no time limit. After a Mac crash, check `ps -eo etimes,args | grep job.sh`.

## 30/12 11:25 AM: server off, tests on the Mac
- AWS showed `stopped` at 11:24 AM (stopped by the server itself, last start 29/12 7:40 PM). `test-where` set to `mac`. Nothing deleted.
- Cost while stopped: the 50 GB gp3 disk `vol-08fac8e750895a667`, about USD 4.56 a month. No elastic IP, no NAT gateway.
- Base needs Linux once more (sandbox check + one run of the program) after Pratham's yes to question 376. This session starts it, sets `test-where server`, and stops it after.

## 30/12 11:27 AM: the server is DELETED (instance and disk)
- Done by the Orchestrator on Pratham's word. Kept: VPC, security group, role `remote-test`. Saved server files: `server-disk-30-12/server-files.tgz`. `test-where` stays `mac`.
- `~/.config/remote-test/config.json` still names the deleted instance; `create` writes the new id.
- Rebuild: `RT_PROFILE=bsc-dev-admin RT_TYPE=<size> python3 infra/infra.py create` (needs boto3: `~/.local/share/remote-test/venv/bin/python`). `bootstrap.sh` now has `/tmp` 10G, the sampler and `ClientAliveInterval 60`; not yet run on a real server.
- Job places are 6 in `job.sh`, sized for c7i.4xlarge. Set fewer for a smaller machine.
- Base's v0.3.46 Linux checks: create nothing before Pratham's yes to question 376. Run them with `REMOTE_TEST_MODE_FILE=<file holding "server">` so the global switch stays `mac`. Delete the machine and disk right after.

## Ready for Base's Linux check (create only after Pratham's yes to question 376 and Base's "built")
1. `RT_PROFILE=bsc-dev-admin RT_TYPE=t3a.medium RT_DISK_GB=20 RT_BOOTSTRAP=bootstrap-lin.sh RT_CONFIG=~/.config/remote-test/lin46/config.json ~/.local/share/remote-test/venv/bin/python infra/infra.py create`
2. Wait for `/var/lib/remote-test/bootstrap-done` (SSM).
3. Send Base: mode file `~/.config/remote-test/lin46/mode`, config file `~/.config/remote-test/lin46/config.json` (absolute paths).
4. On Base's "done" (pass or fail): terminate that instance (its disk goes with it) and check the volume is gone.

## 30/12 12:07 PM: temporary Linux machine is UP for Base's v0.3.46 checks
- `i-02e9eed2612787cd0` (t3a.medium, 20 GB, BSC dev). Yes: page question 376 (ref a20c40f4). The setup script worked on the first start.
- TERMINATE it when Base writes "done" (pass or fail), then check its volume is gone. Config: `~/.config/remote-test/lin46/`.

## 30/12 12:17 PM: temporary machine deleted
- Base's Linux checks passed (12:16 PM). `i-02e9eed2612787cd0` terminated; volume `vol-0fd7ee199fa0d8e74` gone; no `remote-test` instance or volume left. `~/.config/remote-test/lin46/` removed.
- No test server exists now. `test-where` is `mac`.
