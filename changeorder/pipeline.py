"""From a file to a validated record.

  file -> rows of cells -> rules reader ------+-> choice and confidence -> checks -> record
                        -> model, if any ----+
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import checks, llm, rules
from .confidence import Choice, choose, clash, doubt
from .evidence import Reading
from .fields import FIELDS
from .layout import Document, Unreadable, from_text
from .proof import check_answers

# A confidence under this sends the document to a person. Answers fall into two groups: those
# around 0.8 and up are right about nine times out of ten, those below 0.7 about half the time.
REVIEW_BELOW = 0.75

_NOT_IN_TEXT = bytes(set(range(32)) - set(b"\t\n\v\f\r\x1b"))  # control characters, which only pictures and other binary files hold


@dataclass
class Result:
    record: dict                                                # what gets printed
    reasons: list[str] = field(default_factory=list)            # why a person should look
    notes: list[str] = field(default_factory=list)              # worth knowing, nothing to do
    choices: dict[str, Choice] = field(default_factory=dict)    # how each value was arrived at
    quotes: dict[str, str] = field(default_factory=dict)        # the line each value came from
    model: str | None = None                                    # the model that answered, if one did


def load(path: str) -> Document:
    """Read a PDF or a text file. The path "-" means pasted text on standard input."""
    if path == "-":
        data, name = sys.stdin.buffer.read(), "pasted text"
    elif Path(path).is_dir():
        raise Unreadable(f"{path} is a folder and not a file")
    else:
        data, name = Path(path).read_bytes(), Path(path).name
    try:
        return from_bytes(data, name)
    except Unreadable:
        raise
    except Exception as problem:  # a broken file can fail in more ways than the libraries document
        raise Unreadable(f"{name} could not be read ({type(problem).__name__}: {problem})") from problem


def from_bytes(data: bytes, name: str) -> Document:
    if b"%PDF-" in data[:1024]:
        from .pdf import from_pdf
        return from_pdf(data, name)
    if not data:
        raise Unreadable(f"{name} is empty")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return from_text(data.decode("utf-16", errors="replace"))
    if len(data.translate(None, _NOT_IN_TEXT)) < 0.99 * len(data) or b"\0" in data:
        raise Unreadable(f"{name} is not a PDF or a text file. Save it as a PDF first")
    try:
        return from_text(data.decode("utf-8-sig"))
    except UnicodeDecodeError:
        return from_text(data.decode("cp1252", errors="replace"))


def extract(doc: Document, reply: dict | None = None, counts: dict | None = None) -> Result:
    """Fill in the nine fields. A reply is what the model said, if one was asked. Other counts can take the place of confidence.json."""
    answers = check_answers(reply, doc) if reply is not None else {}  # first, because the rules reader moves answers beside their labels
    facts = rules.read(doc)
    choices = {name: choose(name, facts.fields[name], answers.get(name), counts) for name in FIELDS}
    values = {name: choice.value for name, choice in choices.items()}

    clashes = {name: clash(name, facts.fields[name], answers.get(name)) for name in FIELDS}
    reasons = doc.problems + checks.run(values, facts) + [said for said in clashes.values() if said]
    reasons += [
        f"{name} is uncertain ({choice.confidence:.2f}): {doubt(name, choice, facts.fields[name])}"
        for name, choice in choices.items() if choice.confidence < REVIEW_BELOW and not clashes[name]]
    if doc.is_empty:
        reasons.insert(0, "no text could be read from the document")

    record = {name: {"value": values[name], "confidence": choices[name].confidence} for name in FIELDS}
    record["needs_review"] = bool(reasons)
    by_model = {name for name, choice in choices.items() if choice.source in ("model", "both") and answers[name].stands}
    quotes = {name: answers[name].quote if name in by_model else _where(facts.fields[name], doc) for name in FIELDS}
    notes = []
    skipped = [name for name in FIELDS if reply is not None and name not in answers]
    if skipped:
        notes.append(f"the model gave no usable answer for {', '.join(skipped)}, so the rules reader stands alone there")
    return Result(record, reasons, notes, choices, quotes)


def run(path: str) -> Result:
    """Load a file, ask the model when one is configured, and put the answer together."""
    doc = load(path)
    reply = None
    if llm.is_configured() and not doc.is_empty:
        try:
            reply = llm.ask(doc)
        except llm.ModelError as problem:
            print(f"note: carrying on without the model, because {problem}", file=sys.stderr)
    elif llm.lacks_a_key():
        print("note: the model is not used, because LLM_API_KEY is empty. If your server needs no key, set LLM_API_KEY to any word", file=sys.stderr)
    result = extract(doc, reply)
    result.model = llm.model_name() if reply is not None else None
    return result


def _where(reading: Reading, doc: Document) -> str:
    """The line a value was read from, with the page when there are several."""
    return f"page {reading.page}, {reading.quote}" if reading.quote and len(doc.pages) > 1 else reading.quote
