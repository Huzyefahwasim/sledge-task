"""The command line: JSON on standard output, everything else on standard error."""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
from conftest import FORM, ROOT, packet, text_pdf
from PIL import Image

from changeorder import __main__ as command
from changeorder import batch, llm
from changeorder.pipeline import extract, from_bytes

SCHEMA = json.loads((ROOT / "schema" / "change_order.schema.json").read_text(encoding="utf-8"))


def call(*arguments: str, stdin: bytes | None = None, **variables: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "changeorder", *arguments], cwd=ROOT, input=stdin, capture_output=True, env=os.environ | variables)


def test_a_text_file_with_a_space_in_its_name(tmp_path):
    path = tmp_path / "change order 4.txt"
    path.write_text(FORM, encoding="utf-8")
    done = call(str(path))
    record = json.loads(done.stdout)
    jsonschema.validate(record, SCHEMA, format_checker=jsonschema.FormatChecker())
    assert done.returncode == 0
    assert record["amount"]["value"] == 12650
    assert list(record) == [*SCHEMA["properties"]]


def test_a_pdf(tmp_path):
    path = tmp_path / "form.pdf"
    path.write_bytes(text_pdf(FORM))
    record = json.loads(call(str(path)).stdout)
    assert (record["change_order_number"]["value"], record["schedule_impact_days"]["value"]) == ("4", 14)


def test_pasted_text_on_standard_input():
    done = call("-", stdin="Change order 9\nProject: Café Montréal\nAdd one door, $900.00\n".encode())
    assert json.loads(done.stdout.decode("utf-8"))["project_name"]["value"] == "Café Montréal"


def test_every_run_gives_the_same_answer(tmp_path):
    """Python shuffles its sets from run to run, and that must not decide how a damaged word is read."""
    path = tmp_path / "export.txt"
    path.write_text("change.number: CO-7\ncontract.id: CSPS-GC-01\ncontract.current_value: 3160155.00\nchange.amount: 4200.00\n", encoding="utf-8")
    assert len({call(str(path), PYTHONHASHSEED=seed).stdout for seed in ("1", "3", "13")}) == 1


def test_explain_keeps_standard_output_clean(tmp_path):
    path = tmp_path / "form.txt"
    path.write_text(FORM, encoding="utf-8")
    done = call("--explain", str(path))
    json.loads(done.stdout)
    assert b"amount: 12650" in done.stderr


@pytest.mark.parametrize("name, data", [
    ("missing.pdf", None),
    ("notes.docx", b"PK\x03\x04\x14\x00\x06\x00rest of a zip file"),
    ("photo.heic", b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + bytes(range(256)) * 20),
    ("photo.jpg", b"\xff\xd8\xff\xdb" + bytes(range(1, 256)) * 20),
])
def test_a_file_that_cannot_be_read(tmp_path, name, data):
    path = tmp_path / name
    if data:
        path.write_bytes(data)
    done = call(str(path))
    assert (done.returncode, done.stdout) == (2, b"")
    assert done.stderr.startswith(b"error:")


def test_a_file_without_a_single_byte_was_not_read(tmp_path):
    (tmp_path / "scan.pdf").write_bytes(b"")
    done = call(str(tmp_path / "scan.pdf"))
    assert (done.returncode, done.stdout) == (2, b"")
    assert b"error: scan.pdf is empty" in done.stderr


def test_a_file_of_blank_lines_is_all_null_and_needs_review(tmp_path):
    path = tmp_path / "empty.txt"
    path.write_text("\n\n", encoding="utf-8")
    record = json.loads(call(str(path)).stdout)
    jsonschema.validate(record, SCHEMA)
    assert record.pop("needs_review") is True
    assert all(entry["value"] is None for entry in record.values())


def test_a_folder_in_place_of_a_file(tmp_path):
    done = call(str(tmp_path))
    assert done.returncode == 2
    assert b"is a folder" in done.stderr


