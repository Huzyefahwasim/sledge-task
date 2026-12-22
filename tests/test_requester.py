"""Who asked for the change: names behind a caption, names in a sentence, and the two sides of a letter."""

from __future__ import annotations

import pytest

from changeorder import rules
from changeorder.evidence import Reading
from changeorder.layout import from_text
from changeorder.readers.names import as_name

HEAD = "CHANGE ORDER No. 5\nProject: Mill Street Garage\nContract No.: MS-1187\nDate: June 3, 2025\n\n"
TAIL = "\n\nDescription: Replace the two rusted roof drains over the stair.\nAmount of this change order: $8,600.00\n"
MAIL = "From: Priya Raman <priya@northgate.example>\nSent: Tuesday, May 6, 2025 9:12 AM\nTo: Sam Ortiz\nSubject: Library Annex, change order 9\n\nSam,\n{}\nThe price is $3,480.00.\n\nPriya\n"
LETTER = "Marlow Paving, Inc.\nMay 6, 2025\n\nMs. Ann Lee\nCity of Harlow\n\nRe: Library Annex, change order 9\n\nDear Ms. Lee,\n\n{}\nThe price is $3,480.00.\n\nSincerely,\n\nTheo Lind\nProject Manager\n"


def reading(text: str) -> Reading:
    return rules.read(from_text(text)).fields["requested_by"]


def on_the_form(lines: str) -> str | None:
    return reading(HEAD + lines + TAIL).value


@pytest.mark.parametrize("text, name", [
    ("City of Harlow Falls", "City of Harlow Falls"),
    ("Harlow Commission on the Arts", "Harlow Commission on the Arts"),
    ("Fire District 2", "Fire District 2"),
    ("3M Company", "3M Company"),
    ("US Army Corps of Engineers", "US Army Corps of Engineers"),
    ("Our Lady of Mercy School", "Our Lady of Mercy School"),
    ("United Way of Harlow County", "United Way of Harlow County"),
    ("Marlow Paving, Inc.", "Marlow Paving, Inc."),
    ("Adler, Boone & Crane LLP", "Adler, Boone & Crane LLP"),
    ("Dana Whitlock, City Engineer", "Dana Whitlock"),
    ("Dana Whitlock - Project Manager", "Dana Whitlock"),
    ("Dana Whitlock, P.E.", "Dana Whitlock"),
    ("project manager Dana Whitlock", "Dana Whitlock"),
    ("Chief Ann Lee", "Chief Ann Lee"),
    ("Whitlock, Dana", "Whitlock, Dana"),
    ("Dana Whitlock (Marlow Paving)", "Dana Whitlock"),
    ("Dana Whitlock of Marlow Paving", "Dana Whitlock"),
    ("Marlow Paving (Dana Whitlock)", "Dana Whitlock"),
    ("Owner, Dana Whitlock", "Dana Whitlock"),
    ("Dana Whitlock/Owner", "Dana Whitlock"),
    ("Dana Whitlock 555-0142", "Dana Whitlock"),
    ("Dana Whitlock on May 2, 2025", "Dana Whitlock"),
    ("DANA WHITLOCK AT SITE WALK", "DANA WHITLOCK"),
    ("OWNER DUE TO LEAK", "OWNER"),
    ("Owner's Representative", "Owner's Representative"),
    ("Owner and Architect", "Owner and Architect"),
    ("By the Owner", "Owner"),
    ("A/E", "A/E"),
    ("AAA Paving", "AAA Paving"),
    ("Hidden Valley Schools", "Hidden Valley Schools"),
    ("Missing Link Fence Co.", "Missing Link Fence Co."),
    ("Verbal - Dana Whitlock", "Dana Whitlock"),
    ("Owner (Name Withheld)", "Owner"),
    ("[REDACTED]", None), ("Name withheld", None), ("Illegible signature", None), ("Mr. XXXXX", None), ("Dana \u2588\u2588\u2588\u2588", None), ("Unsigned", None), ("Sign here", None), ("First M. Last", None),
    ("TBD by Owner", None), ("N/A - Owner", None), ("Exhibit A", None),
    ("None", None), ("TBD", None), ("Unknown", None), ("See attached", None), ("(print name)", None), ("Click to enter a name", None),
    ("Field condition", None), ("RFI 12", None), ("Verbal", None), ("Replace roof drains", None), ("NEW DRAINS", None), ("June 3, 2025", None), ("$4,200.00", None),
])
def test_what_is_a_name(text, name):
    assert as_name(text) == name


