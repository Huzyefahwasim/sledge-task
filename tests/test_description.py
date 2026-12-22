"""The description: what changes and why, out of a table, from under a caption or out of running text."""

from __future__ import annotations

import pytest

from changeorder import rules
from changeorder.evidence import Reading, join_lines
from changeorder.layout import from_text
from changeorder.readers.sentences import about, work_words

HEAD = """\
CHANGE ORDER

Project: Mill Street Garage
Contract No.: MS-1187
Change Order No.: 5
Date: June 3, 2025
Requested by: Dana Whitlock

"""
TAIL = "\n\nAmount of this change order: $8,600.00\nContract time: add 3 days\n"
LAMPS = "Replace the four broken lamps along the ramp, because the drivers cannot see the curb."
FERRY = "The ferry stops in October, so the stone comes by barge from the north quarry."  # no word for work in it


def read(text: str) -> Reading:
    return rules.read(from_text(text)).fields["description"]


def on_a_form(text: str) -> str | None:
    return read(HEAD + text + TAIL).value


# Tables ----------------------------------------------------------------------

@pytest.mark.parametrize("table, items", [
    ("""\
Item   Description                                              Qty     Unit price     Amount
1      Delete the brick planter at the ticket gate               1        910.00     (910.00)
2      Add two bollards beside the loading dock door             2      1,205.00    2,410.00
3      Move the bike rack to the yard                            1        715.00      715.00
                                                                Total               2,215.00
""", "Delete the brick planter at the ticket gate. Add two bollards beside the loading dock door. Move the bike rack to the yard"),
    ("""\
Item   Description of change                                    Increase     Decrease
1      Lay slate pavers on the terrace in place of brick        4,215.00
       because the brick is out of stock
2      Delete the flag pole on the south lawn                                  655.00
       Totals                                                   4,215.00       655.00
""", "Lay slate pavers on the terrace in place of brick because the brick is out of stock. Delete the flag pole on the south lawn"),
    ("""\
Description                                        Qty      Rate       Total
Add two floor outlets beside the kiln                2     395.00      790.00
Change yard door 4 from wood to steel                1   1,335.00    1,335.00
                                              Subtotal              2,125.00
""", "Add two floor outlets beside the kiln. Change yard door 4 from wood to steel"),
])
def test_all_items_of_the_description_column(table, items):
    assert on_a_form(table) == items


def test_the_items_of_a_table_and_the_reason_below_it():
    table = """\
Item   Description                                      Qty     Amount
1      Delete the coat hooks in the long hall            30      (465.00)
2      Furnish and install steel lockers, same hall      30     5,895.00
                                             Subtotal           5,430.00
Reason:  The riders asked for a place where helmets are safe during the show
"""
    assert on_a_form(table) == "Delete the coat hooks in the long hall. Furnish and install steel lockers, same hall. The riders asked for a place where helmets are safe during the show"


def test_a_table_behind_standard_sentences():
    text = """\
The Contract is changed as follows. The rules of the base contract apply to this work as well.

PCO      Description                                                Amount
21       Delete the awning at the ticket window.                  ($1,875.00)
24       Add three speakers in the long hall for the pager.        $2,935.00
Total                                                              $1,060.00
"""
    assert on_a_form(text) == "Delete the awning at the ticket window. Add three speakers in the long hall for the pager."


# Where the text under a caption ends -----------------------------------------

@pytest.mark.parametrize("text, said", [
    ("""\
The parties agree to the change(s) specified below. The contract is changed as follows:

Replace nine cracked panes in the skylight, at $64.00 per pane.

Add 30 feet of gutter to the back porch, because rain runs down the wall, at $11.00 per foot.

It all takes 2 more days.
""", "Replace nine cracked panes in the skylight. Add 30 feet of gutter to the back porch, because rain runs down the wall."),
    ("""\
The Contract is changed as follows:
1. Delete the two new doors to the boiler room, D-3 and D-
   4, and leave the wall as it is.                               DEDUCT $2,915.00

2. Furnish and install one more hose reel in the
   wash bay.                                                        ADD $345.00

        Net change                                                    $2,570.00
""", "Delete the two new doors to the boiler room, D-3 and D-4, and leave the wall as it is. Furnish and install one more hose reel in the wash bay."),
])
def test_a_list_goes_on_over_a_blank_line(text, said):
    assert on_a_form(text) == said


