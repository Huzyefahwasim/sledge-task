"""The amount: which of the printed sums is the change, and which way it goes."""

from __future__ import annotations

import time

import pytest

from changeorder import rules
from changeorder.layout import from_text
from changeorder.readers.amount import role_of

TOP = """\
CHANGE ORDER

Project: Mill Street Garage
Contract No.: MS-1187
Change Order No.: 5
Date: June 3, 2025
Description: Replace the two rusted roof drains.

"""


def read(lines: str):
    return rules.read(from_text(f"{TOP}{lines}\n"))


def amount(lines: str) -> float | None:
    return read(lines).fields["amount"].value


# Forms ------------------------------------------------------------------------

COLUMNS = """\
Item                         {}         {}
Roof drains                  $9,400.00
Scaffold not needed                           $1,150.00
Totals                       $9,400.00        $1,150.00"""


@pytest.mark.parametrize("up, down", [("Increase", "Decrease"), ("Add     ", "Deduct  "), ("Extra   ", "Credit  ")])
def test_a_column_for_increases_and_one_for_decreases(up, down):
    table = COLUMNS.format(up, down)
    assert amount(table) == 8250
    assert amount(f"{table}\nNet change                   $8,250.00") == 8250
    assert amount(table.replace("Item", "    ")) == 8250                    # no heading over the first column
    assert amount(COLUMNS.format(down, up)) == -8250


TWO_COLUMNS = """\
CHANGE IN CONTRACT PRICE:                           CHANGE IN CONTRACT TIMES:
Original Contract Price:                            Original Contract Times:
$ 412,000.00                                        Substantial Completion: 180 days
{} of this Change Order:                      {} of this Change Order:
$ 8,250.00                                          Substantial Completion: 12 days
Contract Price incorporating this Change Order:     Contract Times with all approved Change Orders:
{}                                        Substantial Completion: 192 days"""


@pytest.mark.parametrize("way, new, change", [("Increase", "$ 420,250.00", 8250), ("Decrease", "$ 403,750.00", -8250)])
def test_captions_over_the_figures_in_a_form_with_two_columns(way, new, change):
    found = read(TWO_COLUMNS.format(way, way, new))
    assert found.fields["amount"].value == change
    assert found.sums.original == 412000


@pytest.mark.parametrize("lines, amount, evidence", [
    ("Amount: $8,600.00\nQuote amount: $8,450.00", 8600, "label"),
    ("Estimated cost: $7,000.00\nAmount: $8,600.00", 8600, "label"),
    ("Amount: $8,600.00\nCO total to date: $48,200.00", 8600, "label"),
    ("CO total to date: $48,200.00", None, "unread"),
    ("Requested amount: $9,900.00\nAmount: $8,600.00", 8600, "contested"),  # what was asked for may be what was agreed
    ("Amount: $8,600.00\nApproved amount: $8,100.00", 8100, "label"),
    ("Add/Deduct: DEDUCT\nAmount: $8,600.00", -8600, "label"),
    ("Increase or decrease: Increase\nAmount: $8,600.00", 8600, "label"),
])
def test_the_amount_of_the_change_among_other_sums(lines, amount, evidence):
    found = rules.read(from_text(f"CHANGE ORDER No. 5\nProject: Mill Street Garage\n{lines}\n")).fields["amount"]
    assert (found.value, found.evidence) == (amount, evidence)


def test_a_long_run_of_number_words_takes_no_time():
    started = time.perf_counter()
    rules.read(from_text(f"CHANGE ORDER No. 5\nCount off {'one two three four five ' * 8}boxes and pay $500.00 for them.\n"))
    assert time.perf_counter() - started < 5


