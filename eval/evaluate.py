"""Measure the pipeline on labelled documents: is it right, and does it know when it is not?

  python eval/evaluate.py test                    the rules reader on its own
  python eval/evaluate.py test --scans            the same, with every document printed, scanned and read back
  python eval/evaluate.py test --model            both readers, with the replies saved in eval/replies
  python eval/evaluate.py test --model --fresh    both readers, with your own model (needs LLM_API_KEY)
"""

from __future__ import annotations

import argparse
import contextlib
import io
import sys
from dataclasses import dataclass

from labelled import SETS, Case, about_the_replies, ask_again, cases

from changeorder import llm
from changeorder.fields import FIELDS, same
from changeorder.pipeline import REVIEW_BELOW, extract

NEEDED = ("project_name", "change_order_number", "date", "amount")  # a change order without these is not complete
STEPS = (0.0, 0.5, 0.75, 0.85, 0.9, 0.95, 1.01)  # the table of confidences has one line from each step to the next
THRESHOLDS = sorted({0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, REVIEW_BELOW})
ENOUGH = 20  # with fewer wrong answers than this the ranking is mostly luck


@dataclass
class Scored:
    """One field of one document."""

    document: str
    field: str
    right: bool
    confidence: float
    got: object
    want: object


@dataclass
class Outcome:
    """One document."""

    fields: list[Scored]
    problem: str | None  # contradiction that was planted in it
    alarmed: bool        # a check speaks for review, whatever the confidence is

    @property
    def wrong(self) -> int:
        return sum(not s.right for s in self.fields)

    @property
    def incomplete(self) -> bool:
        """It lacks a fact that every change order should have."""
        return any(s.want is None for s in self.fields if s.field in NEEDED)

    def flagged(self, threshold: float = REVIEW_BELOW) -> bool:
        return self.alarmed or any(s.confidence < threshold for s in self.fields)


def score(case: Case, counts: dict | None = None) -> Outcome:
    """Read one document and compare it with its labels. Other counts can take the place of confidence.json."""
    result = extract(case.doc, case.reply, counts)
    fields = []
    for name in FIELDS:
        entry, want = result.record[name], case.expected[name]
        fields.append(Scored(case.name, name, same(name, entry["value"], want), entry["confidence"], entry["value"], want))
    doubts = sum(s.confidence < REVIEW_BELOW for s in fields)  # each of these adds one reason, and any other reason comes from a check
    outcome = Outcome(fields, case.problem, alarmed=len(result.reasons) > doubts)
    assert outcome.flagged() == result.record["needs_review"]
    return outcome


def measure(which: str, with_model: bool = False, scanned: bool = False) -> list[Outcome]:
    """Every document of a set. With a model, those that have a reply."""
    return [score(case) for case in cases(which, with_model, scanned) if case.reply is not None or not with_model]


# The figures ----------------------------------------------------------------------

def share_right(scored: list[Scored]) -> float:
    return sum(s.right for s in scored) / len(scored)


def levels(scored: list[Scored]) -> list[tuple[float, float, int, float, float]]:
    """The fields sorted by confidence: from, to, how many there are, their average confidence and the share that is right."""
    table = []
    for low, high in zip(STEPS, STEPS[1:]):
        mine = [s for s in scored if low <= s.confidence < high]
        if mine:
            table.append((low, min(high, 1.0), len(mine), sum(s.confidence for s in mine) / len(mine), share_right(mine)))
    return table


def gap(scored: list[Scored]) -> float:
    """How far the confidence and the share that is right lie apart in that table, on average over all fields."""
    return sum(count * abs(said - was) for _, _, count, said, was in levels(scored)) / len(scored)


def brier(scored: list[Scored]) -> float:
    """The average squared distance of the confidence from 1 for a right answer and from 0 for a wrong one."""
    return sum((s.confidence - s.right) ** 2 for s in scored) / len(scored)


def ranking(scored: list[Scored]) -> float:
    """Area under the ROC curve: 0.5 is a coin toss, 1 is perfect."""
    good, bad = [s.confidence for s in scored if s.right], [s.confidence for s in scored if not s.right]
    return sum((g > b) + 0.5 * (g == b) for g in good for b in bad) / (len(good) * len(bad))


def caught(outcomes: list[Outcome], threshold: float) -> tuple[int, int, int]:
    """With every field under a threshold sent to a person: wrong fields caught, right fields flagged, documents sent."""
    low = [s for o in outcomes for s in o.fields if s.confidence < threshold]
    wrong = sum(not s.right for s in low)
    return wrong, len(low) - wrong, sum(o.flagged(threshold) for o in outcomes)


def passed(outcomes: list[Outcome]) -> tuple[int, int]:
    """How many documents pass without review, and how many of these are right in every field."""
    unseen = [o for o in outcomes if not o.flagged()]
    return len(unseen), sum(not o.wrong for o in unseen)


def noticed(outcomes: list[Outcome]) -> tuple[int, int]:
    """In how many documents a contradiction was planted, and how many of these are sent for more than a low confidence."""
    planted = [o for o in outcomes if o.problem]
    return len(planted), sum(o.alarmed for o in planted)


