# Orchestrator state

Read this first after a restart or compact. Update it after every handoff and every report. All times are IST.
Last update: 24/12/2026, about 3:57 AM.

## Live names (confirmed 24/12, 3:54 AM). Before every send: `python3 scripts/resolve-session.py "<name>"`

| Session | SendMessage name | pid |
|---|---|---|
| Eshopbox | `bsc-enigma-0f` | 6055 |
| Eshopbox Inventory | `bsc-enigma-d8` | 18161 |
| Darzi | `bsc-enigma-34` | 86861 |
| Base | `enigma-ticket-desk-d5` | 84958 |

## Questions held for Pratham

"Yes in" = the session where he must give the yes. A relayed yes does not count.

| # | Short name | Session | Question | Recommended | Yes in | Blocks |
|---|---|---|---|---|---|---|
| 1 | One developer list for all | Darzi | Switch on one list: Pratham, Kartik, Mridul and Jinang approve any ticket and start the PR flow on Enigma, POS and bsc-platform? It lets Mridul and Jinang approve prod writes, and replaces the POS rule of 18/12 (every write waits for Jinang). | Yes, matches his words of 24/12 | Darzi | the list, the `#bsc-devs` post |
| 4 | FOS wording in dev post | Darzi | `#bsc-devs` post: is FOS = "Found Out of Stock" the right wording? It is a guess by the Eshopbox session. | none | Darzi | the post |
| 5 | UAT warehouse for PO/STO | Eshopbox | PO/STO on UAT: which warehouse for `fc_location` 1? (a) the PROD warehouse Eshop_XMUM2 / 3157, or (b) stay on the QA account (11470) and ask Eshopbox for a working QA location | (b): UAT must never create real consignments | Eshopbox | the UAT two-deliveries re-run and the date mapper fix |
| 6 | GitHub seat for personal account | Eshopbox | GitHub seat for `prathambhatia` (134 of 134 used): (a) buy one, or (b) remove an inactive member | (b), from the 8 outside collaborators with no PR or issue activity. List: `~/Desktop/Repos/bsc-enigma/.claude/loops/github-seat-candidates-2412.md`. Reply with the login to remove. | Eshopbox | the invite, read access to companyOS-base |
| 7 | Hemming to RTW on prod | Eshopbox | Hemming→RTW for designs 9666 and 8243 (16 SKUs, 652 order lines: 491 delivered, 85 shipped; 4 Eshopbox rules off; 2 Shopify products): run the guarded SQL on the prod DB from the Darzi server with the postgres write login? The Mac cannot reach the DB. | Yes. Read the one-page plan first: `~/Desktop/Repos/bsc-enigma/.claude/loops/hem2rtw-9666-8243/plan.md`. Backups, count checks and an exact undo are ready. | Eshopbox | the conversion, the Shopify updates |
| 8 | Note to Janak | Inventory | Send draft 1 (below) to Janak in `#vendor-stock` as Pratham? | Yes, after he reads it | Inventory | nothing |
| 9 | Two questions to Janak | Inventory | Send draft 2 (below) to Janak? | Yes, after he reads it | Inventory | the bulk update build |
| 10 | Vendor codes do not match | Inventory | Prod vendor codes: 1,728 of 2,098 BESPOKE fabrics (10 vendors) hold a name and a code, so a report's bare code finds nothing. (a) clean up the prod rows, or (b) match one whole word of the stored code and refuse if more than one fabric matches | (b): no prod data change. 943 of 986 codes match one fabric; 43 codes match several (322 fabrics), so Darzi asks the person to pick. 1,008 name-only fabrics stay as today. | Inventory | prod go-live of the vendor stock flow |
| 11 | Base release and Linux test | Base | Next release, after one real run on the EC2 Linux test box (small cost)? #575 and #580 changed the sandbox and are proven only on a Mac. The release also makes every write available with a click for all clients, refunds and capture included, TWT too. | Yes to both; two such bugs passed on the Mac and failed on Linux | Base | the release |
| 12 | Eleven old Base worktrees | Base | 11 worktrees. For the 10 `companyOS-base-wt-` ones (alerts-sim, bigcode, buildproof, setupstop, signed, statejudge, shortreply, noise, templates, devpost): commit loose files as work in progress, push the branches to GitHub as a backup, remove the folders? | Yes; keep `companyOS-admin-wt-ether` as it is | Base | disk only |
| 13 | Three unfinished Darzi branches | Darzi | What to do later with `silent-wait` (7 commits), `sync-wh` (4 commits) and `agent-a91b3929baafcf6d1` (`fix/nightly-exam`, 4 uncommitted files) | Keep all three (kept for now) | Darzi | nothing |
| 14 | Mokobara customer data open | Base | **First, urgent.** Mokobara backend (`posx-mokobara-backend`, prod branch, `06cdfb6`). A: the 4 `GET /datachannel/*` routes have no login, only a `from: datachannel` header (`src/api/middlewares.ts:754-770`); they return customer names, emails, phones and staff PIN fields. B: SQL injection in `src/modules/employee-performance/service.ts:195` and more, behind an admin login. Read in code by Base; not tested live, and a firewall in front was not checked. Who tells their developers? | Tell them about A the same morning: add a real key, change the staff PINs, check the access logs. B next, as high priority. | Base | nothing |
| 15 | Sheets in store channels | Base | Data sheets into a store channel are refused, because everyone there sees customer details. Allow after an approval click? | Yes, after a click | Base | nothing |
| 16 | Customer details in logs | Base | Customer details in client logs that the agent reads: leave, mask card numbers and phones, or mask everything? | Mask card numbers and phones | Base | nothing |
| 17 | GitHub tokens in settings file | Orchestrator | `~/.claude/settings.json` holds 2 GitHub tokens in plain text, in `permissions.allow` entries 9 and 28 (counted from 0). My builder agent printed that file, so they are also in its local transcript. Revoke both on GitHub and remove the two entries? | Yes: revoke first, then remove the entries. Check first that nothing still uses them. | Orchestrator | nothing |