def test_the_reasons_for_a_review_are_printed(tmp_path, capsys):
    path = tmp_path / "form.txt"
    path.write_text(FORM.replace("$1,281,050.00", "$1,300,000.00"), encoding="utf-8")
    assert command.main([str(path)]) == 0
    printed = capsys.readouterr()
    assert json.loads(printed.out)["needs_review"] is True
    assert re.search(r"^review: .* 1,300,000\.00", printed.err, re.M)


@pytest.mark.parametrize("arguments, said", [([], "required: file"), (["a.pdf", "b.pdf"], "unrecognized arguments: b.pdf"), ([""], "the name is empty")])
def test_wrong_arguments_show_how_to_call_the_command(arguments, said, capsys):
    with pytest.raises(SystemExit) as stopped:
        command.main(arguments)
    printed = capsys.readouterr()
    assert (stopped.value.code, printed.out) == (2, "")
    assert said in printed.err and "usage: python -m changeorder [" in printed.err


def test_a_file_that_may_not_be_opened(monkeypatch, capsys):
    def refuse(path: Path) -> bytes:
        raise PermissionError(13, "Permission denied", str(path))
    monkeypatch.setattr(Path, "read_bytes", refuse)
    assert command.main(["form.pdf"]) == 2
    assert capsys.readouterr().err == "error: form.pdf cannot be opened (Permission denied)\n"


def test_a_home_folder_that_the_shell_did_not_fill_in(tmp_path, monkeypatch, capsys):
    """zsh passes FILE=~/form.txt on to make as it stands."""
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    (tmp_path / "form.txt").write_text(FORM, encoding="utf-8")
    assert command.main(["~/form.txt"]) == 0
    assert command.main(["~form.txt"]) == 2
    assert "no file called ~form.txt" in capsys.readouterr().err


def test_half_a_character_does_not_stop_the_run(monkeypatch, capsys):
    """Some PDFs hold such halves. The JSON then has the escape for it, which every parser reads."""
    result = extract(from_bytes(FORM.encode(), "form.txt"))
    result.record["project_name"]["value"] = result.quotes["project_name"] = "Harlow \udcff Creek"
    monkeypatch.setattr(command, "run", lambda path: result)
    assert command.main(["--explain", "form.pdf"]) == 0
    assert json.loads(capsys.readouterr().out)["project_name"]["value"] == "Harlow \udcff Creek"


def test_a_long_quote_is_cut_between_two_words(capsys):
    result = extract(from_bytes(FORM.encode(), "form.txt"))
    result.quotes["description"] = "Replace the header. " * 20
    command.report(result, explain=True)
    quote = next(line for line in capsys.readouterr().err.splitlines() if "Replace the header." in line)
    assert quote.endswith("header. ...") and len(quote) < 230


def test_somebody_who_pastes_learns_how_to_end_the_text(monkeypatch, capsys):
    class Keyboard(io.TextIOWrapper):
        def isatty(self) -> bool:
            return True
    monkeypatch.setattr(sys, "stdin", Keyboard(io.BytesIO(FORM.encode())))
    assert command.main(["-"]) == 0
    assert "Ctrl+" in capsys.readouterr().err


@pytest.fixture
def folders(tmp_path) -> tuple[Path, Path]:
    """A folder with one good PDF, and the place for the results."""
    source, target = tmp_path / "in", tmp_path / "out"
    source.mkdir()
    (source / "form.pdf").write_bytes(text_pdf(FORM.replace("Dana Whitlock, City of Harlow", "____________")))
    return source, target


