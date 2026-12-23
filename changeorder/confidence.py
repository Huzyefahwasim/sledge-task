"""Where the confidence figures come from.

Every answer falls into a bucket: how the rules reader came by it or, when a model is
used, how the two readers relate. The script eval/calibrate.py runs the readers over
labelled documents and counts how often each one was right in each bucket. The counts
are kept in confidence.json, field by field. The confidence of an answer is the share
of right answers for its field in that bucket, mixed with the share over all fields,
which weighs as much as ten examples.

The same counts settle disagreements. Whichever answer has been right more often in
that bucket is the one that is reported, and if "not in the document" has been right
more often than either reader, the value is null.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .agreement import agree
from .evidence import Reading
from .fields import allowed, tidy
from .proof import Answer

TABLE = Path(__file__).with_name("confidence.json")
CERTAIN = 0.99  # no count of examples makes an answer more certain than this
POOLED = 10     # with this many examples of a field, its own share weighs as much as the share over all fields. Of 3 to 40 this did best


@dataclass
class Choice:
    value: object
    confidence: float
    bucket: str
    source: str  # "rules", "model", "both" or "none"


def bucket(name: str, reading: Reading, answer: Answer | None) -> str:
    """The name of the bucket that an answer belongs to."""
    if answer is None:
        return reading.evidence
    if reading.value is None and answer.value is None:
        return "both found nothing"
    if agree(name, reading.value, answer.value):
        return "both agree"
    if answer.value is None:
        return "rules alone"
    found = "model alone" if reading.value is None else "readers differ"
    return found if answer.proven else f"{found}, weak proof" if answer.quoted else f"{found}, no proof"


def clash(name: str, reading: Reading, answer: Answer | None) -> str | None:
    """What to tell a person when the two readers contradict each other, or when the model cannot show what it says.
    The date, the amount and the status are also worth a look when only the model finds them.

    The counts may well say that the model is nearly always right in such a case. They
    were made with one model though, and here the paper itself speaks against it.
    """
    if answer is None or reading.value is None and answer.value is None:
        return None
    found, said = _short(reading.value), _short(answer.value)
    if answer.value is None:
        return f"the model finds no {name}, but the document seems to give {found}"
    lacks = "do not plainly say so" if answer.quoted else f"do not show it: {_short(' '.join(answer.quote.split()))}"
    if agree(name, reading.value, answer.value):
        weak = not answer.stands or not answer.proven and reading.evidence in ("contested", "wording")
        return f"both readers give {found} as {name}, but the words that the model quotes {lacks}" if weak else None
    if not answer.proven:
        return f"the model gives {said} as {name}, but the words that it quotes {lacks}"
    if reading.value is None:
        if name == "approval_status":
            return f"only the model finds that this change order is {said}"
        return f"only the model finds {said} as {name}" if name == "date" or name == "amount" and answer.value else None
    if reading.evidence == "contested" and any(agree(name, rival, answer.value) for rival in reading.rivals):
        return None  # the rules reader was in doubt between the two, and the model has settled it
    return f"{name} can be read as {said} or as {found}"


def _short(value: object) -> str:
    text = str(tidy(value))
    return text if len(text) <= 60 else f"{text[:57].rstrip()}..."


# What a person is told about an answer that is not certain enough.
_DOUBTS = {
    "label": "it is printed only once",
    "wording": "it was read out of a sentence",
    "worked out": "it is not printed and follows from other figures",
    "blank": "the form asks for it, but the space is empty or could not be read",
    "open": "the document says it is not settled yet",
    "unread": "the document may well give one, but none could be read",
    "absent": "the document does not mention it",
    "both found nothing": "neither reader found one",
    "rules alone": "the model did not find it",
    "model alone": "only the model found it",
    "model alone, weak proof": "only the model found it, and the words it quotes do not plainly say so",
    "model alone, no proof": "the model gave a value, but the words it quotes do not show it",
    "readers differ": "the two readers give different values",
    "readers differ, weak proof": "the model gives another value, and the words it quotes do not plainly say so",
    "readers differ, no proof": "the model gave another value, but the words it quotes do not show it",
}


def doubt(name: str, choice: Choice, reading: Reading) -> str:
    """Why an answer is uncertain, for the person who has to look at it."""
    if choice.value is None and choice.bucket in ("confirmed", "label", "wording", "contested", "worked out"):
        return f"{_short(reading.value)} was found, but a value found this way is wrong more often than right, so none is given"
    if choice.bucket == "contested":
        others = " or ".join(_short(rival) for rival in reading.rivals[:2])
        return "another part of the document would fit as well" if name == "description" or not others else f"it could also be {others}"
    return _DOUBTS.get(choice.bucket, "answers of this kind are often wrong")


def options(name: str, reading: Reading, answer: Answer | None, group: str) -> list[tuple[str, object]]:
    """The answers to choose from, the one to prefer at equal odds first.

    What the model says is only an option when it stands in the words that the model
    quotes, and these are in the document. Anything else could be invented, however
    often such answers happen to be right. Nor is a value that the published schema
    does not allow.
    """
    found = []
    if answer is not None and answer.value is not None and answer.stands:
        found.append(("model", tidy(answer.value)))
    if reading.value is not None:
        found.append(("rules", tidy(reading.value)))
    found = [(source, value) for source, value in found if allowed(name, value)]
    if group == "both agree":
        found = [("both", value) for _, value in found[:1]]
    return [*found, ("none", None)]


def choose(name: str, reading: Reading, answer: Answer | None, counts: dict | None = None) -> Choice:
    """The answer with the best record, and that record as its confidence."""
    group = bucket(name, reading, answer)
    path = "rules" if answer is None else "model"
    record = (_counts() if counts is None else counts).get(path, {}).get(group, {})
    ranked = [(chance(record.get(source, {}), name), value, source) for source, value in options(name, reading, answer, group)]
    odds, value, source = max(ranked, key=lambda option: option[0])
    return Choice(value, round(min(odds, CERTAIN), 2), group, source)


def chance(fields: dict[str, tuple[int, int]], name: str) -> float:
    """Share of right answers for one field, from the right and seen of every field in a bucket.

    A field may have been seen only a few times there, so its own share is mixed
    with the share over all fields. An empty bucket gives 0.5.
    """
    right, seen = (sum(pair[i] for pair in fields.values()) for i in (0, 1))
    overall = (right + 1) / (seen + 2)
    right, seen = fields.get(name, (0, 0))
    return (right + POOLED * overall) / (seen + POOLED)


def counted_with() -> dict:
    """Which replies were counted: the version of the prompt, the day, and the model if it was noted."""
    return _counts().get("replies", {})


@lru_cache(maxsize=1)
def _counts() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8")) if TABLE.exists() else {}
