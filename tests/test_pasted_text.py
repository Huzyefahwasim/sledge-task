"""Pasted text without the layout of a form, and the numbers of contracts and change orders in it."""

from __future__ import annotations

import json

import pytest
from conftest import FORM

from changeorder import rules
from changeorder.exports import json_to_form
from changeorder.layout import from_text
from changeorder.pasted import align_rows
from changeorder.pipeline import extract


def read(text: str) -> dict:
    return {name: reading.value for name, reading in rules.read(from_text(text)).fields.items()}


# JSON from another program ------------------------------------------------------

EXPORT = {
    "exportedAt": "2025-06-20T08:15:00Z",
    "project": {"id": 4471, "title": "Mill Street Garage", "city": "Harlow"},
    "contract": {"no": "MS-1187", "dated": "2024-11-04", "contractor": "Hollis Paving Company"},
    "co": {
        "no": "005",
        "dated": "2025-06-03",
        "state": "Approved",
        "originator": {"name": "Dana Whitlock", "company": "City of Harlow"},
        "description": "Replace the two rusted roof drains over the north stair.",
        "netChange": {"amount": 8600, "currency": "USD"},
        "daysAdded": 3,
        "items": [{"desc": "Roof drain", "qty": 2, "amt": 5200}, {"desc": "Labor", "qty": 16, "amt": 3400}],
    },
}


def test_every_field_of_a_nested_export():
    assert read(json.dumps(EXPORT, indent=2)) == read(json.dumps(EXPORT)) == read(json.dumps(json.dumps(EXPORT))) == {
        "project_name": "Mill Street Garage", "contract_number": "MS-1187", "change_order_number": "5", "date": "2025-06-03", "requested_by": "Dana Whitlock",
        "description": "Replace the two rusted roof drains over the north stair.", "amount": 8600, "schedule_impact_days": 3, "approval_status": "approved",
    }


@pytest.mark.parametrize("data, lines", [
    ({"contract": {"no": "MS-1187", "city": "Harlow"}, "a": 1, "b": 2}, ["Contract no: MS-1187", "Contract city: Harlow", "A:    1", "B:    2"]),
    ({"data": {"changeOrder": {"number": "7", "scope": "Move the gate."}}, "ok": True}, ["CHANGE ORDER", "Change order number:    7", "Scope: Move the gate.", "Ok: yes"]),
    ({"originator": {"name": "Dana Whitlock"}, "tags": ["roof", "drain"], "note": None}, ["Originator: Dana Whitlock", "Tags: roof, drain", "Note:    "]),
    ({"net": 98000.5, "days": 3.0, "extension": {"value": 2, "unit": "weeks"}}, ["Net:    98000.50", "Days:    3", "Extension value: 2 weeks", "Extension unit: weeks"]),
    ({"status": "APPROVED", "date": "2025-06-03", "co_no": 5}, ["CHANGE ORDER", "Co no:    5", "Date: 2025-06-03", "Status: APPROVED"]),
    ({"permit": {"date_issued": "2024-11-20", "status": "Open"}, "a": 1}, ["Permit as of: 2024-11-20", "Permit state: Open", "A:    1"]),
    ({"quote": {"amount": 8450, "by": "Rex Hollis"}, "contract": {"days": 240}}, ["Quotation amount:    8450", "Quotation person: Rex Hollis", "Days in the contract:    240"]),
    ({"photos": [{"file": "a.jpg"}, {"file": "b.jpg"}], "a": 1, "b": 2}, ["A:    1", "B:    2", "", "\fLog", "Log of photos (file)", "| Log of photos 1: | a.jpg |", "| Log of photos 2: | b.jpg |"]),
    ({"items": [{"desc": "Drain", "amt": 5200}, {"desc": "Labor", "amt": 3400}], "x": 1, "y": 2}, ["X:    1", "Y:    2", "Items (desc, amt)", "| Drain | 5200 |", "| Labor | 3400 |"]),
    ({"items": [{"qty": 2, "unit": "ea", "amount": 5200}, {"qty": 40, "unit": "lf", "amount": 900}], "x": 1, "y": 2}, ["X:    1", "Y:    2", "Items (qty, unit, amount)", "| 2 ea | ea | 5200 |", "| 40 lf | lf | 900 |"]),
])
def test_keys_become_labels(data, lines):
    form, whole = json_to_form(json.dumps(data))
    assert (form.strip("\n").split("\n"), whole) == (lines, True)


