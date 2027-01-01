# Orchestrator: a local setup for running many Claude Code sessions

One Claude Code session (the Orchestrator) that writes no code. It sends each task to the session that owns it, watches CPU, RAM and the test queue, and tracks what every session is doing. Each session runs its own builder and reviewer subagents. Everything they need to continue lives in files, not in the model's context window, so a compact or restart loses nothing.

This is my working repo, so `state.md`, `history.md` and `sessions/` are live notes, not polished docs.

## How it fits together

```mermaid
flowchart LR
  P["You<br/>design and<br/>plan files"] --> O["Orchestrator<br/>routes, tracks<br/>writes no code"]
  O --- G["Guard: CPU, RAM,<br/>test queue, 3 jobs at once<br/>Mac + temporary AWS box"]
  O --- M[("Memory in files<br/>loop docs, handoffs<br/>survives a compact")]
  O <-->|"handoff / report back<br/>(sessions also talk<br/>to each other)"| S1["Session<br/>BSC and Enigma"]
  O <--> S2["Session<br/>Darzi"]
  O <--> S3["Session<br/>company OS base"]
  O <--> S4["Session<br/>clients and helpers"]
  S1 --> B1["Builder subagents<br/>parallel,<br/>own worktrees"] --> C1["Proof: tests +<br/>simulated end<br/>to end run"] --> R1["Reviewer subagents<br/>Opus, security,<br/>fresh sign-off"]
  S2 --> B2["Builder subagents<br/>parallel,<br/>own worktrees"] --> C2["Proof: tests +<br/>simulated end<br/>to end run"] --> R2["Reviewer subagents<br/>Opus, security,<br/>fresh sign-off"]
  S3 --> B3["Builder subagents<br/>parallel,<br/>own worktrees"] --> C3["Proof: tests +<br/>simulated end<br/>to end run"] --> R3["Reviewer subagents<br/>Opus, security,<br/>fresh sign-off"]
  S4 --> B4["Builder subagents<br/>parallel,<br/>own worktrees"] --> C4["Proof: tests +<br/>simulated end<br/>to end run"] --> R4["Reviewer subagents<br/>Opus, security,<br/>fresh sign-off"]
  R1 --> F["Owner merges<br/>after a yes<br/>GitHub issue and<br/>linked PR"]
  R2 --> F
  R3 --> F
  R4 --> F
  F --> W["Work diary<br/>indexed log of<br/>tickets, threads, PRs"]
  classDef orch fill:#dbeafe,stroke:#2563eb,color:#0f172a
  classDef ses fill:#dcfce7,stroke:#16a34a,color:#0f172a
  classDef build fill:#ffedd5,stroke:#ea580c,color:#0f172a
  classDef proof fill:#fef9c3,stroke:#ca8a04,color:#0f172a
  classDef rev fill:#fce7f3,stroke:#db2777,color:#0f172a
  classDef mem fill:#ede9fe,stroke:#7c3aed,color:#0f172a
  classDef gh fill:#f1f5f9,stroke:#475569,color:#0f172a
  class O,G orch
  class S1,S2,S3,S4 ses
  class B1,B2,B3,B4 build
  class C1,C2,C3,C4 proof
  class R1,R2,R3,R4 rev
  class M mem
  class F,W gh
```

## What is in here

| Path | What it is |
|---|---|
| `CLAUDE.md` | The Orchestrator's instructions: routing rules, the Mac guard, the questions it may answer itself, what it must never do |
| `skills/build-loop-v2/SKILL.md` | Build loop v2: a scenario matrix, failing-then-passing tests and a simulated end to end run before any review, then one Opus review |
| `scripts/` | Small monitor and routing scripts: Mac load and memory guard, session usage, leftovers, worktrees, hooks check, loop stall check |
| `board/` | The page where questions that need a person's yes are collected |
| `remote-test/` | A test queue that can also run heavy test commands on a temporary cloud machine |
| `state.md`, `history.md`, `sessions/` | The Orchestrator's own log: routing, decisions, one summary per session |

## Ideas worth copying

- **Files as memory.** Each build has a loop doc (goal, scenario matrix, rounds, reviews, simulated runs). A handoff is one line plus a file path.
- **One owner per product.** Sessions talk to each other directly and report back in one line. The Orchestrator opens a closed session when work belongs to it.
- **Prove before review.** Tests that fail on the old code and pass on the new, plus a simulated end to end run with the outside systems faked, old and new side by side.
- **A test queue.** Heavy jobs wait for a slot, so 20 or more agents do not flatten the machine.
- **Every task is a GitHub issue,** and every PR links its issue.
