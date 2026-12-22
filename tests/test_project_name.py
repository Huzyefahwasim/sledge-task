"""The name of the project, and values that go on in the next line."""

from __future__ import annotations

import pytest

from changeorder import rules
from changeorder.layout import from_text
from changeorder.pipeline import extract

REST = "Contract No.: MS-1187\nChange Order No.: 5\nDate: June 3, 2025\nRequested by: Dana Whitlock\nDescription: Replace the two rusted roof drains over the stair.\n"


def fields(text: str) -> dict:
    return rules.read(from_text(text)).fields


def name_in(lines: str, rest: str = REST) -> str | None:
    """The name of the project on a form that starts with these lines."""
    return fields(f"CHANGE ORDER\n\n{lines}\n{rest}")["project_name"].value


# Values that go on in the next line -----------------------------------------------

@pytest.mark.parametrize("lines, name", [
    ("Project: Harlow Creek Pump Station Filter     Grant No.: 55-0172\nReplacement", "Harlow Creek Pump Station Filter Replacement"),
    ("Project: Harlow Creek Pump Station\n         Filter Replacement", "Harlow Creek Pump Station Filter Replacement"),
    ("Project Name:   Harlow Creek Pump Station\n                Filter Replacement", "Harlow Creek Pump Station Filter Replacement"),
    ("Project Name:   Fern Street Bridge Deck and Approach    Grant:   55-0172\n                Widening                                County:  Harlow", "Fern Street Bridge Deck and Approach Widening"),
    ("Project:                      Contractor:\nHarlow Library Roof           Bell Builders\nReplacement                   4 Mill Street", "Harlow Library Roof Replacement"),
    ("Project:  Harlow Library Roof and\n          Window Replacement", "Harlow Library Roof and Window Replacement"),
    ("Project:  Harlow Elementary School\n          Addition", "Harlow Elementary School Addition"),
])
def test_a_name_goes_on_in_the_next_line(lines, name):
    assert name_in(lines) == name


@pytest.mark.parametrize("under", [
    "12 Church Street", "Church Street, Harlow", "Harlow, Vermont 05999", "Bell Ridge Builders, Inc.", "City of Harlow", "Harlow Public Library Board",
    "our subcontract 0417-B", "Attn: Bo Diaz", "Owner: Harlow Schools", "TBD", "[ ] Phase 1", "Install two roof drains",
])
def test_the_next_thing_on_the_form_is_not_part_of_the_name(under):
    assert name_in(f"Project:      Mill Street Garage Repairs\n              {under}") == "Mill Street Garage Repairs"


def test_a_line_that_would_have_fitted_above_is_not_part_of_the_name():
    assert name_in("Project:   Mill Street Garage\n           Level 2\nOwner:     Harlow Parking and Public Transit Partnership") == "Mill Street Garage"


@pytest.mark.parametrize("line, field, value", [
    ("Contract No.:   MS-2025-\n                1187", "contract_number", "MS-2025-1187"),
    ("Contract No.:   MS-2025\n                1187", "contract_number", "MS-2025"),
    ("Requested by:   Bell Ridge\n                Constructors, Inc.", "requested_by", "Bell Ridge Constructors, Inc."),
    ("Requested by:   Dana Whitlock\n                Ridgeline Constructors, Inc.", "requested_by", "Dana Whitlock"),
    ("Requested by:   Dana Whitlock\n                Engineering Department", "requested_by", "Dana Whitlock"),
    ("Date:   June 3,\n        2025", "date", "2025-06-03"),
])
def test_other_values_that_go_on_in_the_next_line(line, field, value):
    assert fields(f"CHANGE ORDER\n\nProject: Mill Street Garage\n{line}\n")[field].value == value


def test_a_number_that_breaks_behind_its_hyphen_in_a_sentence():
    text = "CHANGE ORDER No. 5\n\nThe Agreement between the Owner and the Constructor dated March 2, 2024, Agreement No. 31-\n2206-GC, is changed as described below. Nothing else in it changes.\n"
    assert fields(text)["contract_number"].value == "31-2206-GC"


def test_the_caption_of_the_next_row_is_no_answer():
    found = fields("CHANGE ORDER No. 5\n\nVendor: 5120           Requested By:\nJob: Mill Street Garage    Retainage:      5.00 %\n")
    assert found["requested_by"].value is None


def test_a_label_that_a_narrow_column_broke_in_two():
    found = fields("CHANGE ORDER\n\nProject Name:       Mill Street Garage\nDate of             June 3, 2025\nChange Order:\nChange Requested    Dana Whitlock\nby:\n")
    assert (found["date"].value, found["requested_by"].value) == ("2025-06-03", "Dana Whitlock")


