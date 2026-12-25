# remote-test

Runs a heavy test command (full suite, Maven build, screenshot run) for the current git repo on an EC2 server instead of the Mac.
Built 25/12/2026 at Pratham's request ("some general logic we built such that running tests on ec2 instance is easy for us").

## Status: AWS side deleted (25/12/2026, about 11:15 PM IST)

Pratham: "make sure whatver we acreated gets deleted". Deleted in the DevX account and read back as gone: the server
`i-0c780e59a655be490` (terminated) with its disk and network card, security group, route table, internet gateway, subnet, VPC,
IAM role `remote-test` (inline policy `ssm-agent-only`) and instance profile. No snapshots or AWS key pairs were made. Nothing costs money now.
The code stays here. On the Mac only the SSH key (`~/.config/remote-test/id_ed25519`) and the boto3 venv remain; the config file is removed,
so `remote-test` answers exit 75 (unavailable) and `--fallback-local` runs on the Mac.

**Create it again (needs Pratham's yes for the AWS account, size and price):**
1. `aws sso login --profile devx-consultancy-admin`
2. `~/.local/share/remote-test/venv/bin/python infra/infra.py create` (makes the VPC, security group, role and server, and writes `~/.config/remote-test/config.json`). The DevX organisation policy needs the tags `Environment`, `Department`, `CreatedBy` (already in `infra.py`) and blocks new S3 buckets (not used).
3. Wait about 8 minutes for the bootstrap (`/var/lib/remote-test/bootstrap-done` on the server), then run any job.
4. Hook (only with Pratham's yes): add `hooks/route-heavy.py` as a PreToolUse hook on Bash in `~/.claude/settings.json`.

**Base trial, 25/12 (stopped early on Pratham's word):** about 10 minutes in, 586 results (451 pass, 135 fail) from 30 test files. All 135 failures
were in `scripts/`: `shadow-waiting` 70, `root-files` 36, `shadow-follow` 18, `setup-sh-bun` 4, `updater-tools` 2, `replay-requests` 2,
`setup-sh-rootfiles`, `route-check`, `release` 1 each. Causes seen: the shadow harness exits 1 on Linux, and `root-files.sh` refuses `/tmp` folders not
owned by root. Unverified whether all are Linux-only or partly caused by the copy (no `.git` folder). Mac baseline: 15,946 tests in 3,365 s.

## Use

```bash
cd <any folder in a git repo>
~/.local/bin/remote-test -- 'bun install && ALLOW_FULL_SUITE=1 BUNDLE_DIR=bundles/test bun test'
~/.local/bin/remote-test --fallback-local -- '<cmd>'   # run on the Mac when the server or the AWS login is unavailable
~/.local/bin/remote-test --dry-run -- true             # list the files that would be copied
```

- The command runs with `bash -c` in the same sub-folder of a fresh copy of the repo. Output streams live; the exit code is the command's.
- Exit 75: the server could not be used (no config, AWS login expired, server not online). Nothing ran remotely.
- Up to 3 jobs run at once; the others wait for a slot. `--timeout` (default 7200 s, max 14400 s) stops a job.
- The server starts itself when stopped (1-2 minutes) and stops itself after 20 minutes with no job.

## What is copied

Tracked files that are unchanged (already on the git host), plus untracked files git does not ignore and tracked files changed locally,
**except** names on the deny list (`.env*`, keys, credentials, `.npmrc`, `*.sql`, `*.csv`, ...) and files whose body looks like a key or token.
`.git`, `node_modules`, build output and anything git ignores are never copied. Each job gets its own folder and its own `HOME`; both are deleted
at the end, and leftover processes of the job are killed. Only download caches (bun, npm, Playwright browsers) are shared, in `/srv/cache`.

## Where it runs

| Item | Value |
|---|---|
| Account | DevX consultancy, profile `devx-consultancy-admin`, Mumbai `ap-south-1` |
| Server | `c7i.4xlarge` (16 vCPU, 32 GB), Ubuntu 24.04, 100 GB encrypted gp3; USD 0.714/hour while running |
| Network | its own VPC `10.77.0.0/16` (no peering), security group with **no inbound rules** |
| Access | SSH inside an SSM session (`AWS-StartSSHSession`), key in `~/.config/remote-test/` (never in this repo) |
| Role | inline policy `ssm-agent-only` (agent channels only; no Parameter Store, S3 or other data). Jobs cannot reach the metadata service (iptables) |
| Tools | Java 11 (default) and 17, Maven 3.8, Node 22, Bun, Python 3, Playwright system libraries |

Config on the Mac: `~/.config/remote-test/config.json` (`profile`, `region`, `instance_id`, `key`, `allow_bsc`).

## Files

| File | What |
|---|---|
| `remote-test` | wrapper linked from `~/.local/bin`; makes the boto3 venv in `~/.local/share/remote-test/venv` on first use |
| `remote_test.py` | the Mac client: file picking, server start, SSH over SSM, fallback |
| `server/job.sh` | one job on the server (user `runner`) |
| `server/idle-stop.sh` | systemd timer: stop after 20 idle minutes |
| `server/bootstrap.sh` | EC2 user-data: tools, user, sshd, iptables, timers |
| `infra/infra.py` | `create` / `status` / `update-scripts` (pushes job.sh and idle-stop.sh to the running server) |
| `tests/` | `~/.local/share/remote-test/venv/bin/python -m unittest discover -s tests` |

## Limits (25/12/2026)

- The DevX organisation policy blocks new S3 buckets and needs the tags `Environment`, `Department`, `CreatedBy` on new servers.
- Enigma Maven builds need the CloudRepo login, which is not on the server: they fail there for now (Base first, Pratham 25/12).