@pytest.mark.parametrize("lines, name", [
    ("Requested by: City of Harlow Falls", "City of Harlow Falls"),
    ("Request received from: Marlow Paving", "Marlow Paving"),
    ("REQUEST RECEIVED      Dana Whitlock\nFROM:", "Dana Whitlock"),
    ("Changes requested by (name): Dana Whitlock", "Dana Whitlock"),
    ("Requested by / Date: Dana Whitlock   6/3/2025", "Dana Whitlock"),
    ("Req'd by: Dana Whitlock", "Dana Whitlock"),
    ("Time extension requested by: Marlow Paving (letter of May 12, 2025)", "Marlow Paving"),
    ("Initiator: Dana Whitlock", "Dana Whitlock"),
    ("Requested by: (print name)\nDana Whitlock", "Dana Whitlock"),
    ("Who asked for this change?  Dana Whitlock", "Dana Whitlock"),
    ("Requesting department: Parks and Recreation", "Parks and Recreation"),
    ("REQUESTED BY\nBy: ____________________\nName: Dana Whitlock\nTitle: Superintendent", "Dana Whitlock"),
    # A role is an answer too, unless it is the caption of the next field.
    ("Requested by: Owner", "Owner"),
    ("Requested by:     Owner", "Owner"),
    ("Requested by:     Owner     Delay:     3 days", "Owner"),
    ("Requested by:     Owner:     City of Harlow", None),
    ("Requested by:                 Owner\n                              City of Harlow", None),
])
def test_captions(lines, name):
    assert on_the_form(lines) == name


@pytest.mark.parametrize("lines, name", [
    ("Change requested by: [ ] Engineer [X] Contractor", "Contractor"),
    ("Requested by: [ ] Engineer   [X] Contractor", "Contractor"),
    ("Requested by:   [ ] Owner   [ ] Architect   [X] Other (specify): Fire Marshal", "Fire Marshal"),
    ("Requested by:   [ ] Owner\n                [X] Architect\n                [ ] Contractor", "Architect"),
    ("Requested by:   Marlow Paving   [ ] Owner   [X] Contractor", "Marlow Paving"),
    ("Requested by:   [X] Owner   [ ] Architect\nApproved by:    [ ] Owner   [X] Architect", "Owner"),
    ("Reason: [X] Requested by Owner [ ] Field condition", "Owner"),
    ("[X]   Ordered by Engineer under the terms of the contract\n[ ]   Change proposed by Contractor", "Engineer"),
    ("[ ]   Ordered by Engineer under the terms of the contract\n[X]   Change proposed by Contractor", "Contractor"),
    ("[ ]   The Contractor asked for this change because of the\n      soil found on the site.\n[X]   The Engineer asked for this change because of the\n      soil found on the site.", "Engineer"),
    # Nobody was chosen, or more than one
    ("[ ]   The Contractor asked for this change because of the\n      soil found on the site.", None),
    ("Requested by: [ ] Owner [ ] Architect", None),
    ("Requested by: [X] Owner [X] Architect", None),
    ("Requested by: Owner / Architect / Contractor (circle one)", None),
    ("Requested by: __X__ Owner ____ Architect", None),
    ("Requested by:\n[ ] Approved\n[X] Rejected", None),
])
def test_boxes(lines, name):
    assert on_the_form(lines) == name


