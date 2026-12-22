"""Count how often each kind of answer is right and write the counts to confidence.json.

Only the documents in eval/calibration are used. The readers were tuned on eval/dev and
eval/validation, so the counts come close to how they do on change orders they have not
seen. Not entirely: a handful of these documents were looked at while the checks were
being written. That is why the figures in the README come from eval/test.

The script then deals the documents into five parts and scores each part with the counts
of the other four, which shows what the confidence is worth and where to set the review
threshold.

  python eval/calibrate.py          count again, with the model replies saved in eval/replies
  python eval/calibrate.py --fresh  put the documents to your own model first (needs LLM_API_KEY)
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterable
from dataclasses import replace

from evaluate import Outcome, score, show_confidence, show_threshold
from labelled import Case, about_the_replies, ask_again, cases, who_replied

from changeorder import confidence, llm, rules
from changeorder.fields import FIELDS, same
from changeorder.proof import check_answers

PARTS = 5


def tally(case: Case) -> dict:
    """What one document adds to the counts: right and seen, by path, bucket, source and field."""
    table: dict = {}
    facts = rules.read(case.doc)
    answers = check_answers(case.reply, case.doc) if case.reply else {}
    for name in FIELDS:
        reading = facts.fields[name]
        for path, answer in (("rules", None), ("model", answers.get(name))):
            if path == "model" and answer is None:
                continue
            group = confidence.bucket(name, reading, answer)
            for source, value in confidence.options(name, reading, answer, group):
                counts = table.setdefault(path, {}).setdefault(group, {}).setdefault(source, {})
                counts[name] = [int(same(name, value, case.expected[name])), 1]
    return table


def add_up(tables: Iterable[dict]) -> dict:
    total: dict = {}
    for table in tables:
        for path, group, source, name, pair in _entries(table):
            counts = total.setdefault(path, {}).setdefault(group, {}).setdefault(source, {})
            counts[name] = [a + b for a, b in zip(counts.get(name, (0, 0)), pair)]
    return total


def _entries(table: dict):
    for path, groups in table.items():
        for group, sources in groups.items():
            for source, fields in sources.items():
                for name, pair in fields.items():
                    yield path, group, source, name, pair


def show_counts(table: dict) -> None:
    for path, title in (("rules", "the rules reader alone"), ("model", f"both readers, with {about_the_replies('calibration')}")):
        print(f"\n{title}")
        for group, sources in sorted(table.get(path, {}).items()):
            for source, fields in sorted(sources.items()):
                right, seen = sum(pair[0] for pair in fields.values()), sum(pair[1] for pair in fields.values())
                print(f"  {group:26}{'null' if source == 'none' else source:7}right {right:3} of {seen:3}  {right / seen:4.0%}")
        few, pairs = seldom_seen(table.get(path, {}))
        print(f"  {few} of {pairs} pairs of bucket and field came up fewer than {confidence.POOLED} times and lean on the other fields in the bucket")


def seldom_seen(groups: dict) -> tuple[int, int]:
    """How many pairs of bucket and field rest on a few examples only, and how many pairs there are."""
    seen = [pair[1] for sources in groups.values() for pair in sources["none"].values()]  # null is an option every time
    return sum(times < confidence.POOLED for times in seen), len(seen)


def with_counts_of_the_others(asked: list[Case], tables: list[dict], with_model: bool) -> list[Outcome]:
    """Every document scored with the counts of the parts it does not belong to. With a model, those that have a reply.

    Leaving out one document at a time would make a wrong answer look surer than a right
    one of the same kind, because it is the wrong one that is missing from its counts.
    """
    others = [add_up(table for i, table in enumerate(tables) if i % PARTS != part) for part in range(PARTS)]
    return [score(case if with_model else replace(case, reply=None), others[i % PARTS])
            for i, case in enumerate(asked) if case.reply is not None or not with_model]


def show_what_it_is_worth(asked: list[Case], tables: list[dict]) -> None:
    for title, with_model in (("the rules reader alone", False), ("both readers", True)):
        outcomes = with_counts_of_the_others(asked, tables, with_model)
        if outcomes:
            print(f"\n{title}, every fifth of the documents scored with the counts of the other four\n")
            show_confidence([s for o in outcomes for s in o.fields])
            show_threshold(outcomes)


def count() -> tuple[list[Case], list[dict], dict]:
    asked = list(cases("calibration", with_model=True))
    tables = [tally(case) for case in asked]
    return asked, tables, {"replies": who_replied("calibration")} | add_up(tables)


def save(table: dict) -> None:
    text = json.dumps(table, indent=1, sort_keys=True)
    text = re.sub(r"\[\s+(\d+),\s+(\d+)\s+\]", r"[\1, \2]", text) + "\n"  # every pair on one line
    confidence.TABLE.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--fresh", action="store_true", help="put the documents to your own model first")
    if parser.parse_args().fresh:
        if not llm.is_configured():
            parser.error("--fresh needs LLM_API_KEY")
        ask_again("calibration")
    asked, tables, table = count()
    save(table)
    show_counts(table)
    show_what_it_is_worth(asked, tables)
    print("\nThe counts are in changeorder/confidence.json now. Run make samples as well, so that outputs/ gets the new confidences.")


if __name__ == "__main__":
    main()