### Draft 1, to Janak in `#vendor-stock`, as Pratham (NOT sent)

> hi, your 5 leggiuno fabrics are on staging: BERPPLSOBE-1214, BERPPLSOWH-1215, BERPPLSOGR-1216, BERPPLSOLI-1217, BERPPLSOPU-1218 (vendor R.P.Enterprises, vendor codes LL1405, LLW1005, LL1202, LL1206, LL1208). your pdf test worked: they now have 26.2 / 52.9 / 54.3 / 31.7 / 46.2 m.
> from now on please tag @Darzi when you post a report, otherwise darzi ignores it. in the thread, tag darzi to get an answer at once; without a tag it answers your replies after 2 minutes.
> after approve, darzi posts "✅ Updated in Enigma inventory" with a table of what changed in enigma.

### Draft 2, to Janak (NOT sent)

> hi, two questions before we build the next part:
> 1. bulk update: which fields do you want to change in bulk on existing items? and is it on fabrics, on designs, or both?
> 2. bulk create: do you ever need different design types in one excel (for example shirts and trousers), or is one design to copy per upload enough?

## Decisions log

Pratham's words. "Checked" = I read them in his own message in the Eshopbox transcript (`7fd8c07a…`); spelling cleaned.

| When | Topic | His words | Source |
|---|---|---|---|
| 24/12, 1:10 AM | Darzi replies | "before replying darzi should never ask for approval, approval is only needed for write only plan that too if its below confidence" | Checked |
| 24/12, 3:19 AM | Who to tag | POS: Jinang. Website and mobile app: Mridul ("website and mobile app have same backend code"). | Checked |
| 24/12, 3:30 AM | PR flow | "lets keep it simple for pr flow in any thing for eg in POS, enigma, bsc platform, pratham kartik mridul jinang all are allowed to start pr flow". Replaces his per-system list of 3:29 AM. | Checked |
| 24/12, 3:32 AM | Darzi work | "whenever i give u any work related to darzi u have to hand off it to darzi session" | Checked |
| 24/12, 3:33 AM | `#bsc-devs` post | "once its done and deployed we will send our drafted reply to bsc dev and tag mridul in bsc devs". Also: Darzi confirms that the PR flow works in the bsc-platform channel. | Checked |
| 24/12, 3:36 AM | Ticket approval | "all 3 jinang kartik pratham as well as mridul should be allowed to approve any ticket" | Checked |
| 24/12, 3:39 AM | While he sleeps | "make sure u dont ask me any ques and dont stop complete ur work" | Checked |
| 24/12, 3:39 AM | "Base session" | The manager entry "Base", renamed from Ticket Desk Production | Checked |
| 24/12, 3:40 AM | Prod cherry-pick PR | "yes u can port this code from base session ... this rule applies to pos and bsc platform, enigma pr flow stay as it is right now" | Checked |
| 24/12, 3:42 AM | PR template | "PR template and testing logic simulated test all this should also be ported from base" | Checked |
| 19/12, 4:01 AM | PR flow does not build | "port the company base os code regarding PR flow, it never stops, and it doesnt try to build in PR". So the repo's CI decides. | From Darzi's brief `feat-gh-prod-pr-brief-v2.md`, not checked by me |
| 24/12, 3:52 AM | Questions | "any session should forward its questions to orchestrator always if orchestrator has doubts it asks me otherwise replies directly to that session because it would have more context of my decisions" | Checked |
| 24/12, 3:14 to 3:16 AM | Writes in base | "by default all write apis have needsclick on , if any client wants to turn it off they can ... in fix mode, but in propose mode obviously they stay on". Deletes are in the catalogue too, with a click. Base also reports "no need to keep a never list" (24/12), in reply to a list that named TWT refunds. | First quote checked in the Base transcript; the second is Base's report |
| 24/12, 4:09 AM | Prod PR step (question 2) | "Yes, go ahead as recommended.": merge and switch on the prod PR step for POS and bsc-platform once it passes its checks. | His click on the page; Darzi confirmed it arrived |
| 24/12, 4:14 AM | Store asks to mark delivered (question 3) | "If they have asked us to mark as delivered we do so , from now on we do not ask stores this question update darzi's procedure wherever this is mentioned, if stores are saying to mark it as delivered we do not ask this ques, teach brain this and also show me new drafted reply before sending" | Typed on the page, sent to Darzi |