@pytest.mark.parametrize("lines", [
    "Requested by:\nRetainage: 10 percent",
    "Requested by          Type\n                      Addition",
    "Requested by: ____________________ Owner",
    "Requested by:\nPriority: High",
    "Requested by:          Linked PCOs:   None",
    "Requested by: ____________________\nApproved by: Dana Whitlock",
    "Requested by: TBD\nPrepared by: Dana Whitlock",
    "Requested by: See attached\nContractor: Marlow Paving",
    "Requested by: (illegible)\nDana Whitlock",
    "Requested by:     (none)\nDana Whitlock",
    "Requested by\n\u2588\u2588\u2588\u2588\u2588\u2588\nDana Whitlock",
    "Requested by:\nReplace the drains over the stair.",
    # A name alone, in whatever part, says nothing about who asked.
    "Owner: City of Harlow\nContractor: Marlow Paving\nPrepared by: Dana Whitlock",
    "Requested\n____________________     6/3/2025\nDana Whitlock, Owner",
    "Days requested by Contractor     5",
    "Inspection requested by: Dana Whitlock",
])
def test_nothing_is_filled_in_from_a_neighbour(lines):
    assert on_the_form(lines) is None


@pytest.mark.parametrize("sentence, name", [
    ("This change was requested by Marlow Bridge Company to match the new deck.", "Marlow Bridge Company"),
    ("This change was requested by the City of Harlow Falls, whose water main came late. The City pays its share.", "City of Harlow Falls"),
    ("The two drains were asked for by Dana Whitlock, City Engineer, on May 2.", "Dana Whitlock"),
    ("The drains are replaced at the request of the City of Harlow.", "City of Harlow"),
    ("Per the owner's request, the drains are replaced.", "owner"),
    ("The change was proposed by the Contractor.", "Contractor"),
    ("The Architect asked the Contractor to replace the two drains.", "Architect"),
    ("Dana Whitlock of Marlow Paving asked for two more drains.", "Dana Whitlock"),
    ("The change was requested by Marlow Paving's superintendent Dana Whitlock.", "Dana Whitlock"),
    ("THE OWNER HAS ASKED FOR TWO NEW DRAINS OVER THE STAIR.", "OWNER"),
    ("Spoke with Dana Whitlock on site. He wants the drains moved.", "Dana Whitlock"),
    # Rules, papers and other orders
    ("Changes requested by the Contractor shall be made in writing.", None),
    ("Any work ordered by the Engineer is paid at unit prices.", None),
    ("No additional time was requested by the Contractor.", None),
    ("This change was not requested by the Owner.", None),
    ("The backup requested by the Architect is attached.", None),
    ("The Owner asked for a copy of the log.", None),
    ("Dana Whitlock asked to speak at the meeting.", None),
    ("The drains were ordered from Marlow Paving.", None),
    ("Change order 4, requested by the Architect, was withdrawn.", None),
    ("At the request of Our Lady of Mercy School, the rear door is widened.", "Our Lady of Mercy School"),
    ("The change was requested by [REDACTED] on May 2, 2025.", None),
])
def test_sentences(sentence, name):
    assert on_the_form(sentence) == name


def test_a_role_and_the_name_that_goes_with_it_are_one_answer():
    found = reading(HEAD + "Contractor: Marlow Paving\nRequested by: [ ] Owner [X] Contractor" + TAIL + "\n\nThis change was requested by Marlow Paving on May 2.\n")
    assert (found.value, found.evidence) == ("Marlow Paving", "confirmed")


def test_a_list_in_which_everybody_asked_for_something_has_no_answer():
    assert on_the_form("Item   Work         Requested by\n1      Two drains   Dana Whitlock\n2      One door     Theo Lind") is None


