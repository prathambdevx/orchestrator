#!/usr/bin/env python3
"""Moves answered questions into the decisions log of state.md. Usage: close_question.py <number> [...]"""
import os, re, sys
import board

MARK = "\nAnswers I gave (my reading"


def answers():
    """Only answers that reached their session."""
    return [a for a in board.entries(board.LOG) if board.reached(a)]


def close(s, n, log):
    """state.md without question n, its answer added to the decisions log."""
    q = next((r for r in board.table(board.section(s, "Questions held for Pratham")) if r["#"] == str(n)), None)
    a = next((x for x in reversed(log) if q and x["id"] == str(n) and x["question"] == q["Question"]), None)
    if not a:
        raise ValueError(f"Question {n}: no open row with a matching answer")
    said = a["answer"].replace("\n", " ").replace("|", "\\|")
    if said.startswith("Yes, go ahead as recommended"):
        said += "\" to: \"" + q["Recommended"].replace("|", "\\|")
    name = q["Short name"].replace("|", "\\|")
    when = board.common.ist(a["at"]).replace(" IST", "").replace(" ", ", ", 1)
    row = f"| {when} | {name} (question {n}) | \"{said}\" | His answer on the page, sent to {a['to']} |\n"
    s = re.sub(rf"(?m)^\| {re.escape(str(n))} \| .*\n", "", s, count=1)
    if s.count(MARK) != 1:
        raise ValueError("state.md: the decisions log end was not found")
    return s.replace(MARK, row + MARK)


if __name__ == "__main__":
    p = os.path.join(board.ROOT, "state.md")
    with open(p, encoding="utf-8") as f:
        text = f.read()
    try:
        for number in sys.argv[1:]:
            text = close(text, number, answers())
    except ValueError as e:
        sys.exit(str(e))
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    print("closed", *sys.argv[1:])