@pytest.mark.parametrize("text, said", [
    ("""\
1. Description of change. Open the ceiling of the long hall and brace the duct, which hangs loose.
2. The Contractor waives all other costs. The retainage stays at five percent.
3. The rest of the contract stays as it is.
""", "Open the ceiling of the long hall and brace the duct, which hangs loose."),
    ("""\
Justification: The old boiler failed its test in May, so it is taken out and a new one is set.
The amount of the Contract will be changed by the sum of: Eight Thousand Six Hundred and 00/100 Dollars ($8,600.00).
""", "The old boiler failed its test in May, so it is taken out and a new one is set."),
    ("""\
Work: cleared storm debris from the intake and repaired two bent bars
Labor 5 hr @ $61.00 = $305.00
Steel $117.00
""", "cleared storm debris from the intake and repaired two bent bars"),
])
def test_the_text_ends_at_the_next_subject(text, said):
    assert on_a_form(text) == said


# Captions --------------------------------------------------------------------

@pytest.mark.parametrize("label", [
    "Explanation of the work and the need for it:", "Description of the change and why it is needed:", "Description of work to be changed:",
    "Description of Amendment/Modification:", "Describe the work being revised:", "STANDARD CHANGE ORDER EXPLANATION", "Change order justification",
    "Work performed:", "The following work is added to the contract:",
])
def test_captions_and_no_rest_of_them_in_the_text(label):
    assert on_a_form(f"{label}\n{FERRY}") == FERRY


@pytest.mark.parametrize("line", [
    "Change the stair treads from pine to oak, because pine wears out too fast.",
    "Work at the north gate is moved to the south gate so that trucks can turn.",
])
def test_the_first_word_is_not_taken_for_a_caption(line):
    assert on_a_form(f"Description:\n{line}") == line
    assert on_a_form(line) == line


def test_a_line_about_the_items_of_the_contract_is_no_caption():
    text = "3. Describe the work being revised:\nExtend the handrail by 20 feet, since people slip on the last steps.\n\n4. Work to be performed in accordance with Items: 110, 247\n5. New sheets come with this form: 9B\n"
    assert on_a_form(text) == "Extend the handrail by 20 feet, since people slip on the last steps."


@pytest.mark.parametrize("print_", [
    "THE CONTRACT IS CHANGED AS FOLLOWS:\n(Insert a detailed description of the change and list the exhibits that belong to it. Also include\nwhat was agreed in earlier directives.)\n\n",
    "Instructions: fill in all boxes and send the form to the site office by Friday.\n\nDescription:\n",
    "You are directed to make the following changes from the plans or do the following described work. NOTE: This change order is not effective until approved by the Engineer.\n\n",
])
def test_printed_instructions_are_left_out(print_):
    assert on_a_form(print_ + FERRY) == FERRY


def test_no_description():
    answers = ["None", "TBD", "See attached", "Per attached proposal", "See Exhibit A", "Refer to Sheet 4"]
    readings = [read(f"{HEAD}Description of change: {answer}{TAIL}") for answer in answers]
    assert [(r.value, r.evidence) for r in readings] == [(None, "blank")] * len(answers)


# Sentences that are not about the work ----------------------------------------

@pytest.mark.parametrize("other", [
    "The contract time is reduced by 6 calendar days, from 200 days to 194 days, and the contract time will be fixed at that.",
    "This sum constitutes full and complete compensation for furnishing all labor, material and tools, and for doing all the work of this order.",
    "Declined by Rosa Lind on March 3, 2025\n\"That is more than we want to pay for a lamp. Please build the ramp without them.\"",
    "If you are not the intended recipient of this message please delete it with all files and tell the sender by return mail.",
    "Could you also install a lamp at the back door by the bins, or would the whole wall have to be opened up again for that?",
])
def test_no_other_sentence_casts_doubt_on_the_description(other):
    reading = read(f"{HEAD}{LAMPS}\n\n{other}{TAIL}")
    assert (reading.value, reading.evidence) == (LAMPS, "wording")


def test_a_change_that_is_only_about_time():
    said = "Extend the Contract Time for the weeks lost while the elevator rails were at sea, as told in the Contractor's Notice of Delay No. 4."
    form = f"THE CONTRACT IS CHANGED AS FOLLOWS:\n(Insert a detailed description of the change.)\n\n{said}\n\nThe Contract Time will be increased by Nineteen (19) days."
    assert on_a_form(form) == said
    said = "Eight days are granted for the flood of the lower yard in April. It kept the crane from the north wall."
    assert on_a_form(f"1. Description of change: {said}\n2. The Contractor waives all costs of the flood.") == said