def test_two_labels_with_an_answer_each_are_not_one_broken_label():
    found = fields("CHANGE ORDER\n\nProject         Mill Street Garage\nRequested by:   Dana Whitlock\nDate:           June 3, 2025\n")
    assert (found["project_name"].value, found["requested_by"].value) == ("Mill Street Garage", "Dana Whitlock")


# Captions -------------------------------------------------------------------------

@pytest.mark.parametrize("lines, name", [
    ("PROJECT:\n(name, address)\n   Roof and Chimney Restoration\n   Harlow Town Library\n   12 Church Street\n   Harlow, Vermont 05999", "Roof and Chimney Restoration, Harlow Town Library"),
    ("PROJECT: (Name and address)\nHarlow Elementary School\nAddition\n12 Church Street\nHarlow, VT 05999", "Harlow Elementary School Addition"),
    ("PROJECT (name and address):\n   Harlow Library\n   12 Church Street", "Harlow Library"),
    ("PROJECT:\n(name, address)\n", None),
])
def test_a_caption_that_asks_for_the_address_as_well(lines, name):
    assert name_in(lines) == name


@pytest.mark.parametrize("caption", ["JOB NAME / LOCATION\n", "JOB NAME / LOCATION   ", "PROJECT NAME / NO.:   ", "Project Name and Address:   "])
def test_double_captions(caption):
    found = fields(f"CHANGE ORDER\n\n{caption}Bell House Porch and Stair Rebuild\n{REST}")["project_name"]
    assert found.value == "Bell House Porch and Stair Rebuild"
    assert found.evidence in ("label", "confirmed")


def test_the_heading_of_the_next_column_is_not_the_name():
    lines = "PROJECT                              CCO NO. / SUPPL.    CATEGORY CODE\nRoute 12 Culvert Repairs at Fern     14 / 2              QRSA"
    assert name_in(lines) == "Route 12 Culvert Repairs at Fern"


def test_the_name_of_the_contract_is_second_to_the_name_of_the_project():
    assert name_in("Project:         Harlow Creek Water Plant\nContract Name:   Pump House") == "Harlow Creek Water Plant"
    assert name_in("Contract Name:   Pump House") == "Pump House"


def test_the_name_of_the_contract_with_an_empty_project_line_goes_to_a_person():
    result = extract(from_text(f"CHANGE ORDER\n\nProject:         ____________\nContract Name:   Pump House\n{REST}"))
    assert result.record["project_name"]["value"] == "Pump House"
    assert result.record["needs_review"]


@pytest.mark.parametrize("line, name", [
    ("Project Description: SR 12 Resurfacing from Fern Bend to Mill Road", "SR 12 Resurfacing from Fern Bend to Mill Road"),
    ("Project Description: Replace the two rusted roof drains over the stair.", None),
    ("Project Description: New roof drains for the library", None),
])
def test_a_project_description_is_a_name_when_it_is_written_as_one(line, name):
    assert name_in(line) == name


def test_a_project_description_is_neither_the_name_nor_the_change():
    found = fields("CHANGE ORDER No. 5\n\nProject: Mill Street Garage\nProject Description: Four levels of parking with two stairs.\n")
    assert (found["project_name"].value, found["description"].value) == ("Mill Street Garage", None)


# Job numbers ----------------------------------------------------------------------

@pytest.mark.parametrize("line, name", [
    ("Job:   31054- Fern Street Parking Structure", "Fern Street Parking Structure"),
    ("Project: 24-037 Bell Commons Phase 2", "Bell Commons Phase 2"),
    ("Job#:    2217 Bell Apartments Building D", "Bell Apartments Building D"),
    ("Project No.: 22-1408 Bell Apartments Building D", "Bell Apartments Building D"),
    ("Project Name: 24-117 Bridge 42", "24-117 Bridge 42"),
    ("Project: 2019 Water Main Rehabilitation", "2019 Water Main Rehabilitation"),
    ("Project: 2024-25 Street Resurfacing Program", "2024-25 Street Resurfacing Program"),
    ("Project: 410 Fern Avenue Apartments", "410 Fern Avenue Apartments"),
    ("Project: 1200-1240 Harbor Lane Apartments", "1200-1240 Harbor Lane Apartments"),
    ("Project: US 101 Slope Repair", "US 101 Slope Repair"),
    ("Project: I-95 Median Barrier", "I-95 Median Barrier"),
    ("Project: 12-Inch Water Main Replacement", "12-Inch Water Main Replacement"),
])
def test_a_job_number_in_front_of_the_name(line, name):
    assert name_in(line) == name


