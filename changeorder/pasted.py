"""A form copied out of a PDF, with single blanks where the gaps between its columns were."""

from __future__ import annotations

import re
from functools import lru_cache

from .parse import Found, find_dates, find_money
from .wording import VOCABULARY, fold

PARTY = (
    r"(?:(?:general|prime|district|city|county|town|village|resident|consulting|project) )?"
    r"(?:contractor|subcontractor|owner|architect|engineer|client|customer|consultant|inspector|manager|superintendent)")
_CONTRACT = r"(?:contract|subcontract|agreement)"
_LABELS = {kind: re.compile(pattern) for kind, pattern in {
    "title": r"(?:project|job)(?: (?:name|title|location))?|name of (?:the )?(?:project|job)|location",
    "code": rf"(?:{_CONTRACT}|project|job|bid|purchase order|po|file) (?:no|id)",
    "order": r"(?:change order|change request|contract change order|change|co|pco|cor|cco|sco|rco|modification|amendment|variation(?: order)?) no",
    "date": rf"(?:(?:issue|effective|{_CONTRACT}|change order|co|completion|start|request|revision) )?date(?: (?:issued|prepared|submitted|signed|requested|of issue))?",
    "name": rf"(?:requested|submitted|prepared|issued|approved|authorized|initiated|proposed|ordered|recommended|accepted) by|originator|requester|{PARTY}(?: (?:signature|representative))?|signature",
    "sum": rf"(?:(?:original|new|revised|current|adjusted|amended|previous|prior) )?{_CONTRACT} (?:price|sum|amount|value)|(?:prior|previous|this|net|total) (?:contract )?changes?(?: orders?)?(?: (?:amount|total))?"
           r"|(?:change order|co|change|net|total) (?:amount|total|price|cost|value)|amount",
    "count": r"(?:(?:calendar|working|additional|added|extra) )?days(?: (?:added|requested|granted|approved))?|(?:time|schedule) (?:extension|impact|change)",
    "status": r"(?:approval )?status",
}.items()}
_LABEL_WORDS = frozenset(word for pattern in _LABELS.values() for word in re.findall(r"[a-z]{2,}", pattern.pattern)) | {":"}
_LONGEST = {"title": 12, "name": 8, "code": 4, "order": 4, "date": 4, "sum": 3, "count": 3, "status": 3}
_WORDS_ONLY = ("title", "name")
_NOTHING = re.compile(r"(?i)n/?a|none|tb[dac]|-+|\u2013|\u2014")
_LIKE_A_CODE = r"(?!P?CO\b|COR\b)(?=\S*\d)[A-Z\d][A-Z\d-]{1,3}(?= [A-Z][A-Za-z])"  # the first word of "H2O Pumps LLC" and "I-95 Overlay"
_COUNTED = r"#?\d{1,4}(?:st|nd|rd|th)?[A-Z]?,?"  # in "2nd Avenue Pump Station" and "Pier 7"
_VALUES = {
    "title": re.compile(rf"(?=.*[A-Za-z]{{2}})(?:{_LIKE_A_CODE}|{_COUNTED}|[A-Z#][^\s\d]*)(?: (?:{_LIKE_A_CODE}|{_COUNTED}|[^\s\d]+))*"),
    "name": re.compile(rf"(?:/s/ )?(?:\d{{1,2}} (?=[A-Z]))?(?:{_LIKE_A_CODE}|[A-Z][^\s\d/]*|[a-z]{{1,3}}(?= ))(?: (?:{_LIKE_A_CODE}|[A-Z&][^\s\d/]*|[a-z]{{1,3}}))*"),
    "code": re.compile(r"#?(?=\S*\d)[A-Z\d][\w./-]*|[A-Z]{1,5}(?: \d+){1,3}(?: [A-Z])?"),
    "order": re.compile(r"#?(?=\S*\d)[A-Z\d][\w./-]*|(?:(?:[A-Z]{1,5}|No\.?|#) )?\d{1,5}[A-Z]?(?: (?:R|Rev\.? ?)\d{1,2})?"),
    "count": re.compile(r"[-+(]?\d{1,4}\)?(?: (?:calendar |working |business )?days?)?", re.I),
    "status": re.compile(r"(?:approved|pending|rejected|denied|void(?:ed)?|draft|open|submitted|executed|under review|not approved)", re.I),
}
_ONE_CELL = re.compile(r"\s{0,8}\S+(?: \S+){2,39}\s*")


def align_rows(lines: list[str]) -> list[str]:
    """Give a row of labels and the row of values below it their columns back.

    "Contract No. Change Order No. Date" over "MS-1187 4 06/03/2025" can only be cut in one
    way, because every label asks for another kind of value. Where more than one way fits,
    the lines stay as they are.
    """
    filled = [i for i, line in enumerate(lines) if line.strip()]  # some programs put an empty line behind every line
    texts = [lines[i] for i in filled]
    out, at, k = [], 0, 0
    while k + 1 < len(texts):
        next_is_close = k + 2 < len(texts) and filled[k + 2] - filled[k + 1] <= filled[k + 1] - filled[k]
        rows = _aligned(texts, k, next_is_close)
        if rows:
            out += lines[at: filled[k]] + rows
            at = filled[k + 1] + 1
        k += 2 if rows else 1
    return out + lines[at:]


