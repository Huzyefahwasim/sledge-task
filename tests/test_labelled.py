"""The labelled documents are sound, and the reader still does well on the sets it was tuned on."""

from __future__ import annotations

import json

import pytest
from conftest import ROOT
from evaluate import measure
from labelled import SETS

from changeorder.fields import FIELDS, STATUSES


@pytest.mark.parametrize("which", SETS)
def test_labels_are_complete_and_have_a_document(which):
    labels = sorted((ROOT / "eval" / which).glob("*.json"))
    assert len(labels) == 60
    for label in labels:
        facts = json.loads(label.read_text(encoding="utf-8"))
        assert label.with_suffix(".txt").exists()
        assert set(facts["expected"]) == set(FIELDS), label.name
        assert facts["expected"]["approval_status"] in (*STATUSES, None), label.name


@pytest.mark.parametrize("which", ["dev", "validation"])
def test_the_rules_reader_has_not_slipped(which):
    outcomes = measure(which)
    assert sum(o.wrong for o in outcomes) <= 0.02 * len(outcomes) * len(FIELDS)
    planted = [o for o in outcomes if o.problem]
    assert planted and all(o.alarmed for o in planted)