@pytest.mark.parametrize("sentence, topic", [
    ("Replace the pump at the north gate.", "work"),
    ("Fill the void under the slab.", "work"),
    ("The old pump leaks at both flanges.", "why"),
    ("Our supplier quotes a wait of 10 weeks for slate in this color.", "why"),
    ("The contract time will be increased by 9 days.", "time"),
    ("It stretches the project by three weeks, so keep the fence up for that long.", "time"),
    ("Add $450.00 to the contract sum.", "price"),
    ("The new Contract Sum with this Change Order will be $512,340.00 and the time stays.", "price"),
    ("Project: Repair of the Fern Creek Bridge", "aside"),
    ("Change Order 5 was approved on May 2.", "nothing"),
    ("You asked where the pump goes.", "nothing"),
    ("[Describe what is added or deleted]", "nothing"),
])
def test_what_a_sentence_is_about(sentence, topic):
    assert about(sentence) == topic


# Words for work ----------------------------------------------------------------

@pytest.mark.parametrize("line", [
    "Both ladders at the tank must be lengthened so that they reach the new hatch.",
    "Shorten the canopy by 4 feet so that the fire truck clears it.",
    "Deepen the trench at the pump house to 6 feet because of the frost.",
    "Raise the mail boxes on Elm Court so that they stand level with the new curb.",
    "Lower the ceiling in the pantry to clear the new duct.",
    "Open the floor under the stage and carry the new pipe through to the yard.",
    "Switch the roof from slate to steel. Slate would take until the winter.",
    "Take the dance floor out of the job. The club will rent one for the summer.",
    "We need to laminate the cracked beam over the stage before the lift comes.",
    "Stain the deck dark walnut and not clear, so that it goes with the fence.",
    "Replace the permit board at the gate with a larger one, so that everybody can read it.",
])
def test_words_for_work(line):
    assert on_a_form(line) == line


def test_the_work_of_the_base_contract_is_not_the_change():
    base = ["The contract to install the feeders stands.", "The parties entered into an agreement dated March 3, 2024 to construct a library."]
    change = ["The contract is hereby amended to delete the canopy.", "The contract of March 3 is changed to add two doors.", "This change order modifies the contract to add a second door."]
    assert [bool(work_words(line)) for line in base + change] == [False, False, True, True, True]


def test_words_that_mean_no_work():
    lines = [
        "Add $450 to the contract.", "Extend the contract time by 4 days.", "We could not pour the slab.", "Please add it to the May bill.", "Send the signed copy back to us.",
        "The surety agrees to extend its bond.", "Please revise the record drawings.", "We ran the numbers again.", "It covers our cost.", "Line 4 is still open.", "The contract time will be 90 days.",
    ]
    assert [line for line in lines if work_words(line)] == []


@pytest.mark.parametrize("line, following, joined", [
    ("a header of ductile-", "iron pipe", "a header of ductile-iron pipe"),
    ("the instal-", "lation of a pump", "the installation of a pump"),
    ("doors D-3 and D-", "4 stay", "doors D-3 and D-4 stay"),
    ("an existing", "wall", "an existing wall"),
])
def test_lines_joined_after_a_hyphen(line, following, joined):
    assert join_lines(line, following) == joined


# Letters, emails and minutes ----------------------------------------------------

@pytest.mark.parametrize("text, said", [
    ("""\
Dear Ms. Orr,

Thank you for your time last week. We propose to lift the sunken barge at Pier 6 in two pieces and haul it to the upland site. The cutter struck it on May 3 and it is not on the survey.

Our price for this is $8,430.00. We also ask for nine calendar days for change order 5.

Sincerely,
Per Holm
""", "We propose to lift the sunken barge at Pier 6 in two pieces and haul it to the upland site. The cutter struck it on May 3 and it is not on the survey."),
    ("""\
From: Hank Moor
To: Office
Date: May 4, 2025
Subject: CO 6

A few things. CO 6: the client wants the two bathroom doors to swing out so that a wheelchair fits. That means new frames.

$1,465 and no days. Please ring me before we pour the pad.
""", "the client wants the two bathroom doors to swing out so that a wheelchair fits. That means new frames."),
    ("""\
Meeting 31, May 8, 2025
31.2 Schedule: drywall is two days behind.
31.3 Change orders: Change Order 16 was reviewed. The plumber will add shutoff valves on each lab bench so one bench can be worked on alone. $2,345.00, three days.
31.4 Submittals: casework color is due Friday.
""", "The plumber will add shutoff valves on each lab bench so one bench can be worked on alone."),
    ("The board voted for Change Order No. 4 with Pell Paving in the amount of $22,345.00 for milling and repaving the turnaround at the end of Orchard Lane.",
     "milling and repaving the turnaround at the end of Orchard Lane."),
])
def test_the_change_and_its_reason_out_of_a_message(text, said):
    assert read(text).value == said


