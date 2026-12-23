"""Review wrong-answer reports from Ask Your Data.

    python3 review_feedback.py            # list open reports
    python3 review_feedback.py --show 3   # print a draft eval question for report 3
    python3 review_feedback.py --done 3   # mark report 3 done

It never edits llm_eval.py. The draft has kind and gold left as TODO on purpose: a person writes
the correct SQL and removes any private data first, because the repo is public. A pasted draft
that still says TODO fails the eval loudly instead of passing quietly.
"""
import argparse
import json
import sys

import feedback
from check_eval_gate import expected_ids


def next_new_id():
    """The next free N id in llm_eval.py, read without importing it."""
    numbers = [int(i[1:]) for i in expected_ids("llm_eval") if i.startswith("N") and i[1:].isdigit()]
    return f"N{max(numbers, default=0) + 1:02d}"


def draft(r):
    """A ready-to-fill QUESTIONS entry for llm_eval.py, with what the person must do first."""
    sql = " ".join((r["sql"] or "(no SQL)").split())
    note = f": {r['note']}" if r["note"] else ""
    return "\n".join([
        f"# From wrong-answer report #{r['id']} (version {r['version']}, {r['created_at'][:10]}).",
        "# BEFORE adding this to QUESTIONS in llm_eval.py - the repo is public:",
        "#   1. Remove client names, people's names and anything else private from the question.",
        "#   2. Write the correct SQL by hand as gold, and check it: python3 llm_eval.py --gold --only " + next_new_id(),
        "#   3. Set kind: number, top, table, list or refuse.",
        "#   4. Run python3 llm_eval.py --runs 3, then: python3 review_feedback.py --done " + str(r["id"]),
        f"# The SQL the app ran (reported wrong): {sql}",
        f'    {{"id": {json.dumps(next_new_id())}, "kind": "TODO", '
        f'"question": {json.dumps(r["question"], ensure_ascii=False)},',
        '     "gold": "TODO: write the correct SQL by hand",',
        f'     "tests": {json.dumps("From user report #" + str(r["id"]) + note, ensure_ascii=False)}}},',
    ])


def main(argv=None):
    p = argparse.ArgumentParser(description="Review wrong-answer reports from Ask Your Data.")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--show", type=int, metavar="ID", help="print a draft eval question for this report")
    g.add_argument("--done", type=int, metavar="ID", help="mark this report done")
    args = p.parse_args(argv)

    if args.show is not None:
        r = feedback.get(args.show)
        if not r:
            print(f"No report #{args.show}")
            return 1
        print(draft(r))
        return 0
    if args.done is not None:
        if feedback.mark_done(args.done):
            print(f"Report #{args.done} marked done.")
            return 0
        print(f"No open report #{args.done}")
        return 1

    reports = feedback.open_reports()
    if not reports:
        print("No open reports.")
        return 0
    for r in reports:
        print(f"#{r['id']}  {r['created_at'][:16]}  v{r['version']}  {r['question']}")
        if r["note"]:
            print(f"     Note: {r['note']}")
        print(f"     SQL:  {' '.join((r['sql'] or '').split())}")
    print(f"\n{len(reports)} open. Next: python3 review_feedback.py --show <id>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
