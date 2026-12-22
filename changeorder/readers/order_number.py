"""The number of the change order."""

from __future__ import annotations

import re

from ..evidence import Candidate, Context, Reading, ends_in_a_sum, settle
from ..labels import Hit, below, find
from ..layout import Row
from ..parse import NUMBER_WORDS, tidy_order_number
from ..wording import fold

_KIND = (
    r"(?:change order(?: request| proposal| directive)?|(?:sub)?contract change(?: order| request)?|change(?: request| notice| directive)?|contract modification|modification|amendment"
    r"|variation(?: order| request)?|field directive|work order change|notice|order|co (?:request|proposal)(?= ?(?:no\b|:))|co)"
)
_SUFFIX = r"(?:[-. ]?r(?:ev)?\.? ?\d{1,2}|[a-z])?(?![\w/%]|[.,]\d|-\d| ?(?:x|sf|lf|ft|days?|percent|feet|foot|square|linear|cubic|yards?|inch|each)\b)"
_NUMBERED = re.compile(rf"\b{_KIND} ?(?:no\.?)? ?:? ?(?P<id>(?:co[- ]?)?\d{{1,5}}{_SUFFIX}|(?:{NUMBER_WORDS.pattern}))", re.I)
_PREFIX = r"(?:cor|pco|sco|cco|rco|vo|vr|fd|ewo|ccd|cwo|cop|mod p)"
_PREFIXED = re.compile(rf"\b(?P<id>{_PREFIX}(?:[- .]?|\) (?=no\b))(?:no\.? ?:? ?)?\d{{1,5}}{_SUFFIX})", re.I)
_OF_A_KIND = re.compile(rf"\b(?P<prefix>(?!sco|cco){_PREFIX}) no\W*$", re.I)  # SCO and CCO are only longer ways to write CO
_NO_BETWEEN = re.compile(r"(?i)(?<=[a-z])\W*(?:\b(?:no|nr|nbr|num|number)\b|#)[\s.:#]*(?=\d)")
_ANOTHER = re.compile(r"\b(?:original|replaced by|reissued as|replaces|(?:takes|took) the place of|supersede[sd]?(?: by)?|separate from|seperate from|instead of|combined with|went into|see also|use|counts?|includes?|reference|ref|linked(?: to)?|related(?: to)?)\W*(?:\w+ ){0,2}$")
_ANOTHER_ORDER = re.compile(r"\b(?:purchase|work|delivery|task|job|service|sales) $")
_BESIDE = re.compile(r"\b(?:before|after|from|until|with|into|and|previous|like|to) *(?:contract )?$")
_OTHER_ONE = re.compile(r"^ (?:was|were|covered|had|is closed|(?:is|has been) (?:already )?(?:paid|done|finished|complete)|already)\b|^\W+(?:you|we|they) (?:already|have already)\b")
_APPROVING = re.compile(r"\b(?:approve|approving|approval of|authorize|execute)\W*(?:\w+ ){0,2}$")
_PUT_OFF = re.compile(r"\b(?:tabled|postponed|deferred|put off|held over)\b")
_MORE_OF_THEM = re.compile(r"^(?:\d+)? (?:additional|extra|new|more|further|existing)\b")
_ANY_NOUN = re.compile(r"^ (?!(?:dated?|for|to|is|was|on|of|and|at|in|by|with|from|has|as|under|per|r(?:ev\w*)?|which|that|will|adds?|requests?|the|an?|we|i|please|approved?|attached|totals?|covers|below|above|if|when)\b)[a-z]{3,}")
_A_FIGURE_OF = re.compile(  # "Days added by this change order: 8" and "Amount of change order: 950.00" ask for a figure
    rf"\b(?:amount|cost|price|value|total|sum|increase|decrease|add|deduct|credit|days?|weeks|time)\b.{{0,30}}\b(?:of|by|for|in|to|from|with|this) (?:the |this )?{_KIND}$")
_RANGE_AFTER = re.compile(r"^ ?(?:,|through|thru|to|and|&|-|a|\u00e0) ?(?:no )?\w*\d")
_RANGE_BEFORE = re.compile(r"(?:\b(?:no|orders?|cos?|cors?|pcos?)\W{0,3}|^|[,&] ?)\d{1,3} ?(?:,|through|thru|to|and|&) ?$")


_STREET = r"\d{1,5} +(?:[\w.'-]+ +){1,3}(?:street|st|road|rd|avenue|ave|lane|ln|drive|dr|boulevard|blvd|way|court|ct|highway|hwy|parkway|pkwy|place|pl)\b"


def names_an_order(words: str) -> bool:
    """True when the folded text mentions a change order by its number."""
    return bool(_NUMBERED.search(words) or _PREFIXED.search(words))