@pytest.mark.parametrize("line, change", [
    ("[X] Increase [ ] Decrease   Amount: $64,900.00", 64900),
    ("[ ] Increase [X] Decrease   Amount: $64,900.00", -64900),
    ("Contract Price   [X] Increase  [ ] Decrease   Amount: $64,900.00", 64900),
    ("Contract Price   [ ] Increase  [X] Decrease   Amount: $64,900.00", -64900),
    ("The Contractor will make the changes above at this price:   $8,250.00", 8250),
    ("WE AGREE TO MAKE THE CHANGE(S) SPECIFIED ABOVE AT THIS PRICE   $8,250.00", 8250),
    ("Contract sum before this change   $412,000.00\nNet adjustment                      $8,250.00\nContract sum after this change    $420,250.00", 8250),
    ("The Contract Sum is increased by Nineteen Thousand Two Hundred Dollars and No Cents ($19,200.00).", 19200),
    ("The Contract Sum is decreased by Nineteen Thousand Two Hundred Dollars and No Cents ($19,200.00).", -19200),
    ("The Contractor gives a credit of eight thousand two hundred fifty dollars.", -8250),
    ("Credit: Eight Thousand Two Hundred Fifty Dollars and 50/100", -8250.5),
    ("Increase: ____________   Decrease: $8,250.00", -8250),
    ("Increase: $8,250.00   Decrease: ____________", 8250),
    ("Decrease: ____________   Increase: $8,250.00", 8250),
    ("Deduct: ____________   Add: $8,250.00", 8250),
])
def test_wordings_of_the_change(line, change):
    assert amount(line) == change


def test_the_price_with_this_change_in_it_is_the_new_contract_sum():
    line = "Contract Price incorporating this Change Order:   $420,250.00"
    assert (amount(line), read(line).sums.new) == (None, 420250)
    found = read(f"Contract Price prior to this Change Order:   $412,000.00\n{line}").fields["amount"]
    assert (found.value, found.evidence) == (8250, "worked out")


# Rows with a figure in every column ----------------------------------------------

@pytest.mark.parametrize("headings, first, total, change", [
    ("Labor        Material     Total", "$900.00      $2,000.00    $2,900.00", "$1,200.00    $2,200.00    $3,400.00", 3400),
    ("Labor        Material     Amount", "$900.00      $2,000.00    $2,900.00", "$1,200.00    $2,200.00    $3,400.00", 3400),
    ("Old cost     New cost     Increase", "$2,900.00    $3,400.00    $500.00", "$3,400.00    $3,960.00    $560.00", 560),
    ("Submitted    Approved", "$2,900.00    $2,700.00", "$3,400.00    $3,200.00", 3200),
    ("Hours        Cost", "80           $6,200.00", "120          $8,600.00", 8600),
    ("Amount       Contract total", "$2,900.00    $106,900.00", "$3,400.00    $107,400.00", 3400),  # the contract sum runs along beside it
    ("             ", "$900.00      $2,000.00    $2,900.00", "$1,200.00    $2,200.00    $3,400.00", 3400),  # the others add up to it
])
@pytest.mark.parametrize("label", ["Total                   ", "Total of this change    "])
def test_the_total_is_not_the_first_figure_of_its_row(headings, first, total, change, label):
    found = read(f"Item                    {headings}\nRoof drain              {first}\n{label}{total}").fields["amount"]
    assert (found.value, found.rivals) == (change, [])


def test_two_figures_in_a_row_that_nothing_tells_apart_go_to_a_person():
    found = read("Roof drain              $2,900.00    $2,700.00\nTotal                   $3,400.00    $3,200.00").fields["amount"]
    assert (found.evidence, {found.value, *found.rivals}) == ("contested", {3400, 3200})


def test_the_new_price_of_an_item_is_no_contract_sum():
    found = read("""\
Item             Qty    Old amount    New amount    Change to the contract
Roof drain        2      $2,900.00     $3,400.00     $500.00
Leader pipe      40        $500.00       $560.00      $60.00
Net change                                           $560.00""")
    assert (found.fields["amount"].value, found.sums.prior, found.sums.new) == (560, None, None)


# Labels that run over two lines ---------------------------------------------------------

@pytest.mark.parametrize("write", [str, str.upper, str.title])
@pytest.mark.parametrize("above, label, change", [
    ("Contract sum prior to", "this change order", None), ("The contract amount as revised by", "this change order", None), ("The amount of the contract as", "revised by this change", None), ("Total of all orders up to and including", "this change order", None),
    ("The new contract sum including the drains, the pipe and", "this change order", None), ("Retainage held on", "this change order", None), ("Amount paid on", "this order", None), ("Budget left after", "this change order", None),
    ("Amount of", "this change order", 8600), ("The contract sum will be increased by", "this change order in the amount of", 8600), ("The contract sum will be decreased by", "this change order in the amount of", -8600), ("Net deduct by", "this change order", -8600),
    ("The contract sum will be (increased) (decreased) (unchanged) by the work", "in this change order in the amount of", 8600), ("Approved by", "Amount of this change order", 8600), ("Contract sum before:", "Amount of this change order", 8600),
])
def test_a_label_on_two_lines(write, above, label, change):
    assert amount(f"{write(above)}\n{write(label)}   $8,600.00") == change