Answers I gave (my reading, not his words):

| When | Session | Answer |
|---|---|---|
| 24/12, 3:55 AM | Darzi | Keep the 3 unfinished branches. `sync-wh` may be reviewed after the three builds, but not merged. |
| 24/12, 3:55 AM | Inventory | Leave the staging metres. Make the read-only vendor code list if prod read access already exists. Keep asking which vendor for a stockist heading. Build no bulk update or "design to copy" column yet. |
| 24/12, 3:56 AM | Base | Keep the 24/10 rule (a plan at or above the bar runs on its score alone), as today. No push, commit or removal of the 11 worktrees, no EC2 start and no contact with Mokobara before Pratham answers. |

## Routing log

| Time (24/12) | Session | Item | Status |
|---|---|---|---|
| 3:47 AM | all four | Intro and heavy-job rule | Done |
| 3:47 AM | Eshopbox | Stale `bun probe.ts`, pid 82056 | Done. Stopped by Eshopbox; I confirmed it is gone. |
| 3:47 AM | Darzi | Is `scrub()` in `pos-aws.ts` fast on long strings? | Done. Under 2 ms on `fadf3182`, by Darzi's measurement. |
| 3:49 AM | Base | 13 leftover worktrees | Done: 2 removed, 11 kept (question 12). Leave the 11 out of the daily report. |
| 3:49 AM | Darzi | 6 leftover worktrees | Done: 0 removed. ci1, ci2 and ciall are in use; Darzi removes ci1 and ci2 once that work is live. 3 kept (question 13). |
| 3:52 AM | Orchestrator | Monitor scripts in `scripts/` | Built, 28 tests pass (builder's report). Waiting for one Opus review, which starts when the load is under the limit. Record: `.claude/loops/monitor-scripts.md`. |
| 3:53 AM | all four | Questions go to me first | Done. All four answered. |
| 3:56 AM | all four | Answers to their questions | Sent. Waiting for: a list of inactive GitHub members and the Hemming statements to show (Eshopbox); Base: done (question 14). Darzi: done; `fix/nightly-exam` is an "Undo this revert" button, untested, not on main. |
| 3:57 AM | Orchestrator | Progress page for the three Darzi builds | Done. Page `~/Desktop/HTML View/darzi-loops-progress.html`, data `progress/data.json`. Rebuild after every report. |
| 3:58 AM | Orchestrator | Private GitHub repo and session summaries | Done. `prathambdevx/orchestrator`. Pratham chose PRIVATE, with all files (he first said public; I showed him that `state.md` names the Mokobara hole). Never make it public. Commit and push after each round of updates. The builder's scripts go in after their review. |
| 4:01 AM | Base | Hold: Mac over limits (load 36, pressure warn) | Sent. No new agents or shadow runs, at most 2 `bun test` processes. Release it when the load has been under 20 for 5 minutes. |
| 4:02 AM | Orchestrator | Live page, now http://127.0.0.1:4340/ | Done, asked by Pratham. Source `board/`. `python3 board/board.py` must run in the background; the page says "Stopped" when it does not. Review it together with the scripts. |
| 4:03 AM | Darzi | Hold: guard alert, load 41 for over 3 minutes | Sent. No new agents, at most 1 `bun test`; the developer list sign-off waits. Base confirmed its hold and was asked to put type checks and gates under the same lock (2 at once), then restart with at most 4 agents. |
| 4:07 AM | Orchestrator | `mac-guard.py` hook | Pratham said yes ("if u think this would be use ful then yes"). Building. Record: `.claude/loops/mac-guard-hook.md`. Install it in `~/.claude/settings.json` only after the review. |
| 4:08 AM | Orchestrator | Answer questions from the page | Done, first answer delivered to Darzi at 4:09 AM. Page: http://127.0.0.1:4340/ (`python3 board/board.py` in the background). His click or typed text goes into the session's own Ghostty terminal as his input. Log: `board/answers.jsonl`. After each answer, update the questions table. |
| 4:11 AM | Darzi, Base | Holds ended (load 10) | Sent. Darzi sent the Juhu text (question 3). Waiting for its full test rerun. |
| 4:11 AM | Orchestrator | Disk cleanup button | Done on the page; runs his `~/.local/bin/mac-cleanup`. Preview tested; a real clean is his click. |
| 4:14 AM | Darzi | Juhu reply: new rule from Pratham (see the decisions log) | Sent by him from the page. Waiting for: a new draft to show him (nothing is posted before that), and the procedure and brain update. When the draft comes, add it as a new question with the exact text. |
| 4:14 AM | Orchestrator | Reviews: page and monitor scripts; `mac-guard.py` | In progress, two Opus reviewers. |

## Heavy jobs

Queue: empty. No session is held. Both released at 4:11 AM: Darzi at most 3 agents and 2 tests, Base 4 agents (5 until #581's review ends) and 2 checks.

- Darzi: 1 builder (fix round 1 of the developer list, at most 3 test processes). Sends a line before and after each heavy job.
- Base: 4 builders (#578, #580, #581, #582) and 2 reviewers (#166, #369). Shadow runs of 5 to 10 minutes tonight, one at a time, perhaps with no warning.
- Orchestrator: 1 builder (monitor scripts).

## Guard

- Running copy: `/private/tmp/claude-501/s/342451996841/scratchpad/orchestrator-guard/guard.py`, first started about 3:48 AM. Durable copy: `scripts/guard.py`; switch to it after the script review.
- Run it with the Monitor tool, `timeout_ms` 1800000. It expires every 30 minutes: start it again each time.
- Baseline at 3:47 AM: load 13, free + inactive 4.2 GB, swap 7.6 of 9 GB, pressure normal.
