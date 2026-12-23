"""Confidence comes from counts, and the counts decide which answer is reported."""

from __future__ import annotations

import json

import pytest
from conftest import FORM

from changeorder import confidence
from changeorder.confidence import choose, clash
from changeorder.evidence import Reading
from changeorder.fields import FIELDS
from changeorder.layout import from_text
from changeorder.pipeline import REVIEW_BELOW, extract
from changeorder.proof import Answer


@pytest.fixture
def counts(monkeypatch):
    """Lets a test put its own counts in place of the measured ones."""
    def use(table: dict) -> None:
        monkeypatch.setattr(confidence, "_counts", lambda: table)
    return use


LABEL = Reading(1200.0, "label")


def test_without_any_counts_nothing_is_certain(counts):
    counts({})
    result = extract(from_text(FORM))
    assert {entry["confidence"] for name, entry in result.record.items() if name != "needs_review"} == {0.5}
    assert result.record["needs_review"] is True


def test_confidence_is_the_share_that_was_right(counts):
    counts({"rules": {"label": {"rules": {"amount": [180, 200]}, "none": {"amount": [0, 200]}}}})
    assert choose("amount", LABEL, None).confidence == 0.9


def test_a_field_with_few_examples_leans_on_the_others(counts):
    counts({"rules": {"label": {"rules": {"amount": [1, 1], "date": [60, 100]}, "none": {"amount": [0, 1]}}}})
    assert 0.6 < choose("amount", LABEL, None).confidence < 0.7


def test_nothing_is_ever_certain(counts):
    counts({"rules": {"label": {"rules": {"amount": [10000, 10000]}}}})
    assert choose("amount", LABEL, None).confidence == confidence.CERTAIN


def test_null_is_reported_when_it_has_the_better_record(counts):
    counts({"rules": {"contested": {"rules": {"amount": [5, 50]}, "none": {"amount": [40, 50]}}}})
    choice = choose("amount", Reading(1200.0, "contested"), None)
    assert (choice.value, choice.source) == (None, "none")


def test_the_reader_with_the_better_record_wins_a_disagreement(counts):
    model = Answer(1500.0, "Total $1,500.00", True)
    counts({"model": {"readers differ": {"model": {"amount": [45, 50]}, "rules": {"amount": [5, 50]}}}})
    assert choose("amount", LABEL, model).value == 1500.0
    counts({"model": {"readers differ": {"model": {"amount": [5, 50]}, "rules": {"amount": [45, 50]}}}})
    assert choose("amount", LABEL, model).value == 1200.0


def test_an_answer_without_proof_is_never_reported(counts):
    counts({"model": {"model alone, no proof": {"model": {"amount": [50, 50]}, "none": {"amount": [0, 50]}}}})
    assert choose("amount", Reading(), Answer(1500.0, "no such line", False)).value is None


def test_an_answer_from_a_line_that_does_not_plainly_say_it_has_a_count_of_its_own(counts):
    counts({"model": {"model alone, weak proof": {"model": {"amount": [45, 50]}, "none": {"amount": [5, 50]}}, "model alone": {"model": {"amount": [50, 50]}}}})
    choice = choose("amount", Reading(), Answer(1500.0, "NET ADD = 1,500.00", False, quoted=True))
    assert (choice.value, choice.confidence, choice.source) == (1500.0, 0.9, "model")


@pytest.mark.parametrize("name, value, said", [
    ("amount", 1500.0, "only the model finds 1500 as amount"), ("date", "2025-04-02", "only the model finds 2025-04-02 as date"),
    ("approval_status", "approved", "only the model finds that this change order is approved"), ("project_name", "Harlow Creek Pump Station", None),
])
def test_a_price_a_date_or_a_status_that_only_the_model_finds_is_worth_a_look(name, value, said):
    assert clash(name, Reading(), Answer(value, "a line that proves it", True)) == said


def test_agreement_on_a_value_that_the_quote_does_not_show_is_worth_a_look():
    assert clash("amount", LABEL, Answer(1200.0, "Total: $1,200.00", True)) is None
    assert clash("amount", LABEL, Answer(1200.0, "Bid bond", False)) == "both readers give 1200 as amount, but the words that the model quotes do not show it: Bid bond"


def test_the_committed_counts_match_the_labelled_documents():
    """Fails when a reader or a label has changed and nobody ran make calibrate."""
    from calibrate import count
    assert json.loads(confidence.TABLE.read_text(encoding="utf-8")) == count()[-1]


def test_low_confidence_asks_for_a_review(counts):
    found, empty = ("confirmed", "label", "wording", "worked out", "contested"), ("blank", "open", "unread", "absent")
    good = {"rules": {name: [99, 100] for name in FIELDS}, "none": {name: [1, 100] for name in FIELDS}}
    nothing = {"none": {name: [99, 100] for name in FIELDS}}
    counts({"rules": dict.fromkeys(found, good) | dict.fromkeys(empty, nothing)})
    assert extract(from_text(FORM)).record["needs_review"] is False
    poor = {"rules": good["rules"] | {"amount": [50, 100]}, "none": good["none"]}
    counts({"rules": dict.fromkeys(found, poor) | dict.fromkeys(empty, nothing)})
    result = extract(from_text(FORM))
    assert result.record["amount"]["confidence"] < REVIEW_BELOW
    assert result.record["needs_review"] is True
    assert result.reasons[0].startswith("amount is uncertain")
