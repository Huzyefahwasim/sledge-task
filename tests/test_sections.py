"""Which pages and lines belong to the change order, and what the other parts of a packet are."""

from __future__ import annotations

import pytest

from changeorder import rules
from changeorder.layout import from_text
from changeorder.pipeline import extract
from conftest import made_up_counts

FIRST_PAGE = """\
CHANGE ORDER
Project: Mill Street Garage
Contract No.: MS-1187
Change Order No.: 5
Date: June 3, 2025
Description: Replace the two rusted roof drains.
"""
SECOND_PAGE = """\
Contract sum before this change order: $96,000.00
Amount of this change order: $8,600.00
New contract sum: $104,600.00
Days added: 4
"""
FORM = FIRST_PAGE + SECOND_PAGE
NEXT_FORM = FORM.replace("No.: 5", "No.: 6").replace("two rusted roof drains", "broken gate").replace("$96,000.00", "$104,600.00", 1).replace("$8,600.00", "$1,200.00").replace("sum: $104,600.00", "sum: $105,800.00").replace("added: 4", "added: 2")


def kinds(*pages: str) -> list[str]:
    return [part.kind for part in rules.read(from_text("\f".join(pages))).context.parts]


def read(*pages: str) -> dict:
    """The values in short: number, amount, days."""
    fields = rules.read(from_text("\f".join(pages))).fields
    return [fields[name].value for name in ("change_order_number", "amount", "schedule_impact_days")]


def says(*pages: str) -> str:
    return " | ".join(extract(from_text("\f".join(pages)), counts=made_up_counts()).reasons)


OURS = ["5", 8600, 4]


# Two change orders in one file ---------------------------------------------------------------

def titled(form: str, number: int) -> str:
    return form.replace("CHANGE ORDER\n", f"CHANGE ORDER NO. {number}\n").replace(f"Change Order No.: {number}\n", "")


def test_the_first_of_two_change_orders_is_read_and_the_other_one_is_named():
    first, second = titled(FORM, 5), titled(NEXT_FORM, 6)
    assert kinds(first, second) == ["primary", "form"]
    assert read(first, second) == OURS
    assert says(first, second) == "the file also holds a form for change order 6, which is not in this output"
    assert read(second, first) == ["6", 1200, 2]
    assert says(second, first) == "the file also holds a form for change order 5, which is not in this output"


@pytest.mark.parametrize("between", ["\f", "\n\n"])
def test_two_change_orders_with_the_number_in_a_box(between):
    fields = rules.read(from_text(FORM + between + NEXT_FORM)).fields
    assert [fields[name].value for name in ("change_order_number", "amount", "schedule_impact_days")] == OURS
    assert fields["change_order_number"].evidence == fields["schedule_impact_days"].evidence == "contested"  # so it goes to a person


# The pages of one form -------------------------------------------------------------------------

@pytest.mark.parametrize("first, second", [
    (FIRST_PAGE, "CHANGE ORDER\nChange Order No.: 5\n" + SECOND_PAGE),                                                 # the same title
    (titled(FIRST_PAGE, 5), "Mill Street Garage\nCHANGE ORDER NO. 5\n" + SECOND_PAGE),                                 # the same title with its number
    (FIRST_PAGE, "PRICE AND TIME\nChange Order No.: 5\n" + SECOND_PAGE),                                               # the same number
    (FIRST_PAGE + "Sheet 1 of 2\n", SECOND_PAGE + "Sheet 2 of 2\n"), ("Contract MS-1187, page 1 of 2\n" + FIRST_PAGE, "Contract MS-1187, page 2 of 2\n" + SECOND_PAGE),
    ("Hollis Mechanical\n" + FIRST_PAGE, "Hollis Mechanical\nCHANGE ORDER, CONTINUED\n" + SECOND_PAGE),                # the same letterhead
])
def test_the_pages_of_one_form_are_put_together(first, second):
    assert kinds(first, second) == ["primary"]
    assert read(first, second) == OURS


@pytest.mark.parametrize("first, second", [
    (FIRST_PAGE + "Sheet 1 of 9\n", SECOND_PAGE + "Sheet 2 of 9\n"),    # the pages of a whole packet are numbered through
    (FIRST_PAGE + "Sheet 1 of 2\n", SECOND_PAGE + "Sheet 2 of 3\n"),
    (FIRST_PAGE + "Sheet 1 of 3\n", SECOND_PAGE + "Sheet 3 of 3\n"),
    (FIRST_PAGE, SECOND_PAGE),
])
def test_a_page_that_nothing_ties_to_the_form_stays_apart_but_is_still_read(first, second):
    assert kinds(first, second) == ["primary", "plain"]
    assert read(first, second) == OURS