EARLIER = [
    {"no": "003", "dated": "2025-03-14", "state": "Rejected", "amount": 3550, "days": 5, "originator": "Lea Ortiz"},
    {"no": "004", "dated": "2025-04-02", "state": "Void", "amount": 900, "days": 1, "originator": "Lea Ortiz"},
]


@pytest.mark.parametrize("others", [{"previous_orders": EARLIER}, {"change_orders": EARLIER}, {"previous_change_order": EARLIER[1]}])
def test_other_change_orders_in_an_export_are_left_alone(others):
    assert read(json.dumps({**others, **EXPORT})) == read(json.dumps({**EXPORT, **others})) == read(json.dumps(EXPORT))


@pytest.mark.parametrize("other", [
    {"permit": {"no": "P-88", "issued": "2024-11-20", "status": "Approved", "fee": 450}},
    {"contract": {"date": "2024-11-04", "days": 240, "sum": 412000, "status": "Approved"}},
    {"quote": {"no": "Q-55", "date": "2025-05-28", "amount": 8450, "valid_days": 30}},
    {"export": {"date": "2025-07-02", "by": "Rex Hollis"}},
    {"owner": {"name": "City of Harlow", "by": "Theo Marsh", "status": "Pending"}},
    {"approvals": {"contractor": {"status": "Approved", "by": "Rex Hollis", "date": "2025-06-09"}, "owner": {"status": "Rejected", "by": "Theo Marsh"}}},
    {"approvals": [{"role": "Contractor", "name": "Rex Hollis", "status": "Approved", "date": "2025-06-09"}, {"role": "Owner", "name": "Theo Marsh", "status": "Pending"}]},
    {"contractor_approved": True, "owner_approved": False},
    {"status_history": ["Draft", "Approved", "VOID"]},
    {"photos": [{"file": "roof.jpg", "date": "2025-05-20"}]},
    {"comments": [{"text": "Rex asked for 9 days."}, {"text": "Fine."}, {"text": "APPROVED"}, {"text": "CHANGE ORDER NO. 7"}, {"text": "Status: Void"}]},
])
def test_a_date_or_a_decision_about_something_else_is_not_ours(other):
    found = read(json.dumps({"project": "Mill Street Garage", "co_no": "5", "description": "Replace the two rusted roof drains.", **other}))
    assert found["change_order_number"] == "5" and [found[name] for name in ("date", "amount", "schedule_impact_days", "approval_status")] == [None] * 4


def test_a_change_order_request_in_an_export():
    found = read(json.dumps({"job_name": "Mill Street Garage", "cor": {"num": "7", "issued_on": "2025-06-03", "cost": 8600.0, "time_extension": {"value": 2, "unit": "weeks"}, "state": "PENDING_REVIEW"}}))
    assert (found["change_order_number"], found["date"], found["amount"], found["schedule_impact_days"], found["approval_status"]) == ("COR 7", "2025-06-03", 8600, 14, "pending")


def test_the_saved_fields_of_a_form_read_like_the_form():
    form = {"Contract No.": "MS-1187", "Change Order #": "5", "Requested By": "Dana Whitlock", "Company": "Hollis Paving Company", "Amount of this Change Order": "$8,600.00", "Days Added": 3}
    fields = [{"label": label, "type": "text", "value": value} for label, value in form.items()]
    assert json_to_form(json.dumps({"form_id": 12, "fields": fields})) == json_to_form(json.dumps({"form_id": 12, **form}))
    assert read(json.dumps(fields)) == read(json.dumps(form)) and read(json.dumps(form))["change_order_number"] == "5"


def test_an_empty_signature_in_an_export_is_still_to_come():
    assert read(json.dumps({"co_no": "5", "signatures": {"contractor": "Rex Hollis", "owner": None}}))["approval_status"] == "pending"


def test_text_behind_an_export_is_not_lost_in_its_log():
    result = extract(from_text(json.dumps({**EXPORT, "previous_orders": EARLIER}) + "\n\nThe board rejected change order no. 5 on June 12, 2025.\n"))
    assert "approval_status" in " ".join(result.reasons)


