"""Read every PDF in a folder: python -m changeorder.batch samples outputs

Each document gets a .json file with the record and a .notes.txt file that says where
the values came from, what a person should look at and what happened while reading.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from pathlib import Path

from .__main__ import in_words, report, use_utf8
from .layout import Unreadable
from .pipeline import run


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m changeorder.batch",
        description="Read every PDF in a folder. Each one gets a .json file with the record and a .notes.txt file with what a person should know.",
        epilog="The exit status is 0 when every PDF was read, 1 when some of them could not be read and 2 when nothing was done.",
    )
    parser.add_argument("source", type=Path, help="the folder with the PDFs")
    parser.add_argument("target", type=Path, help="the folder for the results, which is made when it does not exist")
    options = parser.parse_args(arguments)
    use_utf8()
    try:
        files = _prepare(options.source, options.target)
    except (OSError, Unreadable) as problem:
        print(f"error: {in_words(problem, str(options.target))}", file=sys.stderr)
        return 2
    failed = 0
    for path in files:
        print(f"{path.name}: ", end="", file=sys.stderr, flush=True)  # a scan takes a while
        try:
            print("needs review" if _read(path, options.target) else "ok", file=sys.stderr)
        except Exception as problem:  # whatever is wrong with one file, the others get their turn
            print(f"failed\nerror: {in_words(problem, path.name)}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


def _prepare(source: Path, target: Path) -> list[Path]:
    """The PDFs to read, once there is a folder for the results."""
    for path in (source, target):
        if path.is_file():
            raise Unreadable(f"{path} is a file and not a folder")
    if not source.is_dir():
        raise Unreadable(f"there is no folder called {source}. Make it and put the PDFs in it")
    files = [path for path in source.iterdir() if path.suffix.lower() == ".pdf" and path.is_file() and not path.name.startswith(".")]
    if not files:
        raise Unreadable(f"there are no PDFs in {source}. Put the files to read in it")
    target.mkdir(parents=True, exist_ok=True)
    return sorted(files, key=lambda path: path.name.lower())  # the same order on every computer


def _read(path: Path, target: Path) -> bool:
    """Write the two files for one PDF and say whether it needs a review."""
    notes = io.StringIO()
    with contextlib.redirect_stderr(notes):  # also what is said while reading, for example that a page was left out
        result = run(str(path))
        report(result, explain=True)
    _write(target / f"{path.stem}.json", json.dumps(result.record, indent=2, ensure_ascii=False) + "\n")
    _write(target / f"{path.stem}.notes.txt", notes.getvalue())
    return result.record["needs_review"]


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", errors="backslashreplace", newline="\n")


if __name__ == "__main__":
    sys.exit(main())
