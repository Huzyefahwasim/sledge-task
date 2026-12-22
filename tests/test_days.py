"""The time: how many days the change adds or gives back, and which other days are none of its business."""

from __future__ import annotations

import pytest

from changeorder import rules
from changeorder.layout import from_text

TOP = """\
CHANGE ORDER

Project: Mill Street Garage
Contract No.: MS-1187
Change Order No.: 5
Date: June 3, 2025
Description: Replace the two rusted roof drains.
Amount of this change order: $8,600.00

"""


def read(lines: str):
    return rules.read(from_text(f"{TOP}{lines}\n"))


def days(lines: str) -> int | None:
    return read(lines).fields["schedule_impact_days"].value


# Forms --------------------------------------------------------------------------

@pytest.mark.parametrize("line, change", [
    ("The Contract Time will be [ ] increased [X] decreased by (10) calendar days.", -10),
    ("The Contract Time will be [X] increased [ ] decreased by (10) calendar days.", 10),
    ("The Contract Time will be [ ] increased [ ] decreased [X] unchanged by ____ calendar days.", 0),
    ("The Contract Time will be (increased) (decreased) (unchanged) by ten (10) days.", 10),
    ("17 days are granted.", 17),
    ("17 calendar days are hereby granted for this work.", 17),
    ("17 days have been added to the contract time.", 17),
    ("Delay Days: 3", 3),
    ("Days added by this change order: 5", 5),
    ("Time added by this change order   5", 5),
    ("Contract time: 5 days", 5),
])
def test_wordings_of_the_change(line, change):
    assert days(line) == change


@pytest.mark.parametrize("line", ["Time Extension Change Order 4", "TIME EXTENSION CHANGE ORDER   4", "Time Ext. #:   3", "Days added:          Warranty: 365 days"])
def test_a_number_that_belongs_to_something_else(line):
    assert days(line) is None


@pytest.mark.parametrize("line, change", [
    ("Time added: 3 weeks", 21),
    ("The contract time is extended by two weeks.", 14),
    ("Adds another week to the schedule.", 7),
    ("The drains need an extra day.", 1),
    ("Change           Amount        Weeks\nRoof drains      $8,600.00         2", 14),
])
def test_weeks_and_days_in_words(line, change):
    assert days(line) == change


@pytest.mark.parametrize("line, change", [
    ("Days added: -3", -3), ("Days added: (3)", -3), ("Days added   - 3", -3), ("Change in contract time: \u2212 3 days", -3), ("Days added: 3-", -3), ("Days added ........ -3", -3),
    ("Days added - 3", 3), ("Days added ........ 3", 3), ("DAYS ADDED.... 0003", 3), ("Change in time   +3", 3), ("Time extension of (3) days", 3),
])
def test_a_minus_and_a_dash_and_dots(line, change):
    assert days(line) == change


@pytest.mark.parametrize("figures", ["4 to 6 days", "4-6 days", "4 - 6 days", "4 or 6 days", "four to six days", "between 4 and 6 days", "4 days to 6 days", "at least 4 days", "4 days or more", "a minimum of 4 days", "4 days or longer"])
@pytest.mark.parametrize("line", ["Contract time added: {}", "Days added by this change order   {}", "The contract time is extended by {}."])
def test_a_range_is_no_number_of_days_yet(line, figures):
    assert days(line.format(figures)) is None


@pytest.mark.parametrize("line", ["Contract time added: 4 days for 2 to 3 drains", "Contract time added: up to 4 days", "The contract time is extended by no more than 4 days.", "The contract time is extended by 4 days to June 24, 2025.", "Contract time added: 4 days\n\nThe crew needs 4 to 6 days."])
def test_numbers_that_are_no_range_of_days(line):
    assert days(line) == 4


# Tables ---------------------------------------------------------------------------

@pytest.mark.parametrize("heading", [
    "CONTRACT TIME", "3. CONTRACT TIME", "CONTRACT TIME (calendar days)", "Time (working days)", "CHANGE IN CONTRACT TIME", "Calendar days",
    "                               Calendar days", "                               Contract time", "Contract time                  Days", "Contract time                  Days      Completion date",
])
@pytest.mark.parametrize("last", ["After this change order ", "With this change order  "])
def test_a_line_before_one_for_the_change_and_one_after(heading, last):
    found = read(f"{heading}\nBefore this change order       240\nThis change order              12\n{last}       252").fields["schedule_impact_days"]
    assert (found.value, found.rivals) == (12, [])


@pytest.mark.parametrize("heading", ["CONTRACT SUM (dollars)", "                               Dollars"])
def test_the_same_lines_under_a_heading_about_money(heading):
    assert days(f"{heading}\nBefore this change order       240\nThis change order              12\nAfter this change order        252") is None