@pytest.mark.parametrize("line", ["Project No.: 22-1408", "Project #: 22-1408", "Project No. 22-1408", "Job no. 3386         1840 Fern Avenue, Unit B"])
def test_a_job_number_or_a_street_is_no_name(line):
    assert name_in(line) is None


# No name --------------------------------------------------------------------------

@pytest.mark.parametrize("said", ["None", "TBD", "N/A", "Unknown", "Various", "See attached", "Not applicable", "Same as above", "Click here to enter text.", "Enter name here", "____________"])
def test_a_project_line_without_an_answer(said):
    assert name_in(f"Project: {said}") is None


@pytest.mark.parametrize("head, rest", [
    ("Bell Custom Homes\n14 Mill Street\n\nCHANGE ORDER\nProject:\n", REST),
    ("CHANGE ORDER\nProject: ____________\n", REST.replace("over the stair", "for the Main Hall")),
    ("CHANGE ORDER\nProject: ____________\ncc: Job file, Accounts Payable\n", REST),
])
def test_an_empty_project_line_is_not_filled_from_elsewhere(head, rest):
    assert fields(head + rest)["project_name"].value is None


@pytest.mark.parametrize("place", ["on Bell Lane", "for the Main Hall"])
def test_a_place_in_the_description_casts_no_doubt_on_the_name(place):
    found = fields(f"CHANGE ORDER\n\nProject: Mill Street Garage\n{REST.replace('over the stair', place)}")["project_name"]
    assert (found.value, found.rivals) == ("Mill Street Garage", [])


def test_the_address_in_a_letterhead_is_no_name():
    assert fields(f"Dana Whitlock\nBell Building Contractors Ltd\nStation Road, Harlow\n\nCHANGE ORDER\n{REST}")["project_name"].value is None


def test_a_street_alone_goes_to_a_person():
    """It may be what the job is called, or only where it is."""
    assert fields(f"CHANGE ORDER\n\nProject: 12 Church Street\n{REST}")["project_name"].evidence == "contested"


@pytest.mark.parametrize("text, name", [
    ("Subject: RE: Bell Court Townhomes - more garage outlets - Change Order 7\n\nPlease add six outlets for $2,310.00.\n", "Bell Court Townhomes"),
    ("- project name on the permit = Fern Cold Storage Phase 3\n", "Fern Cold Storage Phase 3"),
    ("This changes the agreement for the project known as the Harlow Credit Union Lobby Addition (the \"Agreement\").\n", "Harlow Credit Union Lobby Addition"),
])
def test_names_in_running_text(text, name):
    assert fields(text)["project_name"].value == name


# Letters -----------------------------------------------------------------------------

LETTER = """Penrose & Whitcombe Ltd
Unit 4, Calder Business Park
Wakefield WF2 7AH

Ms Helen Abernathy
Estates Directorate
Fenwick Borough Council

14 November 2024

Dear Ms Abernathy

{}
Request for Change Order No. 6: additional roof timber repairs

When we stripped the slates we found that 22 rafters are rotten. We ask for a change order to splice them.
"""


@pytest.mark.parametrize("subject", [
    "Kirkgate Library Refurbishment, Contract No. FBC/2024/076", "Kirkgate Library Refurbishment", "Re: Kirkgate Library Refurbishment", "Project: Kirkgate Library Refurbishment",
])
def test_the_subject_of_a_letter_and_not_the_address_above_it(subject):
    found = fields(LETTER.format(subject))["project_name"]
    assert (found.value, found.evidence == "contested") == ("Kirkgate Library Refurbishment", False)


@pytest.mark.parametrize("first, second", [
    ("Harlow Creek Fire Station No.", "7 Roof Repairs"), ("Water Main between", "Oak Street and Pine Street"), ("Bridge Repairs over", "Harlow Creek"),
    ("Sidewalk Repairs near", "Mill Street School"), ("Harlow Creek Library /", "Town Hall Roof"),
])
def test_a_name_that_breaks_off_goes_on_in_the_next_line(first, second):
    assert name_in(f"Project: {first}\n         {second}") == f"{first} {second}"


@pytest.mark.parametrize("name", ["Reroofing of the Mill Street School (Phase 2)", "Riverbend Apartments (Building C)", "Mill Street Garage (North)"])
def test_brackets_that_belong_to_the_name(name):
    assert name_in(f"Project: {name}") == name


@pytest.mark.parametrize("behind", ["(HC-2023-17)", "(see attached)"])
def test_brackets_that_do_not(behind):
    assert name_in(f"Project: Mill Street Garage {behind}") == "Mill Street Garage"