@pytest.mark.parametrize("chosen", ["[X] Option A   [ ] Option B", "[ ] Option A   [X] Option B"])
def test_one_of_two_options_is_no_description(chosen):
    options = "The joint sealant on level P2 has failed.\n\nOption A: replace the sealant in all 14 joints, $21,350.00\n\nOption B: patch the 5 worst joints, $7,615.00\n\n"
    assert read(f"CHANGE PROPOSAL 9\n\n{options}{chosen}\n").value is None
    under_a_caption = read(f"CHANGE PROPOSAL 9\n\nDescription of change:\n{options}{chosen}\n")
    assert under_a_caption.evidence == "contested"


def test_text_elsewhere_is_doubtful_when_the_caption_was_left_empty():
    text = "The Contractor shall provide all barricades, remove them after the work and patch the pavement."
    assert read(f"{HEAD}Description of change: ____________________\n\n{text}{TAIL}").evidence == "contested"
    assert read(f"{HEAD}Description of change: See Exhibit B\n\n{text}{TAIL}").value is None


def test_a_reason_is_doubtful_when_the_work_was_not_understood():
    table = "Part      Text                                             Price\nA         Swap the clear glass in doors 101 and 114        $1,325.00\n\nWhy: the inspector wrote up both doors in May.\n"
    assert read(f"CHANGE ORDER REQUEST 9\n\n{table}").evidence == "contested"


def test_other_text_about_work_is_no_description():
    texts = [
        "Project: Repair and Repainting of the Hobbs Ferry Water Tower\n\nThis change order: $935.00",
        "Enclosed are two copies of Change Order 2 for $485.00. Please have the owner sign both, keep one and send the other back to us.",
        "Ben, change order 6 is $915.00. The crew finished framing level 2 last week and I would like to get this one paid before we pour level 3.",
        "Change Order 4 is signed. Notify the inspector 48 hours before you start.\n\nAmount: $715.00",
        "The Contractor shall remove all rubbish at the end of each day and repair any damage to the lawn.",
        "We will repair or replace any defective part of this work for one year from the date of completion.",
        "The following is not part of this change order: replace the fence along the creek and paint the gate.",
        "Example: \"Replace 40 feet of gutter because a tree fell on it.\"\n\nDescription of change:\n",
        "Whereas the parties entered into an agreement dated March 3, 2024 to build a new library on Elm Court; and\nWhereas the parties wish to amend that agreement;",
        "Original scope: Build a new library with 14 rooms and a reading garden.",
    ]
    assert [text for text in texts if read(f"CHANGE ORDER\n\n{text}\n").value] == []


@pytest.mark.parametrize("line", [
    "Originally the building had two exits, as required by the code of 1987, and the second one leads to the yard.",
    "Unfortunately the permit office was closed on May 3, so that nobody could pick up the drawings for the stair.",
    "Whereas the tenant found the hall too dark, the owner likes it, so the lamps stay where they have been since 1990.",
])
def test_the_first_word_of_a_sentence_is_not_always_a_verb(line):
    assert work_words(line) == []
    assert read(f"CHANGE ORDER 3\n\n{line}\n").value is None


def test_a_verb_that_is_not_known_is_only_good_for_a_guess():
    said = "We need to laminate the cracked beam over the stage, because the lift comes in June and hangs from it."
    reading = read(f"CHANGE ORDER 3\n\n{said}\n")
    assert (reading.value, reading.evidence) == (said, "contested")


def test_a_guess_from_one_word_is_marked_as_doubtful():
    said = "four trees by the lower ramp are left out of the planting, the ground there is too wet for them in spring"
    reading = read(f"Job: Mill Street Garage, change order 3\n\n{said}\n\n$915.00\n")
    assert (reading.value, reading.evidence) == (said, "contested")


@pytest.mark.parametrize("price", [
    "Add to contract: $14,275.00", "ADD: $14,275.00", "Deduct from the contract sum $1,200.00", "Added to the contract price: $4,100.00", "Credit to owner: $900.00", "Extra: $300.00",
])
def test_a_line_that_only_gives_the_price_is_no_work(price):
    text = f"Change Order 9\nContract MS-1187\nReplace the six panes of clear glass at the lobby with laminated glass.\n{price}\nTime: 5 days\n"
    assert read(text).value == "Replace the six panes of clear glass at the lobby with laminated glass."


def test_work_with_its_price_stays_work():
    assert read("Change Order 9\nContract MS-1187\nAdd two hose bibs at the east wall for $300.00.\n").value.startswith("Add two hose bibs")


def test_a_long_description_is_kept_whole():
    lines = [f"Replace pump {n} and the valve behind it." for n in range(1, 31)]
    assert read(HEAD + "Description of change:\n" + "\n".join(lines) + TAIL).value == " ".join(lines)