_BY_NUMBER = re.compile(r"\b(?:change orders?|cos?|amendments?|modifications?|variations?)[ :#-]{1,2}(?:no )?[ :#-]{0,2}0*(?P<first>\d{1,4})\b(?![.,]\d)(?: ?(?:to|through|thru|and|-) ?(?:co ?)?0*(?P<last>\d{1,4})\b)?")
_ONLY_MENTIONED = re.compile(r"\b(?:replac\w+|supersed\w+|voids?|cancel\w*|addition to|after|before|since|like|unlike|besides|than|as with|as in|to|from|see|per|top of|becomes?) (?:our |the )?$")
_A_NEW_SUBJECT = re.compile(r"\b(?:this|our|now|and (?:also )?(?:adds?|deducts?|gives?)|the extra)\b|, (?:the|it|we)\b")


def about_another_order(before: str, own_number: str | None, after: str = "") -> bool:
    """True when the figure between two folded texts belongs to another change order, as in "change order 4 was approved for $2,100.00" on number 5."""
    own = [int(n) for n in re.findall(r"\d+", own_number or "")]

    def another(named: re.Match | None) -> bool:
        return bool(own and named) and not any(int(named["first"]) <= n <= int(named["last"] or named["first"]) for n in own)

    named, behind = next(reversed(list(_BY_NUMBER.finditer(before))), None), _BY_NUMBER.search(after)
    if another(named) and not _ONLY_MENTIONED.search(before[: named.start()]) and not _A_NEW_SUBJECT.search(before[named.end():]):
        return True
    return another(behind) and bool(re.fullmatch(r"\W*(?:(?!contract|this|and)\w+ ){0,5}(?:by|of|in|for|under|from|on|with|\() ?", after[: behind.start()]))


def _bare_number(number: str) -> str:
    """The number without its prefix, so that "COR 14" and "14" count as the same one."""
    return re.sub(r"^[A-Z]{1,4}[-. ]*0*(?=\d)", "", number.upper())


def _with_prefix(number: str | None, hit: Hit) -> str | None:
    """"PCO No.: 014" is PCO 014, just as if it were printed without the "No."."""
    kind = _OF_A_KIND.search(fold(hit.label.partition(":")[0].rsplit(hit.text, 1)[0]).text)
    if not number or not kind or not number[0].isdigit():
        return number
    return f"{kind['prefix'].upper()} {re.match(r'0*', hit.text)[0] if number[0] != '0' else ''}{number}"


_COUNTED = re.compile(rf"(?P<verb>(?!(?:{_PREFIX}|co|no|amendment|modification|variation)\b)[a-z]+ )?\d+(?= [a-z])", re.I)  # but not "5 - Roof drains"


def _counts_things(hit: Hit) -> bool:
    """True for "Add 2 outlets in the lobby" on the line under a title, which says what the change is."""
    counted = _COUNTED.match(hit.text)
    return bool(counted and hit.where != "same" and (counted["verb"] or hit.score < 2.5) and _ANY_NOUN.match(f" {fold(hit.text[counted.end():]).text.strip()}"))


def _is_an_address(text: str, start: int) -> bool:
    """True for the state in "Dunmore Springs, CO 80899" and the firm in "Tallgrass Roofing Co. 418 Elevator Road"."""
    firm = re.match(r"Co\. ", text[start:]) or re.match(rf"co\b\W*{_STREET}", text[start:], re.I)
    return bool(re.match(r"CO\W*\d{5}\b", text[start:]) or firm and re.search(r"[A-Z&][\w&'’.-]*\s+$", text[:start]))


def _work_orders(context: Context) -> list[Candidate]:
    """The "Work Order No." on a form that calls its change orders work orders. Anywhere else it is a different number."""
    if not any(re.fullmatch(r"(?:extra |change )?work order", fold(row.text).text.strip()) for row in context.rows[:10]):
        return []
    found = []
    for i, row in enumerate(context.rows):
        for k, cell in enumerate(row.cells):
            m = re.match(r"work order no\b\W*(.*)$", fold(cell.text).text)
            beside = m and (m[1] or (row.cells[k + 1].text if k + 1 < len(row.cells) else ""))
            value = beside and tidy_order_number(beside) or m and tidy_order_number(below(context.rows, i, k))
            if value:
                found.append(context.candidate(value, 3.0, "label", i, row.text))
    return found


_TITLE = re.compile(r"(?:\w+ ){0,2}(?:change (?:order|request|notice|directive)|contract modification|modification|amendment|variation(?: order)?)(?: (?:form|request|proposal))?")


def _under_the_title(rows: list[Row], hit: Hit) -> bool:
    """True for "No. 5" or "Number: 5" beside or right under "CHANGE ORDER"."""
    over = rows[hit.row - 1].cells if hit.row else []
    return hit.where == "same" and any(_TITLE.fullmatch(fold(cell.text).text.strip(" :.-")) for cell in (*over, *rows[hit.row].cells))