def test_not_approved_yet_is_not_a_refusal():
    assert "Approved: false" in json_to_form(json.dumps({"no": "5", "approved": False, "urgent": False}))[0].split("\n")


def test_text_around_the_json_stays():
    text, whole = json_to_form("Hi Rex,\n\nhere is the export:\n\n" + json.dumps(EXPORT, indent=2) + "\n\nThanks,\nTheo\n")
    assert whole and text.startswith("Hi Rex,\n\nhere is the export:\n") and text.endswith("\nThanks,\nTheo\n") and "Contract no: MS-1187" in text


@pytest.mark.parametrize("damaged", [
    json.dumps(EXPORT, indent=2)[:-330],  # breaks off in the list of items
    json.dumps(EXPORT, indent=2)[40:],    # starts too late
    json.dumps(EXPORT, indent=2).replace('"daysAdded": 3,', '"daysAdded": 3'),
])
def test_damaged_json_is_read_as_far_as_it_goes(damaged):
    result = extract(from_text(damaged))
    assert (result.record["contract_number"]["value"], result.record["change_order_number"]["value"]) == ("MS-1187", "5")
    assert result.record["needs_review"] and any("cut off or damaged" in reason for reason in result.reasons)


def test_a_figure_at_the_very_end_may_have_lost_its_last_digits():
    form, whole = json_to_form('{"co": {"no": "005", "state": "Approved", "net_change_amount": 86')
    assert (form.strip("\n").split("\n"), whole) == (["CHANGE ORDER", "Co no:    005", "Change order status: Approved"], False)


@pytest.mark.parametrize("text", [
    "[" * 1000, '{"a": ' * 200, '{"a": [' * 200 + "1", "[1, 2, 3]", '"only a string"', "[]", "{}", "null", '{"no": ' + "9" * 5000 + ', "date": null, "x": -1e999}', '{"a": "\\ud800", "b": NaN, "c": {}}',
    '{"": "", "b": [[], {}], "c": [null]}', "[" + ", ".join('{"k%d": 1}' % i for i in range(100)) + "]",
])
def test_odd_json_does_no_harm(text):
    assert all(extract(from_text(text)).record[name]["value"] is None for name in ("project_name", "contract_number", "change_order_number", "date", "requested_by", "amount"))


@pytest.mark.parametrize("text", ["[" * 100_000, '{"a": ' * 50_000, '{"a": [' * 50_000 + "1"])
def test_json_that_is_nested_without_end_stays_as_it_is(text):
    assert json_to_form(text)[0] == text


@pytest.mark.parametrize("text", [FORM, 'He said "note: 5" and "date": he was not sure.', "| Item | Amount |\n| Drain | $5,200.00 |\n"])
def test_other_text_is_not_touched(text):
    assert json_to_form(text) == (text, True) and align_rows(text.split("\n")) == text.split("\n")


# Lines out of a spreadsheet ------------------------------------------------------

@pytest.mark.parametrize("export", [
    'Project,Contract No,Change Order No,Date,Description,Amount\nMill Street Garage,MS-1187,5,06/03/2025,Replace two roof drains,"$8,600.00"\n',
    "Project,Contract No,Change Order No,Date,Description,Amount\nMill Street Garage,MS-1187,5,06/03/2025,Replace two roof drains,$8,600.00\n",
    "Project;Contract No;Change Order No;Date;Description;Amount\nMill Street Garage;MS-1187;5;06/03/2025;Replace two roof drains;$8,600.00\n",
    "Project\tContract No\tChange Order No\tDate\tDescription\tAmount\nMill Street Garage\tMS-1187\t5\t06/03/2025\tReplace two roof drains\t$8,600.00\n",
])
def test_one_record_out_of_a_spreadsheet(export):
    found = read(export)
    assert (found["project_name"], found["contract_number"], found["change_order_number"]) == ("Mill Street Garage", "MS-1187", "5")
    assert (found["date"], found["description"], found["amount"]) == ("2025-06-03", "Replace two roof drains", 8600)


