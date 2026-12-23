"""The contract number, among the numbers of projects, bids, loans and standard forms."""

from __future__ import annotations

import pytest

from changeorder import rules
from changeorder.layout import from_text


def contract_number(lines: str) -> str | None:
    return rules.read(from_text(f"CHANGE ORDER NO. 5\nProject: Mill Street Garage\nDate: June 3, 2025\n{lines}\n")).fields["contract_number"].value


@pytest.mark.parametrize("line", [
    "Contract No.: MS-1187", "Contract ID No.: MS-1187", "Contract ID No. MS-1187", "Contract/Project No.: MS-1187", "Contract / Project No.   MS-1187", "Project/Contract No.: MS-1187", "Contract Number     MS-1187",
    "Contract #: MS-1187", "CONTRACT NO.\nMS-1187", "Agreement No.: MS-1187", "Contract Ref.: MS-1187", "Contract: MS-1187", "Contract No.: MS-1187 dated May 2, 2025", "Contract No.: MS-1187, Phase 2",
    "The contract is MS-1187.", "Our contract number is MS-1187.", "This changes Contract MS-1187 between the parties.", "Under agreement no. MS-1187 the work goes on.",
])
def test_wordings_of_the_label(line):
    assert contract_number(line) == "MS-1187"


@pytest.mark.parametrize("number", ["1187", "25-031-0922", "2", "A-1", "C2", "WTP 1907 A", "23-117B", "DOT/23/117", "2025-14"])
def test_the_forms_a_number_can_have(number):
    assert contract_number(f"Contract No.: {number}") == number


@pytest.mark.parametrize("other", ["Prime contract no.: 4410", "Owner's contract no.: 4410", "Main contract no.: 4410"])
def test_on_a_subcontract_the_number_of_the_owner_is_another_one(other):
    assert contract_number(f"{other}\nSubcontract no.: SC-17-04") == contract_number(f"Subcontract no.: SC-17-04\n{other}") == "SC-17-04"
    assert contract_number(other) == "4410"


def test_the_number_and_the_title_of_the_contract_in_one_line():
    assert contract_number("Contract for:   PC-23041-01:Stonegate Commons Prime Contract") == "PC-23041-01"


@pytest.mark.parametrize("line", [
    "Project No.: 4410-01", "Job No.: 4410-01", "Bid No.: 4410-01", "Purchase order no.: 4410-01", "Loan agreement no. 4410-01", "Grant agreement 4410-01", "Contractor license no.: 118734",
    "Contract No.: ______", "Contract No.: N/A", "Contract No.: TBD", "Contract date: May 2, 2025", "The contract of May 2, 2025", "Contract No.: 05/02/2025", "Contract sum: $104,000.00", "Contract for 104,000.00", "Contract time: 240 days", "Contract No.: 45 days",
    "Standard contract AIA A101-2017", "Contract documents: Sheet A201", "Contract drawings 12 to 14", "Contract Section 01 25 00", "Contract 2025", "Contract 12", "Contract type: 1187",
])
def test_numbers_that_are_no_contract_number(line):
    assert contract_number(line) is None