# Other papers in the packet --------------------------------------------------------------------

LOG = """\
CHANGE ORDER LOG
No.    Date         Description          Amount
3      05/06/2025   Longer gutters       $2,350.00
4      05/20/2025   New gate             $1,150.00
Total                                    $3,500.00
"""
QUOTE = """\
QUOTE 5521
Hollis Mechanical
Labor           $3,000.00
Material        $4,800.00
Total           $7,800.00
"""
LETTER = """\
TRANSMITTAL
Date: June 12, 2025
To: Paul Renner
We send you change order 5 for $20,000.00 worth of work.
"""


@pytest.mark.parametrize("other", [LOG, LOG.replace("CHANGE ORDER LOG", "LIST OF CHANGE ORDERS TO DATE"), QUOTE, QUOTE.replace("QUOTE 5521", "COST WORKSHEET"), LETTER])
def test_figures_on_the_other_pages_are_not_ours(other):
    for pages in ((FORM, other), (other, FORM)):
        parts = kinds(*pages)
        assert parts.count("primary") == 1 and parts[pages.index(FORM)] == "primary"
        assert read(*pages) == OURS
        assert says(*pages) == ""


@pytest.mark.parametrize("title, kind", [
    ("REGISTER OF CHANGES", "log"), ("Change orders to date", "log"), ("QUOTATION", "quote"), ("PROPOSAL", "quote"), ("COST BREAKDOWN", "quote"), ("COST WORKSHEET", "quote"), ("TRANSMITTAL", "cover"), ("STAFF REPORT", "cover"), ("INTEROFFICE MEMO", "cover"),
    ("Notes from the walk", "plain"),
])
def test_the_kind_of_a_page_comes_from_its_title(title, kind):
    page = f"{title}\nHollis Mechanical\nPump      $4,800.00\nValve     $3,000.00\n"
    assert kinds(FORM, page) == ["primary", kind]


def test_a_list_of_earlier_changes_in_the_middle_of_the_form():
    listed = "PRIOR CHANGE ORDERS TO DATE\n3      05/06/2025   Longer gutters       $2,350.00\n4      05/20/2025   New gate             $1,150.00\n"
    form = f"{FIRST_PAGE}\n{listed}\nDescription: Two drains on the north roof.\n{SECOND_PAGE}"
    assert kinds(form) == ["primary", "log", "primary"]
    assert read(form) == OURS


def test_a_price_list_in_the_middle_of_the_form_does_not_end_it():
    form = f"{FIRST_PAGE}\nCOST BREAKDOWN\nLabor           $3,000.00\nMaterial        $5,600.00\n\n{SECOND_PAGE}"
    assert kinds(form) == ["primary"]
    assert read(form) == OURS


# Lines that only look like the title of another paper --------------------------------------------

@pytest.mark.parametrize("line", [
    "as quoted by Harrow Roofing", "per your quote", "per our proposal dated May 3", "Quote attached", "Invoice to follow", "see minutes of May 2", "as in the memo of May 2", "from the change log",
    "Backup and invoice are attached", "move the cash register in the lobby", "doors with a rating of 90 minutes", "memo board in the office",
])
def test_a_line_that_mentions_another_paper_does_not_start_it(line):
    unmarked = SECOND_PAGE.replace("Amount of", "[ ] Increase  [ ] Decrease   Amount of")
    for lines in (f"{line}\n", f"\n{line}\n\n", f"\n{line[0].upper()}{line[1:]}\n\n"):
        assert kinds(FIRST_PAGE.replace("drains.", "drains") + lines + SECOND_PAGE) == ["primary"]
        assert read(FIRST_PAGE.replace("drains.", "drains") + lines + SECOND_PAGE) == OURS
        assert "it is not marked whether the price goes up or down" in says(FIRST_PAGE.replace("drains.", "drains") + lines + unmarked)  # the checks still look at the lines below


IN_COLUMNS = """\
CHANGE ORDER

Project                      Mill Street Garage
Contract No.                 MS-1187
Change Order No.             5
Requested by                 Dana Fell
Amount of this change order  $8,600.00
Days added                   4
Status                       Approved
"""


@pytest.mark.parametrize("field", ["Quote date                   June 1, 2025", "Quoted by                    Harrow Roofing", "Invoice to                   Mill Street Partners", "Reference                    your quote of June 1", "Supplier quote               attached",
                                   "Minutes of                   June 1, 2025", "Agenda item                  12", "Proposal date                June 1, 2025"])
