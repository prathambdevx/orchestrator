# Base

Updated 24/12/2026, about 4:00 AM IST, from the session's reports and GitHub issue titles. Questions: see `state.md` by number.

- **Current work (as of 3:50 AM):** 4 builders and 2 reviewers.

| Issue | What | Stage | Loop doc |
|---|---|---|---|
| #578 | The agent refuses to post in a channel it is in | build | `companyOS-base-wt-578/.claude/loops/fix-578-say-any-shared-channel.md` |
| #580 | Video frames unreadable to later runs | build | `companyOS-base-wt-580/.claude/loops/fix-580-video-frames-reopen.md` |
| #581 | A store's "ok" closes a ticket whose plan never ran | build | `companyOS-base-wt-581/.claude/loops/fix-581-answer-never-closes-unrun-plan.md` |
| #582 | Client catalogues go out of date | build | `companyOS-base-wt-582/.claude/loops/fix-582-catalogue-stays-current.md` |
| #166 | The catalogue counts real reads as writes | review | `companyOS-base-wt-166/.claude/loops/fix-166-keep-real-reads.md` |
| #369 | who-to-tag edits tell nobody | review | `companyOS-base-wt-369/.claude/loops/fix-369-380-score-and-people-list.md` |

- **Last result:** found the open data routes in Mokobara's backend (question 14). #577 is merged (`ce149224e`), not released.
- **Waits for Pratham:** only his AWS login (`devx-consultancy-admin`) for the Linux test run. No release until he decides (24/12). Questions 11, 12, 14, 15 and 16 are answered.
- **Loop docs:** paths above are under `~/Desktop/Repos/`; older ones are in `~/Desktop/Repos/companyOS-base/.claude/loops/`.
- **Risk:** these six docs sit inside worktrees, so removing a worktree deletes its doc. Base must copy each one to the main checkout first.
