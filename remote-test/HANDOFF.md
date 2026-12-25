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
- **Running when handed off:** per-file run 2 (the 58 files, Bun 1.3.6, own HOME per file, bwrap): output `base-perfile2.txt` in the same folder. Send the result to Base (`enigma-ticket-desk-d5`) when it is complete (last line `exit N`).
- Root rerun on clean Ubuntu (root-owned copy at `/srv/cache/rootrun`, can be deleted): setup-sh-bun 6/9, updater-tools 8/4, route-check 14/1 (db.tunnel WARN line), setup-sh-rootfiles 5/1 (needs git), root-files 4/37. Base keeps these on the Mac. Logs `rootrun2.out`, `rootrun3.out`.

## Agreed with Base (enigma-ticket-desk-d5)

- Full suite stays on the server; Base always also runs the repo-wide list, scripts/gates, lint and typecheck on the Mac for the same commit. Clean = both.
- Base builds `bun run test:full` in companyOS-base (`--groups N` / `TEST_GROUPS`, default 2, server 8, same rules). When it is on main: switch the hook and server to call it (one copy of the logic).
- **Do not start a full run until Base says the final main is ready (about 8:00-10:00 AM IST 26/12).**
- Later: a git setup on the server (origin/main files as a base commit, branch on top) so lint/typecheck can run there.

## Open points

1. The BSC SSO login expires about **11:22 AM IST 26/12**; after that routed runs fail until `aws sso login --profile bsc-dev-admin` (Pratham).
2. SSM Run Command is flaky ("Instances not in a valid state" now and then, while SSH-over-SSM jobs work). `infra/infra.py update-scripts` has not pushed the 4-slot `job.sh` yet (server still 3 slots). Retry; root cause not found.
3. Server-only failures to separate for Base: missing `.git` (gates, setup-sh-rootfiles), Linux /tmp ownership (root-files), Bun version (fixed: Mac's Bun now), shared HOME (fixed per group).
4. The 25/12 DevX setup is deleted and verified; do not use profile devx-consultancy-admin for this.