# What gets printed ----------------------------------------------------------------

def report(outcomes: list[Outcome]) -> None:
    scored = [s for o in outcomes for s in o.fields]
    print(f"{len(outcomes)} documents, {len(scored)} fields\n")
    show_fields(scored)
    show_confidence(scored)
    show_threshold(outcomes)
    show_documents(outcomes)


def show_fields(scored: list[Scored]) -> None:
    print(f"{'field':24}right")
    for field in FIELDS:
        mine = [s for s in scored if s.field == field]
        print(f"{field:24}{sum(s.right for s in mine):3} of {len(mine)}  {share_right(mine):4.0%}")
    print(f"{'all fields':24}{sum(s.right for s in scored):3} of {len(scored)}  {share_right(scored):4.1%}\n")


def show_confidence(scored: list[Scored]) -> None:
    """Is a field with a confidence of 0.9 right nine times out of ten?"""
    print(f"{'confidence':16}{'fields':>7}{'average':>10}{'right':>8}")
    for low, high, count, said, was in levels(scored):
        print(f"{low:.2f} to {high:.2f}    {count:>7}{said:>10.2f}{was:>8.2f}")
    print(f"average gap between confidence and share right   {gap(scored):.3f}")
    print(f"Brier score                                      {brier(scored):.3f}")
    wrong = sum(not s.right for s in scored)
    if wrong >= ENOUGH:
        print(f"chance that a right answer outranks a wrong one  {ranking(scored):.2f}  ({wrong} wrong answers)\n")
    else:
        print(f"too few wrong answers ({wrong}) to say how well the confidence tells right from wrong\n")


def show_threshold(outcomes: list[Outcome]) -> None:
    """What it costs and what it catches to send every field under a certain confidence to a person."""
    right = sum(s.right for o in outcomes for s in o.fields)
    wrong = sum(len(o.fields) for o in outcomes) - right
    print(f"{'review below':16}{'wrong fields caught':>20}{'right fields flagged':>22}{'documents sent':>16}")
    for threshold in THRESHOLDS:
        found, flagged, sent = caught(outcomes, threshold)
        print(f"{threshold:<16.2f}{f'{found} of {wrong}':>20}{f'{flagged} of {right}':>22}{f'{sent} of {len(outcomes)}':>16}{'  in use' if threshold == REVIEW_BELOW else ''}")


def show_documents(outcomes: list[Outcome]) -> None:
    """Which documents go to a person, and how far the others can be trusted."""
    groups = [
        ("a field came out wrong", [o for o in outcomes if o.wrong]),
        ("the document contradicts itself", [o for o in outcomes if o.problem]),
        ("read right, but a key fact is missing from the document", [o for o in outcomes if o.incomplete and not (o.wrong or o.problem)]),
        ("nothing wrong and nothing missing", [o for o in outcomes if not (o.wrong or o.problem or o.incomplete)]),
        ("all documents", outcomes),
    ]
    print(f"\n{'documents where':58}{'count':>5}{'sent to review':>16}")
    for title, mine in groups:
        print(f"{title:58}{len(mine):>5}{sum(o.flagged() for o in mine):>16}")
    (unseen, clean), (planted, alarmed) = passed(outcomes), noticed(outcomes)
    print(f"\n{unseen} of {len(outcomes)} documents pass without review, {clean} of them right in all nine fields")
    print(f"{alarmed} of {planted} documents with a planted contradiction are sent for a reason other than a low confidence")


def show_misses(outcomes: list[Outcome]) -> None:
    for s in (s for o in outcomes for s in o.fields if not s.right):
        print(f"{s.document} {s.field} ({s.confidence:.2f})\n    want {s.want!r}\n    got  {s.got!r}")


def main() -> None:
    options = _options()
    if options.fresh:
        ask_again(options.set)
    # A scan prints a note for every page, which only gets in the way here.
    with contextlib.redirect_stderr(io.StringIO()) if options.scans else contextlib.nullcontext():
        outcomes = measure(options.set, options.model, options.scans)
    if not outcomes and options.model:
        sys.exit(f"error: there are no saved replies for {options.set}. Add --fresh to ask your own model")
    if not outcomes:
        sys.exit(f"error: there are no documents in eval/{options.set}")
    if options.model:
        print(f"both readers, with {about_the_replies(options.set)}")
    else:
        print(f"the rules reader on its own{', reading scans' if options.scans else ''}")
    report(outcomes)
    if options.misses:
        print()
        show_misses(outcomes)


def _options() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("set", choices=SETS)
    parser.add_argument("--model", action="store_true", help="use the model as well as the rules")
    parser.add_argument("--fresh", action="store_true", help="put the documents to your own model first")
    parser.add_argument("--scans", action="store_true", help="print and scan every document first, which takes about ten minutes")
    parser.add_argument("--misses", action="store_true", help="list every field that came out wrong")
    options = parser.parse_args()
    if options.scans and options.model:
        parser.error("the saved replies are about the text and not about scans, so --scans goes without --model")
    if options.fresh and not (options.model and llm.is_configured()):
        parser.error("--fresh goes with --model and needs LLM_API_KEY")
    return options


if __name__ == "__main__":
    main()