@pytest.mark.parametrize("body, name", [
    ("here is the price for the drains you asked for.", "Sam Ortiz"),
    ("as you requested, we replaced the two roof drains.", "Sam Ortiz"),
    ("we propose to replace the two rusted roof drains.", "Priya Raman"),
    ("attached is the change for the roof drains. Please approve.", "Priya Raman"),
    ("Dana Whitlock asked us to replace the two roof drains.", "Dana Whitlock"),
    # The price, the time and the paper itself are no request.
    ("here is our change order for the roof drains.", None),
    ("the roof drains are done. We need 4 more days.", None),
    ("attached is the backup you asked for.", None),
    ("your change order for the roof drains is approved.", None),
])
def test_emails(body, name):
    assert reading(MAIL.format(body)).value == name


@pytest.mark.parametrize("sender, name", [
    ("Priya Raman, PE", "Priya Raman"), ("priya raman", "priya raman"), ("Raman, Priya", "Raman, Priya"),
    ("[REDACTED]", None), ("Unknown Sender", None), ("Name withheld", None), ("me", None),
])
def test_the_sender_is_read_like_any_other_name(sender, name):
    body = "We propose to widen the rear door by 6 inches."
    assert reading(MAIL.format(body).replace("Priya Raman", sender)).value == name
    if name is None:
        assert reading(LETTER.format(body).replace("Theo Lind", sender)).value is None


@pytest.mark.parametrize("body, name", [
    ("You asked us to replace the two roof drains over the stair.", "Ann Lee"),
    ("We propose to replace the two roof drains over the stair.", "Theo Lind"),
    ("The two roof drains over the stair were replaced on May 2.", None),
])
def test_letters(body, name):
    assert (reading(LETTER.format(body)).value or "").removeprefix("Ms. ") == (name or "")


@pytest.mark.parametrize("title, name", [("CHANGE ORDER REQUEST", "Theo Lind"), ("CHANGE ORDER", None)])
def test_the_sender_counts_on_a_request_only(title, name):
    assert reading(f"{title}\n\nTo: City of Harlow\nFrom: Theo Lind, Marlow Paving\nProject: Mill Street Garage\n{TAIL}").value == name


@pytest.mark.parametrize("text", ["Dana Whitlock asked for " * 500, "requested by the Owner of the City and " * 400, "Requested by: " + "(" * 5000])
def test_a_very_long_line_does_no_harm(text):
    reading(text)


@pytest.mark.parametrize("line", ["Here is our change order for your approval.", "Attached is change order 9 for your review.", "Change order 9 is attached for your decision."])
def test_who_sends_a_change_order_for_approval_asks_for_it(line):
    mail = f"From: Luis Ferreira <luis@stonebridge.example>\nSent: August 7, 2024\nTo: Dana Whitfield\nSubject: Marlowe Lofts, Change Order 9\n\nDana,\n\n{line}\n\nReplace six panes at the lobby.\nAdd to contract: $14,275.00\n\nLuis Ferreira\n"
    assert reading(mail).value == "Luis Ferreira"


# Other change orders in the same file --------------------------------------------------

OURS = "CHANGE ORDER No. 3\nProject: Mill Street Garage\nContract No.: MS-1187\nDate: June 3, 2025\n{}\nDescription: Replace the two rusted roof drains over the stair.\nAmount of this change order: $8,600.00\n"
LATER = """\f{date}

City of Harlow
12 Main Street

Subject: Harlow Library Roof, Change Order No. {number}

Dear Ms. Lee,

We propose to add a gutter along the east wall for $2,000.00. This adds 2 days.

Sincerely,
Bo Diaz
Bright Roofing Inc.
"""


@pytest.mark.parametrize("number, name", [(3, "Bo Diaz"), (5, None)])
def test_a_letter_about_another_change_order_does_not_say_who_asked_for_ours(number, name):
    letter = LATER.format(date="June 12, 2025", number=number)
    assert reading(OURS.format("") + letter).value == name


def test_a_letter_under_the_number_of_the_request():
    assert reading(OURS.format("This change order settles Request No. 7.") + LATER.format(date="June 12, 2025", number=7)).value == "Bo Diaz"