def test_the_line_above_belongs_to_another_label():
    assert amount("Contract price goes down by   $8,600.00\nIt was $100,000.00 and is now $91,400.00") == -8600
    assert amount("Net credit to the owner for\n\nthis change order   $8,600.00") == 8600        # an empty line ends it
    assert amount("By signing here the parties agree that this change order is the full payment for\nthe work and that all other terms stay the same.\n\nTotal   $8,600.00") == 8600


@pytest.mark.parametrize("lines, change", [
    ("Contract sum prior to\nthis change order\n$100,000.00", None), ("Contract sum prior to\nthis change order: none", None), ("Amount of\nthis change order\n$8,600.00", 8600), ("Amount of\nthis change order: none", 0),
])
def test_a_label_on_two_lines_with_the_figure_below_or_none(lines, change):
    assert amount(lines) == change


# Bare numbers ----------------------------------------------------------------------

@pytest.mark.parametrize("lines, change", [
    ("Before this order   240\nThis order           30\nAfter this order    270", None),   # days, or feet
    ("Before this order   245\nThis order           35\nAfter this order    280", None),
    ("Before this order   96000\nThis order           4500\nAfter this order    100500", 4500),
    ("Total   40   $500.00", 500),
    ("Change order amount   950", 950),
    ("This change order   0", 0),
])
def test_a_number_without_any_sign_of_money(lines, change):
    assert amount(lines) == change


# No price yet, and no change of the price ---------------------------------------------

@pytest.mark.parametrize("line", [
    "Amount of this change order: TBD", "Amount of this change order: price to follow", "Price to follow.", "The cost will follow next week.", "The cost is to be determined.",
    "The cost is not yet known.", "The cost is not yet priced.", "The price is still open.", "Price: OPEN, waiting on the glass quote", "Status of the price: open, needs pricing",
])
def test_a_price_that_is_still_open(line):
    found = read(line).fields["amount"]
    assert (found.value, found.evidence) == (None, "open")


@pytest.mark.parametrize("line", ["Price to follow. An early quote was $8,250.00.", "The cost of this change is not yet known. The sub's quote was $8,250.00."])
def test_an_early_figure_does_not_close_an_open_price(line):
    assert amount(line) is None


@pytest.mark.parametrize("line, change", [
    ("The cost to cut open the wall is $1,150.00.", 1150),
    ("The credit for open web joists is $1,150.00.", -1150),
    ("There is no change to the contract price.", 0),
    ("Cost difference: none", 0),
    ("This change is made at no additional cost.", 0),
    ("The contract price stays the same.", 0),
])
def test_a_price_that_is_not_open(line, change):
    assert amount(line) == change


# Numbers that count something ---------------------------------------------------------------

@pytest.mark.parametrize("line", [
    "This change order adds 1,250 SF of paving.", "This change adds 2,400 linear feet of conduit.", "The work increases the paved area by 1,250 square feet.", "The total is 1,250 tons.", "Deduct 1,250.00 S.F. of paving.",
    "ADD 2,400 LF OF CONDUIT", "Add 1,250 m\u00b2 of paving.", "Add 1,250 pounds of steel.", "Add two hundred pounds of steel.",
    "Total          1,250 SF", "Total          1,250sf", "Net change     1,250 EA", "Net change     1,250 kg", "Total: 1,250 SF",
    "Add 1,250 tiles in the lobby.", "Add 1,500 bricks and 20 bags of mortar.", "Install 250 more tiles in the lobby.", "INSTALL 250 EXTRA TILES", "Put in Room 214 extra outlets.", "Lay 120 more feet of pipe.", "They lay 1200, more rock on both banks.",
])
def test_a_quantity_is_no_amount(line):
    assert amount(line) is None
    assert amount(f"{line}\nAmount: $950.00") == 950


@pytest.mark.parametrize("line", [
    "On June 3, 2025 more rock was found.", "On 06/03/2025 extra was found.", "On 3 June 2025 more was found.", "In 2025 more was found.", "Since June of 2025 more has come in.",
    "1      06/03/2025   Extra footing", "Rev. 06/03/2025 Extra",
])
def test_the_year_of_a_date_is_no_amount(line):
    assert amount(line) is None