def test_days_in_the_same_table_as_the_money():
    table = """\
                   Contract sum      This change     New contract sum
Amount             $104,000.00       $8,600.00       $112,600.00
Calendar days              240       {}              252"""
    assert days(table.format(" 12 ")) == 12
    assert days(table.format("(12)")) == -12


def test_captions_over_the_days_in_a_form_with_two_columns():
    form = """\
CHANGE IN CONTRACT PRICE:                         CHANGE IN CONTRACT TIMES:
Contract Price prior to this Change Order:        Contract Times prior to this Change Order:
$ 412,000.00                                      Substantial Completion: 180 days
{0} of this Change Order:                    {0} of this Change Order:
$ 8,600.00                                        Substantial Completion: 18 days
Contract Price incorporating this Change Order:   Contract Times with all approved Change Orders:
$ 420,600.00                                      Substantial Completion: {1} days"""
    for way, after, change in (("Increase", 198, 18), ("Decrease", 162, -18)):
        found = read(form.format(way, after))
        assert (found.fields["schedule_impact_days"].value, found.timeline.before, found.timeline.after) == (change, 180, after)


# Before and after --------------------------------------------------------------------

@pytest.mark.parametrize("lines, moved", [
    ("Completion date before this change: June 2, 2025\nCompletion date after this change: June 16, 2025", 14),
    ("Previous completion date: June 16, 2025\nNew completion date: June 2, 2025", -14),
    ("Completion date: June 2, 2025\nRevised completion date: June 16, 2025", 14),
    ("Original completion date: June 2, 2025\nNew completion date: June 16, 2025", 14),
    ("Completion was       Completion is\nJune 2, 2025         June 16, 2025", 14),
    ("The completion date moves from June 2 to June 16.", 14),
    ("The completion date moves from December 20 to January 5.", 16),
    ("Completion: June 16, 2025 instead of June 2, 2025.", 14),
    ("Contract time before this change: 240 days\nContract time after this change: 252 days", 12),
    ("Contract time before this change (days)   240\nContract time after this change (days)   252", 12),
])
def test_days_that_follow_from_the_time_before_and_after(lines, moved):
    found = read(lines).fields["schedule_impact_days"]
    assert (found.value, found.evidence) == (moved, "worked out")


@pytest.mark.parametrize("write", [str, str.upper, str.title])
@pytest.mark.parametrize("above, label, change", [
    ("Contract time prior to", "this change order", None), ("The contract time as revised by", "this change order", None), ("The new contract time including", "this change order will be", None), ("Previous extensions of", "time", None), ("Time used up to", "this change", None),
    ("Time added by", "this change order", 14), ("The contract time will be decreased by", "this change order by", -14), ("Days taken off by", "this change order", -14), ("Approved by", "Days added", 14),
])
def test_a_label_on_two_lines(write, above, label, change):
    assert days(f"{write(above)}\n{write(label)}   14 days") == change


@pytest.mark.parametrize("label", ["Contract time before this change order: 210 days", "Contract time: 210 days", "Original contract time: 210 calendar days"])
@pytest.mark.parametrize("sentence, change", [
    ("The contract time is increased by 4 calendar days.", 4), ("The contract time is increased.", None), ("The contract time is extended as shown.", None), ("An extension will be asked for later.", None),
    ("The time added by this change is to be determined.", None), ("Extra work on the drains.", None), ("The contract time will not change.", 0), ("No extension of time is requested.", 0),
])
def test_the_contract_time_right_beside_a_sentence(label, sentence, change):
    """No empty line keeps the two apart, and still "210 days" is neither the end of the sentence nor what it announces."""
    assert days(f"{label}\n{sentence}") == change
    assert days(f"{sentence}\n{label}") == change


def test_the_original_time_only_counts_as_the_time_before_when_the_earlier_changes_are_known():
    lines = "Original contract time: 240 days\nContract time after this change: 252 days"
    assert (days(lines), read(lines).timeline.before) == (None, None)
    assert days(f"{lines}\nDays added by earlier change orders: 7") == 5
    assert days("Completion date: June 16, 2025") is None


# Sentences --------------------------------------------------------------------------------

@pytest.mark.parametrize("line, change", [
    ("The contract time is reduced by 4 days.", -4), ("Days deducted: 4", -4), ("Time given back: 4 days", -4), ("We finish 4 days sooner.", -4), ("Contract time change: 4 days earlier", -4),
    ("The completion date is 4 days earlier than planned.", -4), ("The completion date is brought forward by 4 days.", -4),
    ("Days taken off by this change order: 4 days", -4), ("Days removed: 4", -4), ("Time saved by this change: 4 days", -4), ("The contract time is cut by 4 days.", -4), ("The contract time is accelerated by 4 days.", -4),
    ("This takes 4 days out of the schedule.", -4), ("This removes 4 days from the contract time.", -4), ("This takes 4 days longer.", 4), ("Time added to the schedule for drains taken off the roof: 4 days", 4), ("Days added for work removed by others: 4", 4),
    ("The earlier delay added 4 days to the contract time.", 4), ("Contract time change: 4 days (earlier storm days are not in it)", 4),
    ("Days requested for the pressure reducing valve: 4", 4), ("Time change for reducing the glare in the lobby: 4 days", 4), ("The reduced pressure valve adds 4 days to the schedule.", 4),
])
def test_longer_and_shorter(line, change):
    assert days(line) == change