def _aligned(lines: list[str], i: int, next_is_close: bool) -> list[str] | None:
    """The lines that take the place of a row of labels and a row of values, or None when these two are nothing of the kind."""
    if not all(map(_ONE_CELL.fullmatch, lines[i: i + 2])) or re.search(r"[\d|'\u2019]", lines[i]) or not re.search(r"\d", lines[i + 1]):
        return None  # among others "Architect's Project No.", which would pass for two labels
    labels = _known_labels(lines[i])
    kinds = [kind for _, kind in labels]
    if len(labels) < 3 or not any(kind in ("title", "code", "order", "name") or re.search(r"(?i)contract|change", label) for label, kind in labels):
        return None
    words = lines[i + 1].split()
    ways = _divide(kinds, words)
    values = [" ".join(words[slice(*min(way))]) if len(way) == 1 else None for way in ways]
    if not all(ways) or "" in values or any(value is None and kind not in _WORDS_ONLY for value, kind in zip(values, kinds)) or _is_a_list(lines, i, kinds):
        return None
    if None in values or next_is_close and any(kind in _WORDS_ONLY for kind in kinds) and _runs_on(lines[i + 2]):
        return lines[i: i + 2] + _figures(labels, values)
    return _side_by_side(labels, values)


def _figures(labels: list[tuple[str, str]], values: list[str | None]) -> list[str]:
    """What is certain in a row where a name stands beside a name, with no border between them that could be seen."""
    dated = any(kind in ("title", "code", "order") for _, kind in labels)  # under names alone it is the date of a signature
    return [f"{label}:    {value}" for (label, kind), value in zip(labels, values) if value and kind not in _WORDS_ONLY and (dated or kind != "date")]


def _side_by_side(labels: list[tuple[str, str]], values: list[str]) -> list[str]:
    """Every label with its value. Signatures and their dates stay in columns, because their places show which date is whose."""
    names = [label for label, _ in labels]
    if len(set(names)) == len(names) and not any("signature" in name.lower() for name in names):
        return [f"{name}:    {value}".rstrip() for name, value in zip(names, values)]
    widths = [max(len(name), len(value)) + 4 for name, value in zip(names, values)]
    return ["".join(text.ljust(width) for text, width in zip(row, widths)).rstrip() for row in (names, values)]


def _known_labels(line: str) -> list[tuple[str, str]]:
    """The labels of a line, each with the kind of value it asks for. Nothing when there are other words in the line."""
    folded = fold(line.replace("#", "\u2116"))  # in front of a long word a "#" counts as part of a frame
    words = list(re.finditer(r"[^\s:]+|:", folded.text))
    if any(word.group() not in _LABEL_WORDS for word in words):
        return []
    rest: dict[int, list[tuple[str, str]]] = {len(words): []}
    for i in reversed(range(len(words))):
        for j in range(min(i + 5, len(words)), i, -1):  # the longest label that leaves only labels behind it
            text = folded.text[words[i].start(): words[j - 1].end()]
            kind = next((kind for kind, pattern in _LABELS.items() if pattern.fullmatch(text)), None)
            after = j + (j < len(words) and words[j].group() == ":")
            if kind and after in rest:
                rest[i] = [(line[folded.original_start(words[i].start()): folded.original_end(words[j - 1].end())], kind), *rest[after]]
                break
    return rest.get(0, [])


def _divide(kinds: list[str], words: list[str]) -> list[set[tuple[int, int]]]:
    """For every label the stretches of words it can have when all labels together use up all the words. A label can also have none."""
    spans, starts = [], {0}
    for kind in kinds:
        spans.append({(a, b) for a in starts for b in range(a, min(a + _LONGEST[kind], len(words)) + 1) if a == b or _fits(kind, " ".join(words[a:b]))})
        starts = {b for _, b in spans[-1]}
    ways, ends = [], {len(words)}
    for options in reversed(spans):
        ways.append({(a, b) for a, b in options if b in ends})
        ends = {a for a, _ in ways[-1]}
    return ways[::-1]


@lru_cache(maxsize=20000)
def _fits(kind: str, text: str) -> bool:
    """True when a text can be the answer to a label of this kind."""
    if _NOTHING.fullmatch(text):
        return True
    if kind in ("date", "sum"):
        return is_a_date(text) if kind == "date" else _is_a_sum(text)
    return bool(_VALUES[kind].fullmatch(text)) and not is_a_date(text) and not _is_a_sum(text)


def is_a_date(text: str) -> bool:
    """True for a date with nothing around it."""
    return len(text) < 40 and _is_all(find_dates(text), text)


def _is_a_sum(text: str) -> bool:
    return bool(re.search(r"[$\u00a3\u20ac\u20b9]|\d[.,]\d\d\b|\d,\d{3}\b", text)) and _is_all(find_money(text, need_symbol=False), text)


def _is_all(found: list[Found], text: str) -> bool:
    return len(found) == 1 and (found[0].start, found[0].end) == (0, len(text))


def _is_a_list(lines: list[str], i: int, kinds: list[str]) -> bool:
    """True when the labels are the headings of a table with more than one row, or of a list of earlier change orders."""
    if "order" in kinds and i and len(lines[i - 1].split()) <= 8 and re.search(r"(?i)\b(?:previous|prior|earlier|log|history|to date)\b", lines[i - 1]):
        return True
    following = lines[i + 2].split()[:40] if i + 2 < len(lines) else []
    figures, here = (sum(bool(re.search(r"\d", word)) for word in words) for words in (following, lines[i + 1].split()))
    if following and re.match(r"(?i)(?:sub|grand)?totals?\b", following[0]):
        return True
    return figures >= min(here, 2) and all(_divide(kinds, following))


def _runs_on(line: str) -> bool:
    """True for a short line such as "Phase 2 Upgrade", which can be the rest of a name that did not fit into its box."""
    return len(line.split()) <= 4 and not line.rstrip().endswith(":") and not any(word in VOCABULARY for word in fold(line).text.split())