_GOES_ON = re.compile(r"^ (?:is|was|were|has|had|will|shall|can|may|must|does|did|covers?|covered|adds?|added|says?|included?)\b")


def _in_a_sentence(printed: str, before: str, after: str) -> bool:
    """True for "This follows Change Order No. 3." and "Change Order No. 3 is void.", but not for "Re: Change Order No. 5, roof drains."."""
    before = before.strip()
    return bool(re.search(r"[a-z0-9)]\.\W*$", printed)) and (bool(before) and not before.endswith(":") or bool(_GOES_ON.match(after)))


_SUM_LAST = re.compile(r"[$£€] ?[\d.,]*\d\W*$")


def _among_sums(rows: list[Row], i: int) -> bool:
    """True for "Change Order No. 1   $2,350.00", which is an earlier change order in the list that leads to the new sum.

    In one piece, as in "Change Order No. 1: $2,350.00", it needs another sum in the line above or below.
    """
    sums = [bool(_SUM_LAST.search(row.text)) for row in rows[max(0, i - 1): i + 2]]
    return ends_in_a_sum(rows[i]) or bool(_SUM_LAST.search(rows[i].text)) and sum(sums) > 1


def read_order_number(context: Context) -> Reading:
    candidates = []
    for hit in find(context.rows, "change_order_number", lambda t: tidy_order_number(t) is not None, context.running):
        if hit.score < 2 and hit.where not in ("same", "right") and len(context.rows[hit.row].cells) >= 3:
            continue  # "No." at the top of a table
        if hit.where == "same" and (len(hit.text.split()) > 8 or _GOES_ON.match(re.sub(r"^\S+", "", fold(hit.text).text))):
            continue  # a whole sentence, which is read further down
        if _A_FIGURE_OF.search(fold(hit.label.partition(":")[0]).text.strip()) or _MORE_OF_THEM.match(fold(hit.text).text) or _counts_things(hit):
            continue
        value = _with_prefix(tidy_order_number(hit.text), hit) if hit.text else None
        earlier = bool(value) and _among_sums(context.rows, hit.row)
        only_a_title = hit.where == "blank" and hit.score < 2.5  # "CHANGE ORDER" on its own does not ask for a number
        score = max(hit.score, 2.8) if value and hit.score < 2 and _under_the_title(context.rows, hit) else hit.score
        candidates.append(context.candidate(value, score - 0.9 * earlier - 0.3 * only_a_title, "label" if value else "blank", hit.row, hit.quote))
    candidates += _work_orders(context)
    titled = any(c.value and c.score >= 2.8 for c in candidates)
    for first, last, text in context.pieces():
        folded = fold(text)
        for pattern, base in ((_PREFIXED, 2.3), (_NUMBERED, 2.1)):
            for m in pattern.finditer(folded.text):
                before, after = folded.text[max(0, m.start() - 45): m.start()], folded.text[m.end(): m.end() + 24]
                if _ANOTHER.search(before) or _RANGE_AFTER.match(after) or _RANGE_BEFORE.search(before):
                    continue
                if ":" in m.group() and _A_FIGURE_OF.search((before + m.group()).rpartition(":")[0].rstrip()):
                    continue
                if _ANOTHER_ORDER.search(before) and m.group().startswith("order") or _is_an_address(text, folded.original_start(m.start())):
                    continue
                if ")" in m["id"] and len(folded.text[: m.start()].split()) > 4:
                    continue  # "Potential Change Order (PCO) No. 12" is a title, in a sentence it is mostly a different one
                loose = re.match(r"(?:change|order|notice) ?:? ?\w+$", m.group())
                if _MORE_OF_THEM.match(after) or loose and _ANY_NOUN.match(after):
                    continue  # "CHANGE ORDER: 2 ADDITIONAL LIGHT POLES" and "change 4 receptacles"
                printed = _NO_BETWEEN.sub(" ", text[folded.original_start(m.start("id")): folded.original_end(m.end("id"))])
                value = tidy_order_number(printed) or tidy_order_number(m["id"])
                if value is None:
                    continue
                short = len(folded.text) < 60 and not _in_a_sentence(text, folded.text[: m.start()], folded.text[m.end():])
                among_sums = short and _among_sums(context.rows, first)
                score = base - 0.5 * bool(_BESIDE.search(before)) - 1.0 * bool(_OTHER_ONE.match(after)) + 0.4 * bool(re.search(r"\bthis (?:is )?(?:our |a |the )?$", before))
                score += 0.5 * (short and not among_sums and m.start() < 25) + 0.2 * (first < 10) + 0.4 * (not titled and bool(_APPROVING.search(before))) - 1.0 * bool(_PUT_OFF.search(folded.text[m.end():]))
                row = first + int((last - first) * m.start() / max(len(folded.text), 1))
                candidates.append(context.candidate(value, score, "label" if short else "wording", row, text))
    return settle(context, candidates, lambda a, b: _bare_number(a) == _bare_number(b))
