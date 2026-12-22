"""The labelled change orders under eval/, and the model replies saved next to them."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from changeorder import llm  # noqa: E402
from changeorder.layout import Document  # noqa: E402
from changeorder.pipeline import from_bytes, load  # noqa: E402

SETS = ("dev", "validation", "calibration", "test")
AT_ONCE = 6  # requests to the model running side by side
REPLIES = HERE / "replies"


@dataclass
class Case:
    name: str
    doc: Document
    expected: dict        # the right value of every field
    problem: str | None   # what is wrong in the document itself, if anything was planted
    reply: dict | None    # what the model said, when that has been saved


def cases(which: str, with_model: bool = False, scanned: bool = False) -> Iterator[Case]:
    """Every document of a set, with its labels. Scanned means printed, scanned and read back from the picture."""
    for label in sorted((HERE / which).glob("*.json")):
        facts = json.loads(label.read_text(encoding="utf-8"))
        text, saved = label.with_suffix(".txt"), REPLIES / which / label.name
        reply = json.loads(saved.read_text(encoding="utf-8")) if with_model and saved.exists() else None
        yield Case(label.stem, _on_paper(text) if scanned else load(str(text)), facts["expected"], facts["problem"], reply)


def _on_paper(text: Path) -> Document:
    from scanned import scan

    return from_bytes(scan(text.read_text(encoding="utf-8"), text.stem), f"{text.stem}.pdf")


def who_replied(which: str) -> dict:
    """What is known about the saved replies of a set: the version of the prompt, the day, and the model if it was noted."""
    return json.loads((REPLIES / "about.json").read_text(encoding="utf-8")).get(which, {})


def about_the_replies(which: str) -> str:
    """Which replies they are, to print above the figures that rest on them."""
    about = who_replied(which)
    whose = f"of {about['model']} " if "model" in about else ""
    line = f"replies {whose}saved on {about.get('asked')}"
    if about.get("prompt") != llm.prompt_version():
        line += ". The instructions have changed since, so add --fresh to ask again"
    return line


def ask_again(which: str) -> None:
    """Put the documents of a set to the configured model and replace the saved replies.

    When more than a tenth of the requests fail, the saved replies stay as they are.
    """
    def ask(case: Case) -> dict | None:
        try:
            return llm.ask(case.doc)
        except llm.ModelError as problem:
            print(f"{case.name}: {problem}", file=sys.stderr)
            return None

    asked = list(cases(which))
    with ThreadPoolExecutor(AT_ONCE) as pool:
        replies = list(pool.map(ask, asked))
    if replies.count(None) > len(asked) / 10:
        sys.exit(f"error: {replies.count(None)} of {len(asked)} requests failed, so the saved replies were left as they are")
    for case, reply in zip(asked, replies):
        saved = REPLIES / which / f"{case.name}.json"
        if reply is None:
            saved.unlink(missing_ok=True)
            continue
        saved.parent.mkdir(parents=True, exist_ok=True)
        _write(saved, reply)
    about = json.loads((REPLIES / "about.json").read_text(encoding="utf-8"))
    about[which] = {"model": llm.model_name(), "prompt": llm.prompt_version(), "asked": date.today().isoformat()}
    _write(REPLIES / "about.json", about)


def _write(path: Path, content: dict) -> None:
    path.write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