@pytest.mark.parametrize("line, change", [
    ("Do it for 450 more.", 450), ("450 more for the larger drains.", 450), ("The larger drains are 450 more than the old ones.", 450), ("The drains cost 450 extra.", 450), ("It is 2000 more for the larger drains.", 2000),
    ("We give 450 back for the gutters.", -450), ("We give the owner 450 credit for the gutters.", -450), ("That makes 950 all in.", 950),
    ("Add 1,250 to the contract.", 1250), ("Our price is 1,250 plus tax.", 1250), ("Our price is 1,250 and we start on Monday.", 1250), ("The price is 1,250 installed.", 1250), ("Our price is $1,250 for 40 SF of tile.", 1250),
    ("The price is 1,250 pounds.", 1250), ("The price is two hundred pounds.", 200), ("Net change     1,250", 1250), ("Net change     1,250 LS", 1250),
])
def test_a_price_without_a_currency_sign(line, change):
    assert amount(line) == change


# Which way it goes -----------------------------------------------------------------------

@pytest.mark.parametrize("line, change", [
    ("The cost to cut the new opening is $1,150.00.", 1150),
    ("The cost to drop the ceiling in the lobby is $1,150.00.", 1150),
    ("The price is to be cut by the owner's share, and the credit is $1,150.00.", -1150),
    ("The price of the reduced pressure valve is $1,150.00.", 1150),
    ("The price for boards to decrease noise in the meeting rooms is $1,150.00.", 1150),
    ("Amount of this change for the noise reduction panels: $1,150.00", 1150),
    ("Total cost of the pressure reducing valve: $1,150.00", 1150),
    ("The credit for the noise reduction panels is $1,150.00.", -1150),
    ("This is a reduction in price of $1,150.00.", -1150),
    ("The price is reduced by $1,150.00.", -1150),
    ("We give you $1,150.00 back.", -1150),
    ("Deduct from the contract sum   $1,150.00", -1150),
    ("Increase in the contract sum (show deductions in brackets)   $1,150.00", 1150),
    ("Amount of this change order: $1,150.00 (no credit is due)", 1150),
    ("Amount of this change for the valve that saves water: $1,150.00", 1150),
])
def test_words_that_are_about_the_price_and_words_that_are_about_the_work(line, change):
    assert amount(line) == change


@pytest.mark.parametrize("asked", ["Amount requested: $9,400.00", "The contractor asked for $9,400.00."])
@pytest.mark.parametrize("granted", ["Approved amount: $8,600.00", "The amount approved is $8,600.00.", "The amount allowed is $8,600.00.", "Negotiated amount: $8,600.00", "The negotiated amount is $8,600.00.", "Settled at $8,600.00.", "Approved for $8,600.00.", "The council approved it at $8,600.00.", "We agreed on $8,600.00."])
def test_what_was_approved_counts_for_more_than_what_was_asked_for(asked, granted):
    assert amount(f"{asked}\n\n{granted}") == 8600


@pytest.mark.parametrize("label", [
    "Total less credit", "Total after credits", "Net total after deductions", "Total cost less salvage", "Total, credit applied", "Total with the credit", "Net change, credits included", "Total (credits deducted)", "Total net of credits",
    "Amount of this change order, less credit for the old drains", "The price of this change, less the credit for the drains, is", "The total price after credits is", "Our price, credit for the drains included, is", "The price of this change, with a credit for the drains, is",
])
def test_a_credit_that_is_in_the_sum_already(label):
    assert amount(f"{label}   $8,600.00") == 8600


@pytest.mark.parametrize("line", [
    "Total credit   $1,300.00", "Net reduction   $1,300.00", "Total less credit:   ($1,300.00)", "Total with credit to the owner of $1,300.00", "This change comes with a credit of $1,300.00.", "We will provide you with a credit of $1,300.00.",
    "Rebate for this change: $1,300.00", "Amount given back by this change: $1,300.00", "Amount taken off by this change order: $1,300.00", "This change removes $1,300.00 from the contract.", "This change saves the owner $1,300.00.",
    "The contract sum is reduced after credits by $1,300.00.", "The amount of this change is less $1,300.00.", "The cost is $1,300.00 less.", "The price is $1,300.00 lower.", "This change is $1,300.00 less than the contract price.",
])
def test_a_credit_that_is_the_sum(line):
    assert amount(line) == -1300


# A list with a total under it ------------------------------------------------------------------

