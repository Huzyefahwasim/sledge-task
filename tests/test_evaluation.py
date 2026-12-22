"""The scripts behind the figures in the README."""

from __future__ import annotations

import json

import calibrate
import evaluate
import pypdfium2 as pdfium
import pytest
from calibrate import add_up, tally
from conftest import FORM, ROOT, good_reply
from evaluate import Outcome, Scored, brier, caught, gap, levels, measure, noticed, passed, ranking, score, share_right
from labelled import Case, about_the_replies, who_replied
from scanned import scan

from changeorder import confidence, llm
from changeorder.confidence import counted_with
from changeorder.fields import FIELDS
from changeorder.layout import from_text

EXPECTED = {
    "project_name": "Harlow Creek Pump Station", "contract_number": "HC-2023-17", "change_order_number": "4", "date": "2025-03-12", "requested_by": "Dana Whitlock",
    "description": "Replace the cast iron discharge header with ductile iron because the existing header is cracked at two flanges.",
    "amount": 12650, "schedule_impact_days": 14, "approval_status": "pending",
}


def case(reply=None, **changes) -> Case:
    return Case("form", from_text(FORM), EXPECTED | changes, None, reply)


def scored(right: bool, confidence: float, field: str = "amount", want: object = 1) -> Scored:
    return Scored("x", field, right, confidence, 1, want)


def document(problem: str | None = None, alarmed: bool = False, **fields: tuple[bool, float]) -> Outcome:
    """Nine right fields with a confidence of 0.96, except for those that are given as (right, confidence)."""
    return Outcome([scored(*fields.get(name, (True, 0.96)), field=name) for name in FIELDS], problem, alarmed)


# The figures in the tests below are worked out by hand from these five fields and six documents.
FIVE = [scored(True, 0.96), scored(True, 0.96), scored(True, 0.8), scored(False, 0.8), scored(False, 0.6)]
SIX = [
    document(),                                         # passes, and all of it is right
    document(amount=(False, 0.96)),                     # passes with a wrong amount
    document(date=(False, 0.6)),                        # sent because of the date
    document("the sums disagree", alarmed=True),        # sent by a check
    document("the dates disagree"),                     # passes, although it contradicts itself
    document("the days disagree", amount=(True, 0.6)),  # sent, but only for a low confidence
]


def test_a_document_is_scored_field_by_field():
    outcome = score(case())
    assert [s.field for s in outcome.fields] == [*FIELDS]
    assert outcome.wrong == 0 and not outcome.incomplete
    assert score(case(amount=99)).wrong == 1
    assert score(case(date=None)).incomplete


def test_the_threshold_sends_a_document_when_one_field_is_under_it():
    outcome = Outcome([scored(True, 0.95), scored(True, 0.8)], None, alarmed=False)
    assert (outcome.flagged(0.75), outcome.flagged(0.85)) == (False, True)
    assert Outcome([scored(True, 0.95)], None, alarmed=True).flagged(0.0)


def test_a_low_confidence_alone_is_no_alarm():
    """Without counts every confidence is 0.5. Only the second form also contradicts itself."""
    sums_disagree = Case("form", from_text(FORM.replace("$1,281,050.00", "$1,300,000.00")), EXPECTED, None, None)
    assert [(o.flagged(), o.alarmed) for o in (score(case(), {}), score(sums_disagree, {}))] == [(True, False), (True, True)]


def test_the_share_that_is_right():
    assert share_right(FIVE) == 3 / 5


def test_the_table_of_confidences():
    lines = [tuple(round(figure, 6) for figure in line) for line in levels(FIVE)]
    assert lines == [(0.5, 0.75, 1, 0.6, 0.0), (0.75, 0.85, 2, 0.8, 0.5), (0.95, 1.0, 2, 0.96, 1.0)]
    assert [levels([scored(True, c)])[0][0] for c in (0.0, 0.74, 0.75, 1.0)] == [0.0, 0.5, 0.75, 0.95]


