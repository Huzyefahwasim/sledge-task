"""Command line: python -m changeorder FILE"""

from __future__ import annotations

import argparse
import json
import os
import sys

from .confidence import counted_with
from .fields import FIELDS
from .layout import Unreadable
from .pipeline import Result, run

LONGEST_QUOTE = 200  # characters


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m changeorder",
        description="Turn a change order (PDF or text) into JSON. Reasons for a review go to standard error.",
        epilog="The exit status is 0 when the file was read, also when it needs a review, and 2 when it could not be read. "
        "A whole folder is read by python -m changeorder.batch.",
    )
    parser.add_argument("file", type=_file_name, help="a PDF or a text file, or - to read pasted text from standard input")
    parser.add_argument("--explain", action="store_true", help="also show where every value came from, on standard error")
    options = parser.parse_args(arguments)
    use_utf8()
    if options.file == "-" and sys.stdin.isatty():
        print(f"note: paste the text and then press {'Ctrl+Z and Enter' if os.name == 'nt' else 'Ctrl+D'} on a new line", file=sys.stderr)
    try:
        result = run(options.file)
    except (OSError, Unreadable) as problem:
        print(f"error: {in_words(problem, options.file)}", file=sys.stderr)
        return 2
    report(result, options.explain)
    print(json.dumps(result.record, indent=2, ensure_ascii=False))
    return 0


def _file_name(typed: str) -> str:
    """The name of the file. Some shells leave the ~ in FILE=~/form.pdf for the program to fill in."""
    if not typed:
        raise argparse.ArgumentTypeError("the name is empty")
    return os.path.expanduser(typed) if typed.startswith("~/") else typed


def use_utf8() -> None:
    """Names such as "Café №5" print on every computer, and half a character from a damaged file does not stop the program."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def in_words(problem: Exception, name: str) -> str:
    """Why a file could not be read, for the person who runs the command."""
    if isinstance(problem, Unreadable):
        return str(problem)
    if isinstance(problem, FileNotFoundError):
        return f"there is no file called {problem.filename or name}"
    if isinstance(problem, OSError) and problem.strerror:
        return f"{problem.filename or name} cannot be opened ({problem.strerror})"
    return f"{name} could not be read ({type(problem).__name__}: {problem})"


def report(result: Result, explain: bool) -> None:
    """Say on standard error why a person should look, and with explain also where each value came from."""
    if explain:
        _show_sources(result)
    for reason in result.reasons:
        print(f"review: {reason}", file=sys.stderr)
    for note in result.notes:
        print(f"note: {note}", file=sys.stderr)


def _show_sources(result: Result) -> None:
    if result.model:
        print(f"read by the rules reader and {result.model}", file=sys.stderr)
        if result.model != counted_with().get("model"):
            print("    the confidence figures come from saved replies, and make calibrate FRESH=1 counts them again with this model", file=sys.stderr)
    for name in FIELDS:
        choice, value = result.choices[name], result.record[name]["value"]
        print(f"{name}: {'null' if value is None else value}\n    {choice.bucket}, confidence {choice.confidence:.2f}", file=sys.stderr)
        if result.quotes[name]:
            quote = result.quotes[name]
            print(f"    from: {quote if name == 'approval_status' else _shortened(quote)}", file=sys.stderr)  # the list of those who still have to sign stays whole


def _shortened(quote: str) -> str:
    quote = " ".join(quote.split())
    return quote if len(quote) <= LONGEST_QUOTE else quote[:LONGEST_QUOTE].rsplit(" ", 1)[0] + " ..."


if __name__ == "__main__":
    sys.exit(main())
