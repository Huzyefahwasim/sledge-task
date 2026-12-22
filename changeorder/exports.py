"""JSON from another program, written out as the lines of a form.

A form prints "Contract No.: MS-1187", an export says {"contract": {"no": "MS-1187"}}. Here
every value gets a label made of the keys that lead to it. The keys also say what a value
belongs to: the date of a permit or the answer of one party must not pass for the date or
the status of the change order.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator

from .pasted import PARTY, is_a_date

_PAIR = re.compile(r'"(?P<key>[^"\n]{1,80})"\s*:\s*(?=["{\[\d-]|true\b|false\b|null\b)')
_STARTS = re.compile(r'\s*[\[{]\s*[\[{]?\s*"[^"\n]{1,80}"\s*:')
_MARK = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"|[\[\]{},]', re.S)
_BRACKET = re.compile(r"[\[{]")
_LEFT_OVER = re.compile(r"\s*(?:[\[\]{},][\s\[\]{},]*|```\w*\s*)")


def _figure(text: str) -> str:
    """A figure the way a form prints it: 3.0 is "3", 98000.5 is "98000.50" and 98000.00 keeps its cents."""
    whole, _, decimals = text.partition(".")
    return whole if decimals == "0" else text + "0" * (len(decimals) == 1)


_JSON = json.JSONDecoder(strict=False, parse_float=_figure)

# What an object is about. A date or a status only counts for us in one that is about the change order.
_WRAPPER = re.compile(r"(?:records?|data|documents?|export|forms?|payload|results?|response|body|fields|rows|value|header|general|info|meta(?:data)?)")
_OWN = re.compile(r"(?:co|cor|pco|sco|cco|rco|change(?: (?:order|request|notice|directive|proposal))*|modification|amendment|variation(?: (?:order|request))?)\b(?!.*\b(?:orders|requests|log|history)\b)")
_AN_ORDER = re.compile(r"\b(?:change (?:order|request|notice)|co|cor|pco|modification|amendment|variation)\b")
_WORKS = re.compile(r"\b(?:project|job|contract|subcontract|agreement|site|works?|scheme|improvement|development|file)\b")
_MONEY = re.compile(r"\b(?:amount|total|price|cost|sum|change|value)$")
_ITS_DATE = re.compile(r"(?i)(?:change order )?(?:dated?|date issued|issued? date)")
_NUMBER = frozenset("no nr nbr num number # id ref reference code".split())
_NEEDS_ITS_OWNER = _NUMBER | frozenset("date dated name title type status amount amt total value sum price cost days".split())
_ABOUT_THE_FILE = frozenset("export response meta metadata info".split())
_SAYS_A_STATUS = re.compile(r"(?i)\b(?:approved?|accepted|executed|pending|draft|submitted|review|rejected|denied|declined|void(?:ed)?|cancell?ed|withdrawn|open|not signed)\b")
_ALL_SAID_YES = re.compile(rf"(?:(?:{_WRAPPER.pattern}|{_OWN.pattern}) )*(?:is |fully )?(?:approved|accepted|executed)")
_SIGNED = re.compile(r"\b(?:signed|signatures?)(?: (?:on|at|date|name|by(?: \w+){0,2}))?$")
_HOW_LONG = re.compile(r"(?!add|extra|exten|change|net|this|granted|requested|delay|impact)(?:\w+ )?(?:days|time|duration)(?: days| remaining)?")
_ITEMS = re.compile(r"(?i)\b(?:items?|lines?|works?|tasks?|scope|description|reasons?|notes?|costs?|pricing|breakdown|materials?|labou?r|equipment)\b(?!.*\b(?:orders|history|log)\b)")
_A_DOCUMENT = 6  # an object with this many values is a change order of its own and not a line of a list
_MOST_COLUMNS = 40
_MOST_BREAKS = 20  # text that breaks off more often than this is no export


def json_to_form(text: str) -> tuple[str, bool]:
    """Write JSON out as the lines of a form, and tell whether all of it could be read.

    {"contract": {"no": "MS-1187", "city": "Harlow"}} becomes "Contract no: MS-1187" and
    "Contract city: Harlow". Text in front of the JSON and behind it stays as it is.
    """
    packed = _unpacked(text) if re.match(r'\s*"', text) else ""
    if _STARTS.match(packed):
        text = packed
    pairs = list(_PAIR.finditer(text))
    if len(pairs) < 3 and not _STARTS.match(text):
        return text, True
    out, logs, at, breaks, no_start = [], [], 0, 0, False
    for m in pairs:
        if m.start() < at:
            continue  # part of what was just read
        if breaks > _MOST_BREAKS:
            return text, False
        begin = m.start()
        while begin > at and text[begin - 1] in "[{ \t\n":
            begin -= 1
        bracket = _BRACKET.search(text, begin, m.start())
        try:
            value, end, whole = _read(text, bracket.start() if bracket else m.end())
            lines, more = _form(value if bracket else {m["key"]: value})
        except RecursionError:
            return text, False  # nested deeper than anything that makes sense
        except ValueError:
            breaks += 1
            continue
        out += [line for line in text[at:begin].split("\n") if not _LEFT_OVER.fullmatch(line)] + lines
        logs += more
        at, breaks, no_start = end, breaks + (not whole), no_start or not bracket
    out += [line for line in text[at:].split("\n") if not _LEFT_OVER.fullmatch(line)]
    if logs:
        logs[0] = "\f" + logs[0]  # on a page of its own, because a short form above it would count as part of the log
    form = "\n".join(out + logs).encode("utf8", "replace").decode("utf8")  # "\ud800" stands for half a letter, which cannot be printed
    return form, not breaks and not no_start


def _unpacked(value: object) -> object:
    """What is in a string that holds JSON itself, such as "{\\"no\\": 5}". Logs and databases keep it that way."""
    if isinstance(value, str) and re.match(r'\s*"?\s*[\[{]', value):
        try:
            return _JSON.decode(value.strip())
        except (ValueError, RecursionError):
            pass
    return value


def _read(text: str, start: int) -> tuple[object, int, bool]:
    """The JSON value at this place, where it ends and whether it is whole. When it breaks off, what is there of it."""
    try:
        return *_JSON.raw_decode(text, start), True
    except json.JSONDecodeError as broken:
        end = broken.pos
    piece, closing, last = text[start:end], [], 0
    for m in _MARK.finditer(piece):
        mark = m.group()
        if mark in "[{":
            closing.append("]" if mark == "[" else "}")
        elif mark in "]}":
            closing.pop()
        if mark[0] != '"':
            last = m.start() if mark == "," else m.end()
    tail = "".join(reversed(closing))
    if not piece[-1:].isalnum():  # a figure at the very end may have lost some of its digits
        try:
            return _JSON.decode(piece + tail), end, False
        except json.JSONDecodeError:
            pass
    return _JSON.decode(piece[:last] + tail), end, False


def _form(value: object) -> tuple[list[str], list[str]]:
    """The lines of a form for a JSON value, with a title and its own number and date on top, and those of its logs.

    A log is every list that is not about the work: earlier change orders, comments, steps of
    an approval. They hold dates and decisions that are not the ones of this change order.
    """
    lines, tables, logs = [], [], []
    entries = list(_entries(value))
    numbers = [entry for entry in entries if _is_its_number(entry[0])]
    if len(numbers) == 1:  # and a date below "Requested by" would be the one of a signature
        entries.sort(key=lambda entry: (entry is not numbers[0], not _ITS_DATE.fullmatch(entry[0])))
        lines.append("CHANGE ORDER")  # what stands under a title counts for more than what a log says
    for label, answer in entries:
        if isinstance(answer, str):
            lines += _answered(label, answer)
            continue
        table = isinstance(answer[0], dict)
        if not _ITEMS.search(label) and (table or sum(bool(_SAYS_A_STATUS.search(text)) for text in answer) > 1):
            logs += _log(label.lower(), answer)
        elif table:
            tables += _table(label, answer)
        else:
            lines += _answered(label, ("\n" if any(len(text) > 60 for text in answer) else ", ").join(answer))
    return lines + tables, logs


def _answered(label: str, answer: str) -> list[str]:
    """A label with its value, which can have several lines."""
    if "\n" in answer:
        return [f"{label}:", *answer.split("\n")]
    gap = " " if re.search(r"[A-Za-z]", answer) or is_a_date(answer) else "    "  # a bare figure only counts as a sum in a cell of its own
    return [f"{label}:{gap}{answer}"]


def _is_its_number(label: str) -> bool:
    ours = _OWN.match(label.lower())
    return bool(ours) and label[ours.end():].strip(" .") in _NUMBER


def _entries(value: object, path: tuple[str, ...] = ()) -> Iterator[tuple[str, str | list]]:
    """Every value with the label that its keys make. A list is given as a list, of objects or of texts."""
    value = _unpacked(value)
    if isinstance(value, dict):
        named = _with_units([(_spaced(key), inner) for key, inner in value.items()])
        beside = {name for name, _ in named}
        has_ours = any(_is_its_number(_label((*path, name))) or isinstance(inner, dict) and _OWN.fullmatch(name) for name, inner in named)
        for name, inner in named:
            others = _other_orders(name, inner, has_ours)
            below = (*path, _usual_name(name, inner, beside, path))
            yield from [(_label(below), others)] if others else _entries(inner, below)
    elif isinstance(value, list) and value and all(v and isinstance(v, dict) for v in value):
        names = tuple(name if _WRAPPER.fullmatch(name) else re.sub(r"s$", "", name) for name in path)
        of_ours = all(_WRAPPER.fullmatch(name) or _OWN.fullmatch(name) for name in names)
        fields = [_field(item) for item in value] if of_ours else []
        if of_ours and all(map(_is_a_document, value)):
            for document in value:
                yield from _entries(document, names)
        elif fields and all(fields):
            for name, inner in fields:
                yield from _entries(inner, (*path, name))
        else:
            yield _label(path), value
    elif isinstance(value, list) and len(value) > 1:
        yield _label(path), [_plain(v) for v in value]
    elif isinstance(value, list):
        yield from _entries(value[0], path) if value else [(_label(path), "")]
    else:
        answer = _answer(" ".join(path), value)
        yield _label(path, is_a_date(answer)), answer


def _field(item: dict) -> tuple[str, object] | None:
    """The name and the value in {"label": "Contract No.", "value": "MS-1187"}, which is how a form program saves a field."""
    item = {_spaced(key): value for key, value in item.items()}
    name = next((item[key] for key in ("label", "name", "field", "key", "question") if item.get(key)), None)
    answer = next((key for key in ("value", "answer") if key in item), None)
    return (_spaced(name), item[answer]) if isinstance(name, str) and answer else None


def _with_units(named: list[tuple[str, object]]) -> list[tuple[str, object]]:
    """Keep a figure and its unit together: {"value": 2, "unit": "weeks"} is not 2 days."""
    beside = [name for name, _ in named]
    unit = next((_plain(value) for name, value in named if name in ("unit", "units", "uom")), None)
    figure = next((name for name in ("quantity", "qty", "value", "number", "amount") if name in beside), None)
    return [(name, f"{_plain(value)} {unit}" if unit and name == figure else value) for name, value in named]


def _other_orders(name: str, value: object, has_ours: bool) -> list | None:
    """The change orders named beside ours, in a list or alone as in "previous change order": {"no": "004", "status": "Void"}."""
    if isinstance(value, dict) and _AN_ORDER.search(name) and not _OWN.match(name) and _NUMBER.intersection(map(_spaced, value)):
        return [value]
    return value if has_ours and isinstance(value, list) and all(v and isinstance(v, dict) for v in value) else None


def _is_a_document(value: dict) -> bool:
    return len(value) >= _A_DOCUMENT or any(isinstance(inner, dict) for inner in value.values())


def _table(label: str, items: list[dict]) -> list[str]:
    """A list of objects as rows. Its headings share one line, so that a "date" among them is not taken for the label of ours."""
    names, rows = _columns(items)
    return [f"{label} ({names})", *(f"| {row} |" for row in rows)]


def _log(label: str, entries: list) -> list[str]:
    """A list in which every row says that it is from a log, because a row such as "CHANGE ORDER 7" would be the end of the log."""
    names, rows = _columns(entries)
    return ["Log", f"Log of {label} ({names})", *(f"| Log of {label} {i}: | {row} |" for i, row in enumerate(rows, 1))]


def _columns(items: list) -> tuple[str, list[str]]:
    """The names of the columns and the rows, for a list of objects or of texts."""
    rows = [{name: _cell(name, _plain(text)) for name, text in (_entries(item) if isinstance(item, dict) else [("text", item)])} for item in items]
    names = list(dict.fromkeys(name for row in rows for name in row))
    if len(names) <= _MOST_COLUMNS:
        rows = [{name: row.get(name, "") for name in names} for row in rows]
    return ", ".join(names[:_MOST_COLUMNS]).lower(), [" | ".join(row.values()) for row in rows]


def _cell(name: str, text: str) -> str:
    """A value as a cell of such a row. The date and the status of an item get a word in front, because they are not those of the change order."""
    text = text.replace("|", "/").replace("\n", " ")
    return f"as of {text}" if is_a_date(text) else f"state {text}" if name in ("Status", "State") else text


def _answer(name: str, value: object) -> str:
    """What a form would print beside a label."""
    if (value in (None, "") or value is False) and _SIGNED.search(name):
        return "_" * 12  # the empty place on a form
    if isinstance(value, bool) and re.search(r"approv|accept|execut|sign", name) and not (value and _ALL_SAID_YES.fullmatch(name)):
        return str(value).lower()  # "owner approved: true" is one of them, and "false" can mean that nobody has answered yet
    text = _plain(value)
    if re.search(r"\b(?:date|dated|issued)\b", name):
        text = re.sub(r"^(\d{4}-\d\d-\d\d)T\S+$", r"\1", text)  # the hour is of no use, but "exported at" stays a time stamp
    return text


def _plain(value: object) -> str:
    if isinstance(value, (dict, list)):
        return ", ".join(_plain(v) for v in (value.values() if isinstance(value, dict) else value))
    if value is None or isinstance(value, bool):
        return {None: "", True: "yes", False: "no"}[value]
    text = str(value).replace("\r", "").strip()
    if "\n" in text:
        return text  # a whole document can be in there, with its columns
    if re.fullmatch(r"[A-Za-z]+(?:_[A-Za-z]+)+", text):
        return text.replace("_", " ")  # "PENDING_REVIEW"
    return re.sub(r"\s+", " ", text)


def _spaced(key: str) -> str:
    """The words of a key: "changeOrderNo", "change_order_no" and "Change Order No" all read the same."""
    return re.sub(r"(?<=[a-z\d])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|[\s_:]+|(?<=\w)-(?=\w)", " ", key).strip().lower()


def _usual_name(name: str, value: object, beside: set[str], path: tuple[str, ...]) -> str:
    """The name of a key, or the word that a form would use for it."""
    if name == "state" and isinstance(value, str) and _SAYS_A_STATUS.search(_plain(value)):
        return "status"
    if name in _ABOUT_THE_FILE and isinstance(value, dict) and not _is_a_document(value) and not _NUMBER & {*map(_spaced, value)}:
        return "export file"  # {"export": {"date": "2025-07-01", "by": "Rex"}} says when the file was made
    if re.search(r"\bid$", name) and (isinstance(value, int) or any(name[:-2] + other in beside for other in ("no", "num", "number"))):
        return "record id"  # the row in somebody's database, which nobody prints on a change order
    of_a_party = path and not _WRAPPER.fullmatch(path[-1]) and not _OWN.match(path[-1])
    if name in ("company", "organization", "organisation", "org", "firm") and of_a_party and isinstance(value, str) and not any("name" in other for other in beside):
        return "name"  # "requested_by": {"company": "City of Harlow"}
    return name


def _label(path: tuple[str, ...], dated: bool = False) -> str:
    """The label for a value: the last key, with the one above it where that says what the value belongs to."""
    above = [name for name in path[:-1] if not _WRAPPER.fullmatch(name)]
    name, owner = path[-1] if path else "list", above[-1] if above else ""
    ours = _OWN.match(owner)
    if name == "record id":
        pass
    elif ours or not owner:
        name = _of_ours(name, ours.group() if ours else "", dated)
    elif name in ("name", "full name") and not _WORKS.search(owner) or name in ("amount", "value") and _MONEY.search(owner):
        name = owner  # "originator": {"name": "Dana Whitlock"} and "net change": {"amount": 8600, "currency": "USD"}
    else:
        name = _of_another(name, owner, dated)
    if re.fullmatch(r"(?:net|this) (?:change|increase|decrease)", name):
        name += " amount"  # a form has a dollar sign to tell it from a number of days
    return name[:1].upper() + name[1:] or "Value"


def _of_ours(name: str, owner: str, dated: bool) -> str:
    """The name for a value of the change order itself. Only its number can have a prefix, as in "PCO no"."""
    if dated and re.fullmatch(r"issued(?: on| at)?", name):
        return "date issued"
    if owner and name in _NEEDS_ITS_OWNER:
        return f"{owner if name in _NUMBER else 'change order'} {name}"
    return name


def _of_another(name: str, owner: str, dated: bool) -> str:
    """The name for a value of something else, which must not pass for the date, the status or the days of the change order."""
    if owner in ("approval", "approvals") and name == "status":
        return "approval status"
    if owner in ("signature", "signatures", "signed by") and re.fullmatch(PARTY, name):
        return f"{name} signature"
    name = {"status": "state", "by": "person"}.get(name) or name.removeprefix(owner).strip()  # "Owner by: Theo Marsh" would be a signature
    owner = re.sub(r"\bquote$", "quotation", owner)  # "Quote amount" reads like the amount quoted for this change
    if dated and not re.search(r"complet|finish", name):  # "permit": {"date_issued": "2024-11-04"}
        name = re.sub(r"\b(?:date of issue|dated?|issued?(?: on| at)?)\b", "", name) + " as of"
    if _HOW_LONG.fullmatch(name) and re.fullmatch(r"contract|subcontract|agreement", owner):
        return f"{name} in the {owner}"  # "contract": {"days": 240}
    return " ".join([owner, *name.split()])
