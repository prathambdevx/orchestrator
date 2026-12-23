#!/usr/bin/env python3
"""Moves answered questions into the decisions log of state.md. Usage: close_question.py <number> [...]"""
import json, os, re, sys, time
import board

p = os.path.join(board.ROOT, "state.md")
s = open(p, encoding="utf-8").read()
log = [json.loads(l) for l in open(board.LOG, encoding="utf-8") if l.strip()]
for n in sys.argv[1:]:
    q = next((r for r in board.table(board.section(s, "Questions held for Pratham")) if r["#"] == n), None)
    a = next((x for x in reversed(log) if q and x["question"] == q["Question"]), None)
    if not a:
        sys.exit(f"Question {n}: no open row with a matching answer")
    said = a["answer"].replace("\n", " ").replace("|", "\\|")
    if said.startswith("Yes, go ahead as recommended"):
        said += f"\" to: \"{q['Recommended']}"
    row = f"| {board.common.ist(a['at']).replace(' IST', '').replace(' ', ', ', 1)} | {q['Short name']} (question {n}) | \"{said}\" | His answer on the page, sent to {a['to']} |\n"
    s = re.sub(rf"(?m)^\| {re.escape(n)} \| .*\n", "", s, count=1)
    mark = "\nAnswers I gave (my reading"
    assert s.count(mark) == 1
    s = s.replace(mark, row + mark)
    print("closed", n, q["Short name"])
open(p, "w", encoding="utf-8").write(s)