@pytest.mark.parametrize("lines, change", [
    ("Drains   $9,900.00\nCredit   $1,300.00\nTotal   $8,600.00", 8600),
    ("1. Drains   $9,900.00\n2. Credit   $1,300.00\nTotal   $8,600.00", 8600),
    ("Item   Amount\nDrains   9,900.00\nCredit   1,300.00\nTotal   8,600.00", 8600),
    ("Work   $8,000.00\nDeduct   $500.00\nAdd   $1,100.00\nTotal   $8,600.00", 8600),
    ("Credit   $9,000.00\nExtra   $400.00\nTotal   ($8,600.00)", -8600),
    ("Deduct   $9,000.00\nAdd   $400.00\nNet deduct   $8,600.00", -8600),
    ("Drains   $9,900.00\nCredit   $1,300.00\nAmount due   $8,600.00", None),   # not the credit either
    ("Contract sum before this change   $100,000.00\nCredit   $1,300.00\nNew contract sum   $98,700.00", -1300),
    ("Contract   $100,000.00\nCredit   $1,300.00\nTotal   $98,700.00", -1300),
    ("Labor   $500.00\nMaterials   $800.00\nCredit   $1,300.00\nTotal   $1,300.00", -1300),
    ("Credit   $1,300.00\n\nDrains   $700.00\nPipe   $600.00\nTotal   $1,300.00", -1300),
    ("Extra   $1,300.00\n\nPayments so far\nMay   $20,000.00\nJune   $30,000.00\nTotal   $50,000.00", 1300),
])
def test_a_line_of_a_list_and_a_line_that_is_the_whole_change(lines, change):
    assert amount(lines) == change


def test_a_list_that_does_not_add_up_goes_to_a_person():
    reading = read("Drains   $9,900.00\nCredit   $1,300.00\nTotal   $8,900.00").fields["amount"]
    assert reading.evidence == "contested" and set(reading.rivals) | {reading.value} == {8900, -1300}


@pytest.mark.parametrize("over", ["Invoice to", "Paid by", "Requested by", "Reason for", "Submitted to"])
def test_a_name_beside_the_label_above(over):
    """"Invoice to" has its answer beside it and is not the first half of the label under it."""
    assert amount(f"{over:<31}Mill Street Partners\nAmount of this change order    $8,600.00") == 8600


# Another change order ----------------------------------------------------------------------------

@pytest.mark.parametrize("line", [
    "Change Order No. 4 was approved for $2,100.00 in May.", "Change order 4 was a credit of $2,100.00.", "The price of change order 4 was $2,100.00.", "The amount of change order 4 is $2,100.00.", "Change order 4 increased the contract sum by $2,100.00.",
    "In change order 4 we agreed on $2,100.00 for the hatch.", "CO-4 added $2,100.00 to the contract sum.", "Change orders 1 to 4 added $2,100.00.", "We agreed on $2,100.00 for the hatch (change order 4).",
])
def test_the_price_of_an_earlier_change_order(line):
    assert amount(line) is None
    reading = read(f"Amount requested: $8,600.00\n\n{line}").fields["amount"]
    assert reading.value == 8600 and reading.evidence == "label"


@pytest.mark.parametrize("line", [
    "This replaces change order 4 and adds $8,600.00.", "In addition to change order 4, this change adds $8,600.00.", "As with change order 4, the price is $8,600.00.", "After change order 4 was signed we found more rust, and the extra cost is $8,600.00.",
    "Change order 5 was approved for $8,600.00.", "Change order 5 increases the contract sum by $8,600.00.", "This adds $8,600.00 to the contract as revised by change order 4.", "Amount of this change order: $8,600.00",
])
def test_our_price_beside_the_number_of_another_change_order(line):
    assert amount(line) == 8600


# The contract sums, and what goes with them ---------------------------------------------------

