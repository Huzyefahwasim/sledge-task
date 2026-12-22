"""Nothing found: was the field never mentioned, or was something missed?"""

import pytest

from changeorder import rules
from changeorder.confidence import Choice, doubt
from changeorder.evidence import Reading
from changeorder.layout import from_text

BARE = """\
CHANGE ORDER
Project: Harlow Creek Pump Station
Change Order No.: 4
Description: Replace the cracked discharge header with ductile iron pipe.
Amount: $12,650.00
"""


def evidence(text: str, name: str) -> str:
    return rules.read(from_text(text)).fields[name].evidence


@pytest.mark.parametrize("name", ["contract_number", "date", "requested_by", "schedule_impact_days", "approval_status"])
def test_a_form_that_never_speaks_of_a_field(name):
    assert evidence(BARE, name) == "absent"


@pytest.mark.parametrize("name, line", [
    ("contract_number", "See the contract number on the cover sheet."),
    ("date", "The contract was signed on March 3, 2024."),
    ("requested_by", "This was requested during the walk through."),
    ("schedule_impact_days", "The schedule will be looked at next week."),
    ("approval_status", "Two copies have to be signed."),
])
def test_a_word_about_a_field_without_a_value(name, line):
    assert evidence(BARE + line + "\n", name) in ("unread", "open")


@pytest.mark.parametrize("line", ["Send receipts with the next pay request.", "Expenditures requested: $12,650.00", "Days requested: 6"])
def test_other_requests_are_not_about_the_change(line):
    assert evidence(BARE + line + "\n", "requested_by") == "absent"


def test_a_missing_project_name_always_counts_as_missed():
    assert evidence(BARE.replace("Project: Harlow Creek Pump Station\n", ""), "project_name") == "unread"


@pytest.mark.parametrize("choice, reading, said", [
    (Choice(None, 0.5, "absent", "none"), Reading(), "the document does not mention it"),
    (Choice(1200, 0.5, "contested", "rules"), Reading(1200.0, "contested", rivals=[1500.0, 90.0, 7.0]), "it could also be 1500 or 90"),
    (Choice("New roof", 0.5, "contested", "rules"), None, "another part of the document would fit as well"),
    (Choice(None, 0.6, "wording", "none"), Reading("Dana Whitlock", "wording"), "Dana Whitlock was found, but a value found this way is wrong more often than right, so none is given"),
])
def test_a_person_is_told_why_an_answer_is_uncertain(choice, reading, said):
    name = "description" if choice.value == "New roof" else "amount"
    assert doubt(name, choice, reading or Reading("New roof", "contested", rivals=["New roof and gutters"])) == said