@pytest.mark.parametrize("under", ["Mill Street Garage\n", "MS-1187\n", "             5\n", "Dana Fell\n", "$8,600.00\n"])
def test_a_field_of_a_form_in_two_columns(field, under):
    form = IN_COLUMNS.replace(under, f"{under}{field}\n")
    assert kinds(form) == ["primary"] and read(form) == OURS


@pytest.mark.parametrize("title", [
    "Harrow Roofing\n418 Elevator Road, Boise\nQuote 118, June 1, 2025", "Harrow Roofing\nPhone: 555-0142\nQuote 118", "Phone: 555-0142\nHarrow Roofing\nQuote 118", "To: Mill Street Partners\nQuote 118",
    "Harrow Roofing       Phone 555-0142\n418 Elevator Road    Fax 555-0143\nQuote 118            June 1, 2025", "Date                 June 1, 2025\nQuote                118", "Quote\nHarrow Roofing", "Quote from Harrow Roofing", "QUOTE 118",
])
@pytest.mark.parametrize("form", [FORM.replace("Amount of this change order: $8,600.00\n", ""), IN_COLUMNS.replace("$8,600.00", "_________")])
def test_a_quote_that_was_pasted_under_the_form(form, title):
    """The total of the quote must not pass for the price that the form leaves out."""
    form = form.replace("Contract sum before this change order: $96,000.00\n", "").replace("New contract sum: $104,600.00\n", "")
    text = f"{form}\n\n{title}\n\nLabor        $800.00\nTotal        $9,400.00\n"
    assert kinds(text) == ["primary", "quote"] and read(text) == ["5", None, 4]


def test_a_quote_between_two_change_orders():
    quote = "\n\nTo: Mill Street Partners\nQuote 118\n\nTotal        $9,400.00\n\n\n"
    assert kinds(titled(FORM, 5) + quote + titled(NEXT_FORM, 6)) == ["primary", "quote", "form"]


def test_an_attachment_is_a_part_of_its_own():
    assert kinds(f"{FORM}\nAttachment A\nLabor           $3,000.00\nMaterial        $4,800.00\n") == ["primary", "plain"]


# Emails around it ----------------------------------------------------------------------------

EMAIL = """\
From: Dana Whitlock <dwhitlock@example.com>
Sent: Tuesday, June 10, 2025 9:14 AM
To: Paul Renner <prenner@example.com>
Subject: Roof drains

Paul, the change order is below. Last month we paid $2,350.00 for the gutters.

"""
REPLY = """\
From: Paul Renner <prenner@example.com>
Sent: Wednesday, June 11, 2025 8:02 AM
To: Dana Whitlock <dwhitlock@example.com>
Subject: RE: Roof drains

We need the bill for $2,350.00 first.

"""


@pytest.mark.parametrize("around, expected", [(EMAIL, ["message", "primary"]), (REPLY + EMAIL, ["message", "message", "primary"])])
def test_a_form_inside_an_email(around, expected):
    assert kinds(around + FORM) == kinds(around, FORM) == expected
    assert read(around + FORM) == read(around, FORM) == OURS


def test_an_email_behind_the_form():
    assert kinds(FORM, EMAIL) == ["primary", "message"]
    assert read(FORM, EMAIL) == OURS


@pytest.mark.parametrize("header, sender, day", [
    ("From: Dana Whitlock <dwhitlock@example.com>\nSent: Tuesday, June 10, 2025 9:14 AM\nTo: Paul Renner", "Dana Whitlock", "2025-06-10"),
    ("From: \"Dana Whitlock\"\nDate: 06/10/2025\nSubject: Roof drains", "Dana Whitlock", "2025-06-10"),
    ("On Tue, Jun 10, 2025 at 9:14 AM Dana Whitlock <dwhitlock@example.com> wrote:", "Dana Whitlock", "2025-06-10"),
    ("Dana Whitlock          Jun 10, 2025, 9:14 AM\nto me", "Dana Whitlock", "2025-06-10"),
])
def test_who_sent_an_email_and_when(header, sender, day):
    part = rules.read(from_text(f"{header}\n\nPlease replace the two rusted roof drains.\n")).context.parts[0]
    assert (part.kind, part.sender, str(part.sent)) == ("message", sender, day)


def test_the_word_from_on_a_form_does_not_start_an_email():
    assert kinds(FORM + "From: Dana Whitlock\nTo: Paul Renner\n") == ["primary"]