@pytest.mark.parametrize("lines, change", [
    ("The contract sum goes from $100,000.00 to $108,600.00.", 8600),
    ("The contract price is raised from $100,000.00 to $108,600.00 for the drains.", 8600),
    ("The contract stands at $100,000.00. This brings the contract to $108,600.00.", 8600),
    ("The contract is $100,000.00 now. The contract becomes $91,400.00 without the drains.", -8600),
    ("The agreement was at $100,000.00. The agreement goes to $108,600.00.", 8600),
    ("The subcontract is at $100,000 today. We give you a credit of $1,300.00 for the lights, and the new contract price is $98,700.", -1300),
    ("Agreement was $100,000.00     Credit ($1,300.00)     Agreement is now $98,700.00", -1300),
    ("Contract sum\nBefore this change   $20,000.00\nAfter this change   $11,400.00", -8600),
    ("Allowance for unforeseen conditions\nBefore this change   $20,000.00\nAfter this change   $11,400.00", None),  # another pot of money
    ("The contract sum is $100,000.00.", None),
    ("The new contract sum is $108,600.00.", None),
    ("Amount of this change:          Contract price: $450,000.00", None),
    ("The amount of the contract as\nrevised by this change   $108,600.00", None),
    ("Less laminate top in the original price   -$1,050.00\nNet change   -$1,050.00", -1050),
])
def test_the_contract_sum_is_not_the_change(lines, change):
    assert amount(lines) == change


@pytest.mark.parametrize("line", [
    "Contract price: none", "Contract sum: no change", "Contract sum     No change", "Price: unchanged", "Cost difference: nil", "Cost: not changed", "Contract price stays the same", "Amount of this change order: none", "Net change: nil",
    "Increase in the contract sum: zero", "Change in contract price     no change",
])
def test_words_for_a_price_that_stays(line):
    assert amount(line) == 0


@pytest.mark.parametrize("lines, change", [
    ("Amount of this change order\n$8,600.00", 8600), ("Amount of this change order:\n8,600.00", 8600), ("Amount of this change order\nRoof drains   $8,600.00", None), ("Amount of this change order\nThe drains are $8,600.00 in all, with the pipe", None),
    ("9. Labor   $1,000.00\n10. Total cost   $8,600.00", 8600), ("12) Net change   $8,600.00", 8600),
])
def test_a_figure_below_its_label_and_a_label_with_a_number(lines, change):
    assert amount(lines) == change


# A range, and a sum that is still to be worked out ---------------------------------------------------

@pytest.mark.parametrize("figures", [
    "$8,600.00 to $9,400.00", "$8,600.00 - $9,400.00", "$8,600.00-$9,400.00", "$8,600.00 or $9,400.00", "from $8,600.00 to $9,400.00", "between $8,600.00 and $9,400.00", "$8,600.00 up to a maximum of $9,400.00",
    "at least $8,600.00", "no less than $8,600.00", "a minimum of $8,600.00", "$8,600.00 or more", "$8,600.00 and up", "$8,200.00 plus $400.00 for tax", "$9,900.00 less $1,300.00",
])
@pytest.mark.parametrize("line", ["Amount of this change order: {}", "Amount of this change order   {}", "The price of this change is {}.", "The extra cost is {}."])
def test_a_range_is_no_price_yet(line, figures):
    assert amount(line.format(figures)) is None


@pytest.mark.parametrize("lines", [
    "Add $8,600.00 to $100,000.00.", "This change adds $8,600.00 to $100,000.00 for a new contract sum of $108,600.00.", "The price of this change is $8,600.00 or $4,300.00 per drain.", "The price of this change is $8,600.00 (or $4,300.00 each).",
    "Amount of this change order: up to $8,600.00", "The cost of this change shall not be more than $8,600.00.", "The price for 2 to 3 drains is $8,600.00.", "Amount of this change order: $8,600.00 for 2 to 3 drains",
    "Amount of this change order: $8,600.00\n\nWe first thought of a price between $8,600.00 and $9,400.00.",
])
def test_two_figures_that_are_no_range(lines):
    assert amount(lines) == 8600


@pytest.mark.parametrize("line, change", [
    ("Net change: 9,900.00 - 1,300.00 = 8,600.00", 8600), ("Net change: 1,300.00 - 9,900.00 = -8,600.00", -8600), ("Net change: $9,900.00 less $1,300.00 = $8,600.00", 8600),
    ("Amount of this change order: 2 x $4,300.00 = $8,600.00", 8600), ("Amount of this change order: 230 sf at 20.00 = 4,600.00", 4600), ("Net change: 9,900.00 - 1,300.00", None), ("Amount: $8,200.00 + $400.00 tax", None),
])
def test_the_result_of_a_calculation(line, change):
    assert amount(line) == change


# The words next to a figure ----------------------------------------------------------------

