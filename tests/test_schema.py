"""The published schema accepts what the pipeline prints and refuses what it should."""

from __future__ import annotations

import copy
import json
import re

import jsonschema
import pytest
from conftest import FORM, ROOT, good_reply

from changeorder.fields import FIELDS, STATUSES, allowed
from changeorder.layout import from_text
from changeorder.parse import tidy_order_number
from changeorder.pipeline import extract

SCHEMA = json.loads((ROOT / "schema" / "change_order.schema.json").read_text(encoding="utf-8"))
CHECKER = jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER)


@pytest.fixture(scope="module")
def record() -> dict:
    return extract(from_text(FORM)).record


def test_the_schema_is_a_valid_schema_and_names_the_same_fields():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    assert SCHEMA["required"] == [*FIELDS, "needs_review"]


def test_a_real_record_passes(record):
    CHECKER.validate(record)


@pytest.mark.parametrize("field, value", [
    ("amount", "12650"), ("amount", True), ("amount", 5e12),
    ("schedule_impact_days", 1.5), ("schedule_impact_days", 99999),
    ("date", "March 12, 2025"), ("date", "2025-13-40"),
    ("approval_status", "signed"),
    ("change_order_number", 4), ("change_order_number", ""), ("change_order_number", "004"), ("change_order_number", "CO 4"),
    ("project_name", ""),
])
def test_wrong_values_are_refused(record, field, value):
    broken = copy.deepcopy(record)
    broken[field]["value"] = value
    assert not CHECKER.is_valid(broken)


def test_an_order_number_has_no_co_prefix_and_no_leading_zeros():
    fine = ("10", "0", "3A", "12R1", "4 Rev 1", "PCO 014", "COR-0017", "CCO 3", "COP 5", "G-7", "C-4", "HC-2023-17-CO-004")
    assert [number for number in fine if not allowed("change_order_number", number)] == []
    wrong = ("004", "007B", "CO 4", "co-4", "CO4", "CO#4", "C.O. 4", "C/O 4", "CO No. 4", "CO")
    assert [number for number in wrong if allowed("change_order_number", number)] == []


@pytest.mark.parametrize("printed", ["004", "CO 4", "CO-004-R1", "C.O.4", "CO-A1", "COR 017", "Change Order #03-R2", "007B", "000", "SIX"])
def test_every_order_number_the_reader_writes_is_accepted(printed):
    assert allowed("change_order_number", tidy_order_number(printed))


def test_the_patterns_work_in_every_validator():
    """Regular expressions differ in backslash escapes, in groups that start with (? and in repeats like *? and ++, so the schema has none of them."""
    text = (ROOT / "schema" / "change_order.schema.json").read_text(encoding="utf-8")
    patterns = [json.loads(pattern) for pattern in re.findall(r'"pattern": (".*")', text)]
    assert len(patterns) == 3
    assert [pattern for pattern in patterns if re.search(r"\\|\(\?|[*+?}][*+?]", pattern)] == []


@pytest.mark.parametrize("change", [
    lambda r: r["amount"].update(confidence=1.2),
    lambda r: r["amount"].update(confidence=None),
    lambda r: r["amount"].pop("confidence"),
    lambda r: r["amount"].update(note="extra"),
    lambda r: r.update(currency="USD"),
    lambda r: r.pop("date"),
    lambda r: r.update(needs_review="yes"),
])
def test_wrong_shapes_are_refused(record, change):
    broken = copy.deepcopy(record)
    change(broken)
    assert not CHECKER.is_valid(broken)


def test_every_field_may_be_null(record):
    empty = {name: {"value": None, "confidence": 0.5} for name in FIELDS} | {"needs_review": True}
    CHECKER.validate(empty)


@pytest.mark.parametrize("field, value", [
    ("change_order_number", "CO № 5"), ("change_order_number", "(4)"), ("change_order_number", "№"), ("change_order_number", "CO"),
    ("amount", 5e12), ("amount", "twelve"), ("date", "2025-02-30"), ("date", "1650-01-01"),
    ("schedule_impact_days", 99999), ("schedule_impact_days", 14.5), ("approval_status", "signed"),
    ("project_name", " "), ("requested_by", ["Dana"]), ("description", ""),
])
def test_a_strange_model_reply_still_gives_a_valid_record(field, value):
    reply = good_reply()
    reply[field] = {"quote": f"{field}: {value}", "value": value}
    CHECKER.validate(extract(from_text(f"{FORM}\n{field}: {value}\n"), reply).record)


@pytest.mark.parametrize("line", ["Change order date: March 3, 9025", "Change order total: $7,000,000,000,000.00", "Contract time will be increased by 9999 days"])
def test_a_value_out_of_range_in_the_document_is_not_reported(line):
    result = extract(from_text("CHANGE ORDER No. 3\nProject: Mill Street Garage\n" + line + "\n"))
    CHECKER.validate(result.record)
    assert result.record["needs_review"] is True


@pytest.mark.parametrize("status", STATUSES)
def test_every_status_is_allowed(record, status):
    changed = copy.deepcopy(record)
    changed["approval_status"]["value"] = status
    CHECKER.validate(changed)
