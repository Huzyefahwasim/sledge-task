"""What the commands print for the person who looks at a document, and what they write into a folder."""

from __future__ import annotations

import json

import pytest
from conftest import FORM, text_pdf

from changeorder import batch
from changeorder.__main__ import LONGEST_QUOTE, main, report
from changeorder.fields import FIELDS
from changeorder.layout import from_text
from changeorder.pipeline import extract

# The sums do not add up, nobody asked for the change and the days are missing.
DOUBTFUL = """\
CHANGE ORDER No. 5
Project: Mill Street Garage
Contract No.: MS-1187
Date: June 3, 2025
Requested by: ____________
Description: Replace the two rusted roof drains.

Contract sum before this change order   $100,000.00
Amount of this change order               $8,600.00
New contract sum                        $106,800.00
"""


def printed(capsys, tmp_path, text: str, *options: str) -> tuple[dict, list[str]]:
    """The record on standard output and the lines on standard error."""
    path = tmp_path / "form.txt"
    path.write_text(text, encoding="utf-8")
    assert main([*options, str(path)]) == 0
    out, err = capsys.readouterr()
    return json.loads(out), err.splitlines()


def test_a_calm_document_prints_nothing_but_the_record(capsys, tmp_path):
    record, lines = printed(capsys, tmp_path, FORM)
    assert (record["needs_review"], lines) == (False, [])


def test_every_reason_is_printed_on_a_line_of_its_own(capsys, tmp_path):
    record, lines = printed(capsys, tmp_path, DOUBTFUL)
    assert record["needs_review"] is True
    assert "review: 100,000.00 changed by 8,600.00 is 108,600.00, but the new contract sum is printed as 106,800.00" in lines
    assert any(line.startswith("review: requested_by is uncertain (0.") for line in lines)
    assert all(line.startswith("review: ") for line in lines)


def test_explain_shows_where_every_value_came_from(capsys, tmp_path):
    record, lines = printed(capsys, tmp_path, DOUBTFUL, "--explain")
    values = [line for line in lines if not line.startswith((" ", "review: "))]
    assert [line.partition(":")[0] for line in values] == [*FIELDS]
    assert "amount: 8600" in values and "schedule_impact_days: null" in values
    at = lines.index("date: 2025-06-03")
    assert lines[at + 1: at + 3] == [f"    label, confidence {record['date']['confidence']:.2f}", "    from: Date: June 3, 2025"]
    assert lines[lines.index("schedule_impact_days: null") + 1].startswith("    absent, confidence 0.")
    assert lines[-1].startswith("review: ")


def test_a_long_line_is_cut_and_stays_on_one_line(capsys, tmp_path):
    long = "Replace the two rusted roof drains over the stair, and the pipe under the slab with its hangers, " * 3
    _, lines = printed(capsys, tmp_path, DOUBTFUL.replace("Replace the two rusted roof drains.", long.strip(" ,") + "."), "--explain")
    came_from = [line for line in lines if line.startswith("    from: ") and "rusted" in line]
    assert len(came_from) == 1 and came_from[0].endswith("...") and 190 < len(came_from[0]) <= len("    from: ") + LONGEST_QUOTE


def test_a_model_that_the_confidence_was_not_counted_with(capsys):
    result = extract(from_text(FORM))
    result.model, result.notes = "some-other-model", ["the model gave no usable answer for date"]
    report(result, explain=True)
    lines = capsys.readouterr().err.splitlines()
    assert lines[0] == "read by the rules reader and some-other-model"
    assert "make calibrate FRESH=1 counts them again" in lines[1]
    assert lines[-1] == "note: the model gave no usable answer for date"


# A folder ---------------------------------------------------------------------------------------

def test_the_files_of_a_folder(capsys, tmp_path):
    source, target = tmp_path / "in", tmp_path / "new" / "out"
    source.mkdir()
    (source / "b form.pdf").write_bytes(text_pdf(FORM))
    (source / "a.pdf").write_bytes(text_pdf(DOUBTFUL.replace("$", "\u00a3")))
    (source / "notes.txt").write_text("not a PDF", encoding="utf-8")
    assert batch.main([str(source), str(target)]) == 0
    assert capsys.readouterr().err.splitlines() == ["a.pdf: needs review", "b form.pdf: ok"]
    assert sorted(path.name for path in target.iterdir()) == ["a.json", "a.notes.txt", "b form.json", "b form.notes.txt"]
    for name in ("a", "b form"):
        main(["--explain", str(source / f"{name}.pdf")])
        out, err = capsys.readouterr()
        assert (target / f"{name}.json").read_bytes().decode("utf-8") == out          # the same as the command for one file
        assert (target / f"{name}.notes.txt").read_bytes().decode("utf-8") == err
    doubtful = (target / "a.notes.txt").read_text(encoding="utf-8")
    assert "    from: Amount of this change order \u00a38,600.00\n" in doubtful and "\nreview: 100,000.00 changed by 8,600.00 is " in doubtful
    assert "review: " not in (target / "b form.notes.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("make, says", [(True, "error: there are no PDFs in "), (False, "error: there is no folder called ")])
def test_a_folder_without_pdfs(capsys, tmp_path, make, says):
    if make:
        (tmp_path / "in").mkdir()
    assert batch.main([str(tmp_path / "in"), str(tmp_path / "out")]) == 2
    assert capsys.readouterr().err.startswith(says)
    assert not (tmp_path / "out").exists()