@pytest.mark.parametrize("role, labels", [
    ("this", "amount of this change order | net change | change order amount | increase in the contract sum | total credit | add to the contract price | net adjustment | cost impact | price approved | amount quote | "
             "revised price for this change | cost difference | proposed amount | additional cost | contract amount requested by this change order"),
    ("original", "original contract sum | original contract price | award amount | base bid | contract value at signing"),
    ("previous", "previous change orders | prior changes | approved changes to date | change orders 1 to 4 | net change by earlier change orders | variation before this one | changes to date | other amendments"),
    ("prior", "contract sum before this change order | contract price prior to this change | current contract amount | contract price with approved changes to date | existing contract value | previous contract sum | old contract price"),
    ("new", "new contract sum | contract sum including this change order | revised contract amount | total contract price | contract price incorporating this change order | contract sum after this change | "
            "contract price with this change | adjusted contract value | the contract price becomes"),
    ("part", "labor | materials | overhead and profit | sub total | bond"),
    ("total", "total | grand total | total cost | our price"),
    ("other", "liquidated damages | retainage | contingency | budget amount | permit value | total square feet | engineers estimate"),
    (None, "contract time before this change order | days added by this change order | roof drains"),
])
def test_the_part_a_figure_plays(role, labels):
    assert {label: role_of(label.strip(), "5") for label in labels.split("|")} == dict.fromkeys(labels.split("|"), role)


@pytest.mark.parametrize("label, role", [
    ("contract price with change orders 1 to 5", "new"), ("contract price with change orders 1 to 4", "prior"), ("change order 5", "this"), ("change order 4", None), ("co5-1", None), ("co1-4", "previous"),
])
def test_our_own_number_in_a_label(label, role):
    assert role_of(label, "5") == role


# "NO." and "CHANGE" side by side ------------------------------------------------------

@pytest.mark.parametrize("heading", [
    "CONTRACT NO.          CHANGE ORDER NO.          DATE", "CONTRACT NO. | CHANGE ORDER NO. | DATE", "CONTRACT NUMBER       CHANGE ORDER NUMBER       DATE",
    "Agreement No.         Change Order No.          Date", "CONTRACT NO.          CHANGE NO.                DATE", "CONTRACT NO.          CHANGE REQUEST NO.        DATE",
])
@pytest.mark.parametrize("price, value", [("Cost:      $4,860.00", 4860), ("Amount of this change:    $4,860.00", 4860), ("See the attached proposal for the price.", None)])
def test_a_heading_with_two_numbers_does_not_say_that_nothing_changes(heading, price, value):
    row = "D4-20817 | 12 | 06/18/2025" if "|" in heading else "D4-20817              12                        06/18/2025"
    form = f"CHANGE ORDER\n\nPROJECT NAME\nHollow Oak Bridge\n\n{heading}\n{row}\n\nDescription of change:\nReplace the west bearing pads because they are cracked.\n\n{price}\n"
    assert rules.read(from_text(form)).fields["amount"].value == value


@pytest.mark.parametrize("line, value", [
    ("Value of change: $37,450.00", 37450), ("Value of this change: $37,450.00", 37450), ("Additional charge for this work: $4,860.00", 4860), ("Extra price: $4,860.00", 4860),
    ("Effect on Contract Price: No change", 0), ("Effect on Contract Price:   $4,860.00", 4860), ("Impact on contract sum: none", 0),
    ("CHANGE IN CONTRACT PRICE\nNone", 0), ("CHANGE IN CONTRACT PRICE\nNo change", 0), ("CHANGE IN CONTRACT PRICE\n$4,860.00", 4860), ("Change in contract price: None", 0),
])
def test_more_ways_to_print_the_price(line, value):
    assert read(line).fields["amount"].value == value


@pytest.mark.parametrize("line, value", [
    ("Amount of this change:   CR 1,250.00", -1250), ("Amount of this change:   CR $1,250.00", -1250), ("Amount of this change:   1,250.00 CR", -1250),
    ("Lump sum price: $1,250.00", 1250), ("Contract increase: $1,250.00", 1250), ("Contract decrease: $1,250.00", -1250), ("This work costs $1,250.00.", 1250), ("We will do this for $1,250.00.", 1250),
])
def test_a_credit_in_front_and_more_words_for_the_price(line, value):
    assert read(line).fields["amount"].value == value


def test_nothing_on_the_line_below_belongs_to_the_line_below():
    assert read("Change in contract price:   To be determined\nChange in contract time:    None").fields["amount"].value is None