def test_a_sum_is_not_cut_at_its_comma():
    items = "".join(f"Item {n}, drain, north stair, $1,{n}00.00\n" for n in range(1, 7))
    assert [row.cells[-1].text for row in from_text(items).pages[0].rows] == [f"$1,{n}00.00" for n in range(1, 7)]


# A row of labels over a row of values --------------------------------------------

HEADINGS = "Project Name Contract No. Change Order No. Date"
COPIED = f"""\
HARLOW PARKING AUTHORITY
CHANGE ORDER
{HEADINGS}
Mill Street Garage MS-1187 4 06/03/2025
Requested By Contract Date Days Added
Dana Whitlock 11/04/2024 3
Description of Change
Replace the two rusted roof drains over the north stair. Water stands on the slab.
Original Contract Sum Previous Change Orders This Change Order New Contract Sum
$412,000.00 $3,550.00 $8,600.00 $424,150.00
Contractor Signature Date Owner Signature Date
/s/ Rex Hollis 06/09/2025 /s/ Theo Marsh 06/10/2025
"""


@pytest.mark.parametrize("text", [COPIED, COPIED.replace("\n", "\n\n"), COPIED.replace("\n", " \r\n")])
def test_a_form_copied_with_single_spaces(text):
    found = read(text)
    assert (found["project_name"], found["contract_number"], found["change_order_number"], found["date"]) == ("Mill Street Garage", "MS-1187", "4", "2025-06-03")
    assert (found["requested_by"], found["amount"], found["schedule_impact_days"], found["approval_status"]) == ("Dana Whitlock", 8600, 3, "approved")


@pytest.mark.parametrize("labels, values, cells", [
    (HEADINGS, "Mill Street Garage Phase 2 MS-1187 CO 4 June 3, 2025", ["Mill Street Garage Phase 2", "MS-1187", "CO 4", "June 3, 2025"]),
    ("PROJECT NAME: CONTRACT #: CO #: DATE:", "MILL STREET GARAGE MS-1187 N/A 06/03/2025", ["MILL STREET GARAGE", "MS-1187", "N/A", "06/03/2025"]),
    ("Requested By Days Added Status", "Dana de la Cruz 3 Approved", ["Dana de la Cruz", "3", "Approved"]),
    (HEADINGS, "I-95 Overlay MS-1187 4 06/03/2025", ["I-95 Overlay", "MS-1187", "4", "06/03/2025"]),
    ("Change Order No. Amount Days", "4 ($8,600.00) 3", ["4", "($8,600.00)", "3"]),
])
def test_values_that_can_only_be_divided_in_one_way(labels, values, cells):
    assert [line.partition(":    ")[2] for line in align_rows([labels, values])] == cells


@pytest.mark.parametrize("labels, values", [
    (HEADINGS, "Pier 7 4 06/03/2025"),                        # "Pier 7" or "Pier"
    (HEADINGS, "Mill Street Garage 1187 4 06/03/2025"),       # the name can end in a number
    (HEADINGS, "Mill Street Garage MS-1187 06/03/2025"),      # no telling which number is missing
    (HEADINGS, "See the attached sheet for all of this."),
    ("Original Contract Sum Previous Change Orders This Change Order New Contract Sum", "$412,000.00 $8,600.00 $420,600.00"),
    ("Contractor Owner Date", "Dana Whitlock Theo Marsh 06/03/2025"),
    ("Date Change Order No. Contractor", "06/03/2025 H2O Pumps LLC"),  # not number H2O of a company called Pumps
    ("Change Order No. Contractor Date", "4 Seasons Roofing 06/03/2025"),
    ("Item Description Qty Amount", "1 Roof drain 2 $5,200.00"),
    ("Contract No. Date", "MS-1187 06/03/2025"),
])
def test_values_that_can_be_divided_in_more_ways_stay_in_one_piece(labels, values):
    assert align_rows([labels, values]) == [labels, values]


@pytest.mark.parametrize("lines", [
    ["CO No. Date Amount", "1 01/14/2025 $2,350.00", "2 02/20/2025 ($900.00)"],
    ["CO No. Date Amount", "1 01/14/2025 $2,350.00", "Total $2,350.00"],
    ["Previous Change Orders", "CO No. Date Amount", "1 01/14/2025 $2,350.00"],
])
def test_a_list_of_earlier_change_orders_is_not_the_top_of_a_form(lines):
    assert align_rows(lines) == lines