def test_the_gap():
    """0.6 against 0 for one field, 0.8 against 0.5 for two and 0.96 against 1 for two: (0.6 + 2 * 0.3 + 2 * 0.04) / 5"""
    assert gap(FIVE) == pytest.approx(1.28 / 5)


def test_the_brier_score():
    """The right answers miss 1 by 0.04, 0.04 and 0.2, and the wrong ones miss 0 by 0.8 and 0.6."""
    assert brier(FIVE) == pytest.approx((0.0016 + 0.0016 + 0.04 + 0.64 + 0.36) / 5)


def test_ranking():
    """Three right and two wrong answers make six pairs. The right one is ahead in five of them, and 0.8 against 0.8 is a draw."""
    assert ranking(FIVE) == pytest.approx(5.5 / 6)
    assert ranking([scored(True, 0.9), scored(True, 0.8), scored(False, 0.3)]) == 1
    assert ranking([scored(True, 0.5), scored(False, 0.5)]) == 0.5
    assert ranking([scored(True, 0.2), scored(False, 0.7)]) == 0


def test_what_a_threshold_catches():
    """Wrong fields caught, right fields flagged and documents sent."""
    assert caught(SIX, 0.5) == (0, 0, 1)      # only the check speaks
    assert caught(SIX, 0.75) == (1, 1, 3)     # the date and the amount with 0.6
    assert caught(SIX, 0.97) == (2, 52, 6)    # everything there is


def test_how_many_documents_pass_and_how_many_contradictions_are_noticed():
    assert passed(SIX) == (3, 2)
    assert noticed(SIX) == (3, 1)


def test_the_report_prints_these_figures(capsys):
    """54 fields, 52 right. 52 have 0.96 and one of them is wrong, two have 0.6 and one of them is wrong."""
    evaluate.report(SIX)
    said = [" ".join(line.split()) for line in capsys.readouterr().out.splitlines()]
    for line in (
        "6 documents, 54 fields",
        "project_name 6 of 6 100%",
        "amount 5 of 6 83%",
        "all fields 52 of 54 96.3%",
        "0.50 to 0.75 2 0.60 0.50",
        "0.95 to 1.00 52 0.96 0.98",
        "average gap between confidence and share right 0.024",  # (2 * 0.1 + 52 * 0.96 to 51) / 54 = (0.2 + 1.08) / 54
        "Brier score 0.028",                                    # (51 * 0.0016 + 0.9216 + 0.16 + 0.36) / 54
        "0.75 1 of 2 1 of 52 3 of 6 in use",
        "a field came out wrong 2 1",
        "the document contradicts itself 3 2",
        "nothing wrong and nothing missing 1 0",
        "all documents 6 3",
        "3 of 6 documents pass without review, 2 of them right in all nine fields",
        "1 of 3 documents with a planted contradiction are sent for a reason other than a low confidence",
    ):
        assert line in said


def test_the_ranking_is_printed_once_there_are_enough_wrong_answers(capsys):
    evaluate.show_confidence([scored(True, 0.9), *[scored(False, 0.6)] * 19])
    evaluate.show_confidence([scored(True, 0.9), *[scored(False, 0.6)] * 20])
    few, enough = [part for part in capsys.readouterr().out.split("confidence      ") if part]
    assert "too few wrong answers (19)" in few
    assert "outranks a wrong one  1.00  (20 wrong answers)" in enough


def test_the_counts_of_two_documents_add_up():
    one, other = tally(case(good_reply())), tally(case(good_reply(), amount=99))
    assert one["model"]["both agree"]["both"]["amount"] == [1, 1]
    both = add_up([one, other])
    assert both["model"]["both agree"]["both"]["amount"] == [1, 2]
    assert both["rules"].keys() == one["rules"].keys()
    assert one["model"]["both agree"]["both"]["amount"] == [1, 1]  # adding up leaves the parts alone


