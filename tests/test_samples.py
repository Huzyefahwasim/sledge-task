"""The committed outputs for the six sample documents."""

from __future__ import annotations

import json

import jsonschema
import pytest
from conftest import ROOT

from changeorder.fields import FIELDS
from changeorder.pipeline import run

SCHEMA = json.loads((ROOT / "schema" / "change_order.schema.json").read_text(encoding="utf-8"))

# What the pages say, and not what the program made of them. The descriptions are longer, so for those a few words have to be there.
KNOWN = {
    "CO-01": ("Ayres Natural Bridge Park Irrigation", None, "3", "2025-04-11", None, 1779, 0, "pending"),
    "CO-02": ("24-216 Bridge 158", None, "1", "2026-10-16", "Hoosier Pride Excavating Inc.", -17180.23, 0, "pending"),
    "CO-03": ("US 101, N OF SR 107 STABILIZE SLOPE", "009430", "2", "2019-10-14", "Engineer", 780000, 20, "approved"),
    "CO-04": ("RFB 2023-144 Plaza Building Chiller Replacement", None, "1", "2024-05-14", None, -18542, 90, "pending"),
    "CO-05": ("SR 530 Utility Crossing", None, "2", "2025-11-05", None, 1097.27, 0, "pending"),
    "CO-06": ("Active Adult Center", "24-102", "6", "2024-09-27", None, 77583, None, "pending"),
}
DESCRIBED = {
    "CO-01": "traffic rated boxes", "CO-02": "Guardrail design error", "CO-03": "rip rap obstructions",
    "CO-04": "sweeper piping", "CO-05": "sales tax", "CO-06": "Parking area changes",
}


def committed(name: str) -> dict:
    return json.loads((ROOT / "outputs" / f"{name}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", KNOWN)
def test_the_committed_output_is_valid_and_right(name):
    record = committed(name)
    jsonschema.validate(record, SCHEMA, format_checker=jsonschema.FormatChecker())
    assert tuple(record[field]["value"] for field in FIELDS if field != "description") == KNOWN[name]
    assert DESCRIBED[name] in record["description"]["value"]


def test_five_of_the_six_samples_go_to_a_person():
    """CO-01, CO-02 and CO-06 contradict themselves, and in CO-04 and CO-05 something is open or in doubt."""
    assert [name for name in KNOWN if not committed(name)["needs_review"]] == ["CO-03"]


@pytest.mark.parametrize("name", ["CO-01", "CO-02", "CO-05"])  # the scans take too long for a quick test run
def test_reading_the_sample_again_gives_the_committed_output(name):
    path = ROOT / "samples" / f"{name}.pdf"
    if not path.exists():
        pytest.skip("the sample PDFs are not part of the repository")
    record = run(str(path)).record
    assert {field: record[field]["value"] for field in FIELDS} == {field: committed(name)[field]["value"] for field in FIELDS}
    assert record["needs_review"] == committed(name)["needs_review"]
