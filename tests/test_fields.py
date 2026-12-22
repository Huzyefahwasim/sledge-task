"""What counts as the same value. The evaluation and the confidence table both rest on this."""

from __future__ import annotations

import pytest

from changeorder.fields import same


@pytest.mark.parametrize("name, a, b, equal", [
    ("amount", 1779, 1779.0, True),
    ("amount", 1779, -1779, False),
    ("amount", 0, None, False),
    ("amount", None, None, True),
    ("schedule_impact_days", 0, 0, True),
    ("date", "2025-04-11", "2025-11-04", False),
    ("contract_number", "HC-2023-17", "HC 2023 17", True),
    ("contract_number", "HC-2023-17", "HC-2023-71", False),
    ("change_order_number", "2", "02", True),
    ("change_order_number", "PCO 014", "PCO-014", True),
    ("change_order_number", "4", "4R1", False),
    ("change_order_number", "4 Rev 1", "4R1", True),
    ("change_order_number", "PCO 014", "14", False),
    ("project_name", "Harlow Creek Pump Station", "HARLOW CREEK PUMP STATION", True),
    ("project_name", "Harlow Creek Pump Station", "Harlow Library", False),
    ("project_name", "Bayfront Seawall Phase 2", "Bayfront Seawall Phase 3", False),
    ("project_name", "Bayfront Seawall Phase II", "Bayfront Seawall Phase III", False),
    ("project_name", "Orchard School North Wing", "Orchard School South Wing", False),
    ("project_name", "Fairmont Labs Building 4", "Fairmont Labs Building 7", False),
    ("project_name", "N. Harbor Road Widening", "North Harbor Road Widening", True),
    ("project_name", "St. Mary's Parish Hall", "St Marys Parish Hall", True),
    ("requested_by", "Dana Whitlock", "Dana Whitlock, City Engineer", True),
    ("requested_by", "Marlow Paving, Inc.", "Marlow Paving Inc", True),
    ("requested_by", "Dana Whitlock", "Dan Whitman", False),
    ("requested_by", "Dana Whitlock", "Dana Whitlock (Owner's Representative)", True),
    ("requested_by", "Dana Whitlock", "Whitlock, Dana", True),
    ("requested_by", "Ana de la Cruz", "de la Cruz, Ana", True),
    ("requested_by", "Whitlock, Dana", "Whitlock, Theo", False),
    ("requested_by", "J. N. Boone", "J N Boone", True),
    ("requested_by", "Fire District 1", "Fire District 2", False),
    ("requested_by", "North Harlow School District", "South Harlow School District", False),
    ("requested_by", "Adler, Jones & Co", "Adler, Baker & Co", False),
    ("requested_by", "Adler, Boone & Crane LLP", "Adler, Boone & Crane, LLP", True),
    ("requested_by", "Marlow Paving, Harlow", "Marlow Paving, Boone Falls", False),
    ("description", "Replace the cracked discharge header", "Replace discharge header, cracked", True),
    ("description", "Replace the cracked discharge header", "Add two hose bibs on the north wall", False),
    ("approval_status", "pending", None, False),
])
def test_same(name, a, b, equal):
    assert same(name, a, b) is equal
    assert same(name, b, a) is equal
