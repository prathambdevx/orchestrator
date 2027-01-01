---
name: build-loop-v2
description: Use before any code or plan change in any repo (a feature, a bug fix, a refactor, a port, a migration, a plan), and whenever someone asks for a review loop. The lean loop (from 18/12/2026): the builder proves the change with failing-then-passing tests and a simulated end-to-end run, then at most one Opus review (plus one security review and one fresh sign-off for risky work); only common or dangerous findings block, the rest become issues with a live signal. The successor to build-loop (which stays, with the shared lessons file, hooks and stall check).
---

# Build loop v2: prove by simulation, review once

> **In companyOS-base, use the repo's own copy:** `.claude/skills/build-loop-v2/SKILL.md` (same rules, with that repo's exact commands). In any other repo, apply the same steps with that repo's own test command, repo-wide checks and simulator: if the repo has no simulated end-to-end harness, the builder writes a scenario test that drives the change through its public entry point with the outside systems faked, and runs the old/new comparison by hand on the base and branch. Lessons file: `~/.claude/skills/build-loop/LESSONS-LEARNT.md`. Stall check: `bash ~/.claude/skills/build-loop/scripts/stall-check.sh <repo>`.

Version 1 (`.claude/skills/build-loop/SKILL.md`) ran a round reviewer until clean and up to 3 fresh sign-offs. On 18/12/2026 that found real bugs, but many rounds went on rare edge cases, and several fix rounds added new regressions that the next round had to catch. v2 moves the weight to proof the builder runs itself (tests plus a simulated end-to-end run of real behaviour) and keeps a review where a person-facing risk needs one. The owner decided this on 18/12/2026.

Shared with v1 and not copied: the hooks (`.claude/skills/build-loop/hooks/`), the progress page (`.claude/skills/build-loop/progress/`), the stall check (`.claude/skills/build-loop/scripts/stall-check.sh`) and the lessons file. **Read `~/.claude/skills/build-loop/LESSONS-LEARNT.md` before routing**, and put this line in every builder and reviewer brief: "Read `~/.claude/skills/build-loop/LESSONS-LEARNT.md` first and check this change against every lesson that applies."

> **Two copies, always in step (26/12).** A rule change here goes into companyOS-base's copy in the same go, and the other way round. Check: `python3 ~/Desktop/Repos/orchestrator/scripts/skill-sync.py`.

## 1. Route

Take the highest level any signal reaches. Write the level and its signals at the top of the history file (`## Level`), and tell the person in one line.

| Level | Signals (any one is enough) | What runs |
|---|---|---|
| **L0 Text** | Docs, comments, skill or prompt wording that changes no behaviour | Edit yourself; repo-wide tests; no review |
| **L1 Small** | One file, a few lines, a clear fix, no L3 area | One builder (or yourself); tests + simulated run; **one Opus review** |
| **L2 Standard** | Several files or one module, or new behaviour, no L3 area | One builder; tests + simulated run; **one Opus review**; no fresh sign-off |
| **L3 Risky** | Money, secrets, sign-in or access, data writes or SQL, the sandbox or relays, start-up, the updater, code fixes or deploys, a client's server, or what a store, customer or person is told (26/12) | L2 **plus** one `security-reviewer` pass (when secrets, sign-in, SQL, input, outside fetches or the sandbox are involved) **plus one fresh sign-off**. Other behaviour changes are L2, with one real run when the simulation fakes the changed layer |
| **L4 Large** | A new module, a migration, a redesign, several repos, or more than about 5 tasks | Plan first (section 5), one `architect-reviewer` pass, then each task at L2 or L3 |

## 2. Build and prove (the builder does this before any review)

One `executor` builder per task, **one session for the whole task** (every later fix goes back to that same session, so it keeps the code and history in mind), in its own worktree (`git worktree add -b <branch> ../<name> origin/main`). Its brief has the goal, the files, the history file path, the lessons line, and these duties:

0. **Scenario matrix first** (required for any change to a multi-step flow, L2 and up; added 19/12/2026). Before writing code, write `## Scenario matrix` in the loop doc: one table of the flow's states and variants that the change can meet. Examples: record type (store hold vs FC hold), status before and after, who or what triggers it (staff, webhook, job, Shopify), the order of events (refund before or after QC, restock before or after QC), one unit vs several, first vs second attempt, a repeat or retry, a restart in the middle. Each row gets a scenario test, or a one-line reason it cannot happen. Missing rows are the main source of bugs that tests do not catch; the reviewer checks the matrix for missing rows, not only the code.
1. **Failing-then-passing tests** for every behaviour it adds or fixes, shown failing on the base commit and passing on the branch, with both results in its report.
2. **Simulated end-to-end run** (required from L1 on behaviour changes):
   - **Existing behaviour unchanged.** Run the shadow harness on the base and on the branch, from two worktrees beside the repo (never under `/tmp`, see #515): `bun scripts/shadow-waiting.ts all --root <checkout> --out <file>.json` for each, then `bun scripts/shadow-waiting.ts diff <base>.json <branch>.json`. Every behaviour difference must be intended and listed; prompt changes listed.
   - **New behaviour works end to end.** Add a scenario for the new behaviour to the harness (`scripts/shadow/scenarios-*.ts`), with the outside edges faked (Slack, the model, plugins, Google, AWS), and show it posts, saves and refuses exactly what the goal says. Include the person-facing cases: a refusal, a private place, a restart in the middle, a retry.
   - **Outside systems.** A flow that talks to GitHub, Bitbucket or another outside system also runs the `companyos-e2e` harness (`~/Desktop/Repos/companyos-e2e/README.md`) on the scratch repos before release.
   - **Fakes built from real replies.** A faked outside system (an API, a webhook, a database row) returns a real recorded body or row, scrubbed of personal data, not an invented one. Invented shapes hide bugs: a reply of `"Success"` faked as `"success"`, a store type saved as a number faked as text. Keep the recorded samples next to the tests and say where each came from.
   - **Real-data replay, read-only** (required when the change decides something from stored data, L2 and up). Before review, run the new decision code, read-only, over real recent rows (for example the last 30 days of matching records in a database the repo can read) and list what it would decide differently from today, with counts and a few example ids. Every difference must be intended. No writes, no outside calls that change anything; if no read access exists, say so in the loop doc and name what was not replayed.
3. **Prove by running:** import each changed module, call each changed entry point with default arguments, `bun build server.ts`, and one server start with `NO_POLL=1` on a free port copy of `bundles/test`, stopped by its PID.
4. The repo-wide checks (section 6) and `npm run lint`, `npm run typecheck`.
5. **Loop until the simulated run is clean before asking for review.** When the run shows an unintended difference or a failing scenario, fix it, add or adjust the test, and run the simulation again; repeat until every difference is intended and every scenario passes. Record each run (what failed, what was fixed, the re-run result) in `## Simulated e2e`.
6. Commit each item with named paths. Never push, merge, post or touch a real database.

## 3. Review (once)

- **One Opus review** (`code-reviewer` with `model: opus`; `security-reviewer` when the change has an attack surface). Brief: the worktree, `git diff origin/main...HEAD`, the history file, the goal, and "look outside the changed files: other callers, other readers of the same data, restart and retry paths; check the scenario matrix for missing rows and say which rows the tests do not cover". The reviewer re-runs the simulated run, proves by running, and reports `Findings: N harmful, M minor.` with file:line, a concrete failure, a fix, confirmed or unverified, and **common or rare** for each harmful one. The WHOLE report goes in its FINAL message.
- **What blocks after the review:** a harmful finding blocks only when it is **common**, or it loses data or money, leaks a secret or private words, opens a security hole, makes a false statement or promise to a store or customer, posts twice to a person, or breaks behaviour a live client relies on. Everything else (rare timing orders, restart windows, wording) becomes a GitHub issue with a named live signal, and the task goes on.
- **Who gets the findings:** the reviewer is always a different agent from the builder. Its findings go to the lead, who sends only the blocking ones to the SAME builder session. Never let a reviewer message the builder directly (the builder would then report to the reviewer, skipping the lead's decision).
- **Three failed rounds stop the loop (26/12).** After a third review or sign-off that still has a blocking finding, do not fix again: re-plan the design or cut the scope, and tell the person in one line.
- **After fixes:** the builder fixes the blocking findings with failing-then-passing tests and **re-runs the simulated run** every time (fix rounds are where new regressions came from), and records the re-run in `## Simulated e2e`. The reviewer also re-runs it when checking the fix. The same reviewer checks only the fixes, in its own session. No new full review.
- **L3 only: one fresh sign-off** by a new Opus reviewer with the whole history. Its blocking findings go back to the builder; the lead verifies the fix (tests, simulated run) and merges without another sign-off.
- **Minor findings** are never sent back unless one is a false statement to a person, a silent failure or a leak. The rest go into one checklist issue per task.
- **Model-dependent behaviour** is settled by a replay of real past threads (scrubbed) or a live-model replay of the exact input, not by another review.

**Harmful** means: wrong data or money; a lost or doubled event; something stuck for good; a crash or a server that will not start; a security hole; a secret, personal data or a client name leaking; a false statement to a person; behaviour that changed for a live client; a test that hides a bug. Everything else is minor.

## 4. The history file (the loop doc)

One per task: `.claude/loops/<branch>.md`, git-ignored. Every brief names it. In order:
- `## Now`: what runs, the last commit, what comes next.
- `## Level` and the signals that set it.
- `## Scenario matrix` (multi-step flows): the table of states and variants, each row with its test or its reason.
- `## Simulated e2e`: the real-data replay (rows read, differences, examples) and where each faked reply was recorded from; and **every run's results go here**: the shadow command and the two commits compared, the scenario count, behaviour differences (each listed and marked intended or not), prompt changes, the new scenarios and what they proved, any `companyos-e2e` run, and anything the simulation could not cover (real Slack, real Google, real systemd, the live model).
- Each round: commits, test counts, each finding (id, severity, common or rare, file:line, one line) and what was done with it.
- `## Issues raised` (rare findings and unrelated finds, with URLs) and `## Live signals` to watch after release.

## 5. Plan and split (L4)

Write the design as `plan-v1.md` and revise it; one `architect-reviewer` pass on the plan. Split into tasks that are each **one end-to-end slice that can be tested on its own** (never one task per layer, never one rule split across tasks). Show the person the task list (label, files, dependencies) and start on their yes. Start every task the moment the code it needs exists, at most 6 agents at a time (see the rule "Never wait for a merge or a review" below). Each task runs the L2 or L3 path above. **When every task is merged into the plan branch: one simulated end-to-end run over the whole branch (the old/new shadow plus every task's scenarios together) and one fresh sign-off over the whole branch**, because bugs between tasks (a shared registry, a merged file, two tasks touching one flow) only show there. Then merge the plan branch into `main`.

## 6. Tests

- Every round: the changed tests, every test file that imports a changed module, and the repo-wide checks: `BUNDLE_DIR=bundles/test bun test <files> src/core/no-company-data.test.ts src/plugins/slack/mentions.test.ts src/plugins/boot.test.ts src/fleet/event-names.test.ts verify/formal/updater/sync.test.ts`, plus `src/plugins/slack/file-reads.test.ts` once the shared file reader is on `main`.
- A new or renamed `logEvent`/`logFail`/`logAuto`/`logTeam` event name is registered in `src/fleet/event-schema.ts` (then `UPDATE_EVENTS_FIXTURE=1` for the schema fixture).
- After every merge into `main`, run the repo-wide checks on `main` before the next merge.
- No full suite per branch. Before a release, run the full suite once on `main`, alone: `ALLOW_FULL_SUITE=1 BUNDLE_DIR=bundles/test bun test`.

## 7. End of the work

1. Merge into `main` only when nothing blocking is left, the simulated run is clean, and the repo-wide checks pass on the merged result.
2. Close the issue with what changed; file one checklist issue for minors and one issue per rare finding.
3. Release and deploy only on the owner's yes, after the full suite.
4. After release, check the live signals once within a day and again after a week.

## Rules (unchanged from v1)

- **Never wait for a merge or a review.** A task waits only for code that does not exist yet, or for files that another running task is changing. Code that is committed on a branch counts as existing: start from that branch (join two branches if the task needs both), and rebase after the merge. After every commit, merge, review or plan change, work out what can start now, and name the one real reason for each task that still waits. (Owner, 26/12/2026: seven slices had waited hours for a merge.)
- Builders never push, merge, deploy, post to Slack, touch a database or print a secret. Reviewers never edit code. Stop processes by PID only.
- The lead watches every agent with the 15-minute stall-check cron (`bash .claude/skills/build-loop/scripts/stall-check.sh <repo>`) and acts on stopped or stuck agents.
- Client-data scan: read every hit with `scan-explain.py <worktree>` first. A person's name, a client term or a real id is renamed, never allow-listed. A generic English or code word, field name or shape may be added to `REVIEWED_FALSE_HITS` as `"<file> <hash>"`. Never disguise text to pass the scan.
- Unrelated finds get their own GitHub issue, never a fix in the branch.
- New agent abilities are default behaviour with no switch.
- No client name, host, id or person in any tracked file or test.