def test_the_batch_command_says_which_ones_need_a_review_and_why(folders, capsys):
    source, target = folders
    photo = io.BytesIO()
    Image.new("RGB", (850, 1100), (120, 130, 110)).save(photo, "PDF", resolution=100)
    (source / "PHOTO.PDF").write_bytes(packet(text_pdf(FORM), photo.getvalue()))
    assert batch.main([str(source), str(target)]) == 0
    assert capsys.readouterr().err.splitlines() == ["form.pdf: needs review", "PHOTO.PDF: ok"]
    notes = (target / "form.notes.txt").read_text(encoding="utf-8")
    assert "amount: 12650\n" in notes and "This change order will add" in notes  # a value and the line it came from
    assert re.search(r"^review: .*requested", notes, re.M)
    assert "note: page 2 of 2 is a photo" in (target / "PHOTO.notes.txt").read_text(encoding="utf-8")


def test_the_batch_command_goes_on_after_a_crash(folders, monkeypatch, capsys):
    source, target = folders
    (source / "a.pdf").write_bytes(text_pdf(FORM))
    def run(path: str):
        if path.endswith("a.pdf"):
            raise ZeroDivisionError("division by zero")
        return extract(from_bytes(FORM.encode(), "form.txt"))
    monkeypatch.setattr(batch, "run", run)
    assert batch.main([str(source), str(target)]) == 1
    assert "error: a.pdf could not be read (ZeroDivisionError: division by zero)" in capsys.readouterr().err
    assert (target / "form.json").exists() and not (target / "a.json").exists()


def test_the_batch_command_refuses_what_it_cannot_do(folders, tmp_path, capsys):
    source, target = folders
    (tmp_path / "empty").mkdir()
    for arguments, said in (
        ((tmp_path / "nowhere", target), "there is no folder called"),
        ((tmp_path / "empty", target), "there are no PDFs in"),
        ((source / "form.pdf", target), "form.pdf is a file and not a folder"),
        ((source, source / "form.pdf"), "form.pdf is a file and not a folder"),
    ):
        assert batch.main([str(path) for path in arguments]) == 2
        assert re.match(rf"error: .*{said}", capsys.readouterr().err)
    assert not target.exists()


def test_the_batch_command_goes_on_after_a_broken_file(tmp_path):
    source, target = tmp_path / "in", tmp_path / "out"
    source.mkdir()
    (source / "a.pdf").write_bytes(b"%PDF-1.4 and then nothing useful")
    (source / "b.pdf").write_bytes(text_pdf(FORM))
    done = subprocess.run([sys.executable, "-m", "changeorder.batch", str(source), str(target)], cwd=ROOT, capture_output=True)
    assert done.returncode == 1
    assert b"error: a.pdf is damaged" in done.stderr
    assert sorted(path.name for path in target.iterdir()) == ["b.json", "b.notes.txt"]
    assert json.loads((target / "b.json").read_text(encoding="utf-8"))["amount"]["value"] == 12650


def test_text_without_a_single_line_break():
    text = "CHANGE ORDER No. 5 Project: Mill Street Garage Contract No.: MS-1187 Date: June 3, 2025 " + "Replace the two rusted roof drains over the stair. " * 3000
    record = json.loads(call("-", stdin=text.encode()).stdout)
    assert (record["project_name"]["value"], record["date"]["value"]) == ("Mill Street Garage", "2025-06-03")


# The files around the program -----------------------------------------------------

def test_the_example_settings_are_the_ones_the_program_uses():
    """A remark behind a value would become part of the command, so every setting stands alone under its own comment."""
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    settings = re.findall(r"^# \w.*\n(?:# )?export (\w+)=(\S*)$", text, re.M)
    assert settings == [("LLM_API_KEY", ""), ("LLM_BASE_URL", llm.DEFAULT_URL), ("LLM_MODEL", llm.DEFAULT_MODEL), ("LLM_TIMEOUT", str(llm.TIMEOUT))]


def test_make_lists_every_target():
    text = (ROOT / "Makefile").read_text(encoding="utf-8")
    targets = re.search(r"^\.PHONY: help named (.+)$", text, re.M)[1].split()
    assert [target for target in targets if f'@echo "make {target} ' not in text] == []