def test_only_the_figures_count_where_a_name_stands_beside_a_name():
    labels, values = "Contractor Requested By Days Added", "Hollis Paving Company Dana Whitlock 3"
    assert align_rows([labels, values]) == [labels, values, "Days Added:    3"]
    assert align_rows(["Date Requested By Project Name", "06/03/2025 Dana de la Cruz Mill Street Garage"])[2:] == ["Date:    06/03/2025"]
    found = read(COPIED.replace("Requested By Contract Date Days Added\nDana Whitlock 11/04/2024 3", f"{labels}\n{values}"))
    assert (found["requested_by"], found["schedule_impact_days"], found["change_order_number"]) == (None, 3, "4")


def test_a_name_that_goes_on_in_the_next_line_is_not_cut_short():
    lines, figures = [HEADINGS, "Mill Street Parking MS-1187 4 06/03/2025"], ["Contract No.:    MS-1187", "Change Order No.:    4", "Date:    06/03/2025"]
    assert align_rows([*lines, "Garage Phase 2"]) == [*lines, *figures, "Garage Phase 2"]
    assert align_rows([*lines, "", "Garage Phase 2"]) == ["Project Name:    Mill Street Parking", *figures, "", "Garage Phase 2"]


# Numbers of contracts and change orders --------------------------------------------

REST = """
Project: Mill Street Garage
Date: June 3, 2025
Requested by: Dana Whitlock
Description: Replace the two rusted roof drains over the stair.
Amount of this change order: $8,600.00
Contract time: add 3 days
"""


@pytest.mark.parametrize("lines, number", [
    ("1. CONTRACT ID CODE     J\n10A. MODIFICATION OF CONTRACT/ORDER NO.\nX     W5170K-24-C-0033", "W5170K-24-C-0033"),
    ("1. CONTRACT ID CODE     PAGE OF PAGES\n1                       3\n10A. MODIFICATION OF CONTRACT/ORDER NO.\nX W5170K-24-C-0033", "W5170K-24-C-0033"),
    ("CONTRACT NO.:     [X]     W5170K-24-C-0033", "W5170K-24-C-0033"),
    ("CONTRACT NO.:     X", None),
    ("1. CONTRACT ID CODE     J", None),
    ("Contract/Job #: 22-1408", "22-1408"),
    ("Contract/Job No.     22-1408", "22-1408"),
    ("Job No.: 22-1408", None),
])
def test_what_stands_between_the_label_and_the_number_of_a_contract(lines, number):
    assert read(f"CHANGE ORDER No. 5\n{lines}\n{REST}")["contract_number"] == number


@pytest.mark.parametrize("line, number", [
    ("PCO No. 014", "PCO 014"),
    ("COR # 7", "COR 7"),
    ("CO Request No. 12", "12"),
    ("CO Request: 12", "12"),
    ("This is our CO Request No. 12 for the drains.", "12"),
    ("Per your CO request 12 outlets were added.", None),
    ("CHANGE ORDER REQUEST (COR) NO. 12", "COR 12"),
    ("Re: Harlow Creek Pump Station, Contract HC-2023-17, Change Order No. 4", "4"),
])
def test_what_stands_around_the_number_of_a_change_order(line, number):
    assert read(f"{line}\n{REST}")["change_order_number"] == number


@pytest.mark.parametrize("earlier", ["Change Order No. 1: $2,350.00", "Change Order No. 1     $2,350.00", "CO No. 1: ($2,350.00)"])
def test_a_number_in_the_list_of_sums_does_not_put_ours_in_doubt(earlier):
    reading = rules.read(from_text(f"Change Order No.: 2\n{REST}\nOriginal contract sum: $48,000.00\n{earlier}\nContract sum to date: $50,350.00\n")).fields["change_order_number"]
    assert (reading.value, reading.evidence, reading.rivals) == ("2", "label", [])


def test_a_number_beside_a_sum_is_ours_when_there_is_no_other():
    assert read(f"CHANGE ORDER\n{REST}\nOriginal contract sum: $48,000.00\nChange Order No. 4: $8,600.00\nNew contract sum: $56,600.00\n")["change_order_number"] == "4"