@pytest.mark.parametrize("line", [
    "This price is good for 30 days.", "Contract time: 240 days", "The work takes 5 days.", "Lead time: 5 days", "Pay within 30 days.", "Notice to proceed: 5 days after signing", "Liquidated damages: $500.00 per day",
    "5 men for 3 days", "Warranty: 365 days", "The crew was here for 3 days.", "Rental of the lift, 3 days   $900.00", "Crane, 1 extra day   1,250.00", "Days added so far: 12", "Days added by earlier change orders: 12",
    "New contract time: 252 days", "The sub ships in 10 days.", "Days remaining: 45", "Days elapsed: 120", "Time used: 40 days", "Contract days left   45", "Days behind schedule: 12",
])
def test_days_that_do_not_move_the_contract(line):
    assert days(line) is None


@pytest.mark.parametrize("line", ["Days added: TBD", "The time is still pending.", "Time: to be determined", "Schedule impact: not yet known", "The extra time will be worked out with the owner once the new drains are in."])
def test_time_that_is_still_open(line):
    found = read(line).fields["schedule_impact_days"]
    assert (found.value, found.evidence) == (None, "open")


@pytest.mark.parametrize("line", [
    "The Contractor will not be granted any additional contract time.", "The Contractor shall not be allowed any extra days for this work.", "Days added: none", "Days added: 0", "Time extension: No", "No change in contract time.",
    "The completion date does not change.", "The schedule stays the same.", "The contract time is unchanged.", "Schedule impact: nil", "This change does not affect the completion date.", "Zero days are added to the contract time.",
])
def test_time_that_stays_as_it_is(line):
    assert days(line) == 0


@pytest.mark.parametrize("line", [
    "Change order 4 added 6 days to the contract time.", "Change Order No. 4 was approved with 6 extra days.", "The 6 days of change order 4 are in the schedule already.", "6 days were added by change order 4.", "Change orders 1 to 4 added 6 days.", "Days added by change order 4: 6",
])
def test_the_days_of_an_earlier_change_order(line):
    assert days(line) is None
    assert days(f"Days added by this change order: 3\n\n{line}") == 3


@pytest.mark.parametrize("line", ["This replaces change order 4 and adds 3 days.", "In addition to change order 4, this change adds 3 days to the contract time.", "3 days are added to the contract time by change order 5."])
def test_our_days_beside_the_number_of_another_change_order(line):
    assert days(line) == 3


def test_what_was_granted_counts_for_more_than_what_was_asked_for():
    assert days("Days requested: 9\nDays granted: 4") == days("Days requested: 9\nThe time approved is 4 days.") == 4


@pytest.mark.parametrize("lines, days", [
    ("Contract days: 240", None),
    ("Days in contract: 240", None),
    ("Calendar days: 240", None),
    ("Total days: 240\nDays added: 5", 5),
    ("Contract days: 240\nAdditional days: 5", 5),
    ("Calendar days: 5", 5),
])
def test_how_long_the_contract_runs_is_not_what_the_change_adds(lines, days):
    assert rules.read(from_text(f"CHANGE ORDER No. 5\nProject: Mill Street Garage\n{lines}\n")).fields["schedule_impact_days"].value == days


@pytest.mark.parametrize("line", [
    "No time extension is requested.", "No time extension is granted.", "There is no time impact.", "No time extension requested.", "No schedule impact.", "There is no schedule delay.", "No additional days are requested.",
])
def test_a_sentence_that_leaves_the_time_alone(line):
    fields = read(line).fields
    assert (fields["schedule_impact_days"].value, fields["requested_by"].evidence) == (0, "absent")


@pytest.mark.parametrize("line", [
    "Two carpenters worked 3 days on the additional framing.", "Extra dumpster kept on site for 10 days.", "The electrician spent 2 days on extra wiring.",
    "We rented an additional pump for 5 days.", "Added 2 days of concrete testing.",
])
def test_days_of_work_are_not_added_to_the_contract(line):
    assert days(line) is None


@pytest.mark.parametrize("line, change", [("Time extension 10 days", 10), ("Extra time for this change: 10 days", 10), ("Days added   4", 4)])
def test_a_label_without_a_colon(line, change):
    assert days(line) == change