def test_every_document_is_scored_with_the_counts_of_the_others(monkeypatch):
    """The first of three amounts is right. Without its own part that leaves 0 of 2, without another part 1 of 2."""
    tables = [{"rules": {"label": {"rules": {"amount": [right, 1]}}}} for right in (1, 0, 0)]
    monkeypatch.setattr(calibrate, "score", lambda case, counts: counts["rules"]["label"]["rules"]["amount"])
    assert calibrate.with_counts_of_the_others([case()] * 3, tables, with_model=False) == [[0, 2], [1, 2], [1, 2]]
    asked = [case(good_reply()), case(), case(good_reply())]  # nobody answered for the second
    assert calibrate.with_counts_of_the_others(asked, tables, with_model=True) == [[0, 2], [1, 2]]


def test_the_counts_are_shown_with_the_replies_behind_them(capsys):
    calibrate.show_counts({"model": {"both agree": {"both": {"amount": [9, 9], "date": [39, 41]}, "none": {"amount": [0, 9], "date": [2, 41]}}}})
    said = " ".join(capsys.readouterr().out.split())
    assert f"both readers, with replies saved on {who_replied('calibration')['asked']}" in said
    assert "both agree both right 48 of 50 96% both agree null right 2 of 50 4%" in said
    assert "1 of 2 pairs of bucket and field came up fewer than 10 times" in said


def test_saving_the_counts_again_changes_nothing(monkeypatch, tmp_path):
    committed = confidence.TABLE.read_bytes()
    monkeypatch.setattr(confidence, "TABLE", tmp_path / "confidence.json")
    calibrate.save(json.loads(committed))
    assert confidence.TABLE.read_bytes() == committed


def test_a_model_that_was_asked_again_is_named(monkeypatch):
    monkeypatch.setattr("labelled.who_replied", lambda which: {"model": "my-model", "prompt": llm.prompt_version(), "asked": "2026-12-24"})
    assert about_the_replies("calibration") == "replies of my-model saved on 2026-12-24"


def test_old_replies_are_marked_as_old(monkeypatch):
    assert "changed since" not in about_the_replies("calibration")
    monkeypatch.setattr(llm, "prompt_version", lambda: "another one")
    assert "changed since" in about_the_replies("calibration")


@pytest.mark.parametrize("which", ["calibration", "test"])
def test_the_saved_replies_belong_to_these_documents_and_this_prompt(which):
    """Fails when the instructions or the field rules have changed and nobody asked the model again."""
    names = [sorted(path.name for path in folder.glob("*.json")) for folder in (ROOT / "eval" / which, ROOT / "eval" / "replies" / which)]
    assert names[0] == names[1]
    assert who_replied(which)["prompt"] == llm.prompt_version()


def test_the_table_was_counted_from_the_saved_replies():
    assert counted_with() == who_replied("calibration")


def test_with_a_model_only_documents_with_a_reply_count(monkeypatch, tmp_path):
    import labelled
    reply = ROOT / "eval" / "replies" / "calibration" / "g01.json"
    (tmp_path / "calibration").mkdir()
    (tmp_path / "calibration" / "g01.json").write_bytes(reply.read_bytes())
    monkeypatch.setattr(labelled, "REPLIES", tmp_path)
    assert {s.document for o in measure("calibration", with_model=True) for s in o.fields} == {"g01"}


def test_a_scan_is_the_same_every_time_and_keeps_the_pages():
    long = FORM + "\nA line of text.\n" * 60
    assert scan(FORM, "one") == scan(FORM, "one") != scan(FORM, "two")
    assert pdfium.PdfDocument(scan(FORM, "one")).get_metadata_dict(skip_empty=True) == {}  # a date would change every second
    assert [len(pdfium.PdfDocument(scan(text, "one"))) for text in (FORM, FORM + "\f" + FORM, long)] == [1, 2, 3]
