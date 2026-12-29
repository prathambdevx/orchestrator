# A page message to the Orchestrator opens its window
## Now
Reviewed, fixed, live on the page server 29/12.
## Level
L2: new behaviour in board.py, windows.py and template.html. No secret, money or client area.
## Scenario matrix
| State | Expected | Test |
|---|---|---|
| Orchestrator window closed | opens by session id, waits until idle, sends once | test_orchestrator_opens_then_sends |
| Window already open | no open, sends | test_open_orchestrator_is_not_opened_again |
| Two sessions in the folder | refuses, opens nothing | test_two_orchestrators_open_nothing |
| Session id not known in the session manager | refuses with the reason, nothing sent | test_unknown_orchestrator_id_says_why |
| Page while closed | row stays, with the message box | test_closed_orchestrator_stays_on_the_page |
| Close from the page | still refused | test_a_name_outside_the_team_is_refused |
## Simulated e2e
- Tests: 49 pass. New tests failed on the old code first.
- Real resume, no text sent, forked copies of 2 finished sessions (34 MB; 28 MB with 540k tokens, 142 h old): status goes to idle in 0.6 s, no "Resume from summary" menu.
- Not covered: a real close and reopen of the live Orchestrator window. A fork may skip the menu; if so, the page's landing check reports "not delivered".
## Review (Opus, one round)
1. Harmful, rare: text could go to another session in the folder. Fixed in windows.boss_live, 2 tests.
2. Harmful if real: text typed into the resume menu. Not reproduced, see above.
3, 5. Minor: row vanished with two sessions of that name; id read twice. Fixed.
4. Minor: a session busy for all 90 s is refused; a second send works. Left.
