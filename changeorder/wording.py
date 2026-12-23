"""Read the wording of a form even when the scan has damaged it.

Labels are matched on a folded copy of the text: lower case, "No.", "#" and
"Number" all written the same way, and words such as "C0NTRACT" or "Cbntractor"
put right. The folded copy keeps track of where each piece came from, so a value
is always cut out of the original text and never out of the repaired one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

# Words that turn up in the labels and set phrases of change orders. Close
# variants are listed as well so that "changes" is not mistaken for a damaged
# "change".
VOCABULARY = frozenset(
    """
    accepted acceptance add added addition additional adjusted adjustment agency agreement
    alternate alternates amended amendment amount amounts and approval approvals approve approved approximate architect
    attachment attachments authorization authorized basis bid budget business by calendar
    cancelled carried change changed changes client comments company complete completed completion consultant
    construction contract contracted contracting contractor contractors contracts cost costs county
    credit current customer date dated day days declined decrease decreased decreases deduct
    deducted deduction deductive delay denied department description design designer detail details
    directed directive district document draft effective engineer engineering estimate
    estimated executed extended extension federal field final following follows form from general
    increase increased increases impact initiated initiator instruction invoice item items issued job
    justification location manager material materials modification modified month name net
    new notice number order ordered orders original originated originator other owner owners
    page party pending percent phone position potential prepared previous previously price
    pricing prime prior proceed project projects proposal proposed purchase quantity
    quotation quote reason reasons received recommended record reference region rejected
    request requested requester requesting requestor requests required revised revision
    schedule scheduled scope section sheet shortened signature signatures signed site slip specification
    specifications standard state status subcontract subcontractor subject submitted
    submittal submission submitter substantial subtotal sum summary supplier term terms the this ticket time times
    contracting development improvement improvements jobsite programme scheme title total unchanged under unit update value variation vendor void voided will withdrawn work
    working after agree agreed agrees asked before made mod more who
    contact contacts contacted construct contrast country valuation valuations protect protected projector sending bending lending ponding expansion
    """.split()
)

_COUNTING = frozenset("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen twenty thirty".split())
_LOOKALIKES = str.maketrans({"0": "o", "1": "l", "5": "s", "8": "b", "|": "l", "!": "l", "$": "s", "6": "b"})
_ALIKE = {"c": "e", "e": "c", "b": "h", "n": "u", "u": "n", "i": "l", "l": "i"}
_SHAPES = [("rn", "m"), ("vv", "w"), ("ii", "u"), ("cl", "d"), ("li", "h"), ("l", "i"), ("tl", "h")]
_NUMBER_LABEL = {"no", "num", "nbr", "nr", "number", "nos", "n0", "n°", "nº", "№", "#"}

# Trade shorthand, written out so that one pattern covers every spelling.
SHORT_FORMS = {
    "chg": "change", "chng": "change", "chgs": "changes", "ord": "order", "c.o": "co", "c0": "co", "cos": "co",
    "amt": "amount", "agrmt": "agreement", "agmt": "agreement", "cont": "contract", "contr": "contract",
    "cntrct": "contract", "ctr": "contract", "subcontr": "subcontract", "constr": "construction",
    "proj": "project", "req": "requested", "orig": "original", "curr": "current", "prev": "previous",
    "desc": "description", "descr": "description", "incl": "including", "sched": "schedule",
    "t0": "to", "tbe": "the", "thc": "the", "tlie": "the", "ofthe": "of the", "progr": "programme",
    "mod": "modification", "mods": "modifications", "est": "estimate", "ident": "no", "ext": "extension",
}


@lru_cache(maxsize=20000)
def _edits(a: str, b: str, limit: int) -> int:
    """How many single letter edits turn a into b. Anything over the limit counts as limit + 1."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        new = [i]
        for j, cb in enumerate(b, 1):
            new.append(min(row[j] + 1, new[-1] + 1, row[j - 1] + (ca != cb)))
        if min(new) > limit:
            return limit + 1
        row = new
    return min(row[-1], limit + 1)


@lru_cache(maxsize=20000)
def repair(word: str) -> tuple[str, bool]:
    """Return the word as it was probably printed, and whether it needed a repair."""
    low = word.lower().strip("'’`\".~-")
    if low in VOCABULARY or len(low) < 3:
        return low, False
    letters = re.sub(r"[^a-z]", "", low.translate(_LOOKALIKES))
    damaged = letters != low
    if damaged and sum(ch.isdigit() for ch in low) > len(low) / 2:
        return low, False
    if damaged and (letters in VOCABULARY or letters in _COUNTING):
        return letters, True
    for wrong, right in _SHAPES:
        fixed = letters.replace(wrong, right)
        if fixed in VOCABULARY and len(fixed) >= 4:
            return fixed, True
    for i, ch in enumerate(letters):
        for other in _ALIKE.get(ch, ""):
            swapped = letters[:i] + other + letters[i + 1:]
            if len(letters) >= 4 and swapped in VOCABULARY:
                return swapped, True
    limit = 2 if len(letters) >= 9 else 1 if len(letters) >= 6 else 0
    if limit:
        candidates = (word for word in VOCABULARY if word[0] == letters[0] or damaged or len(letters) >= 7 and word[1:] == letters[1:])
        edits, closest = min(((_edits(letters, word, limit), word) for word in candidates), default=(limit + 1, ""))
        if edits <= limit:
            return closest, True
    return low, False


_PIECE = re.compile(r"[:#_()\[\]|/,;*?]|[^\s:#_()\[\]|/,;*?]+")


@dataclass
class Folded:
    """Folded text plus, for every character of it, the matching place in the original."""

    text: str
    origin: list[int]
    ends: list[int]

    def original_start(self, i: int) -> int:
        return self.origin[i] if i < len(self.origin) else (self.ends[-1] if self.ends else 0)

    def original_end(self, i: int) -> int:
        return self.ends[i - 1] if i else 0


@lru_cache(maxsize=20000)
def fold(text: str) -> Folded:
    """Fold a line of text for label matching."""
    pieces = [(m.group(), m.start(), m.end()) for m in _PIECE.finditer(text)]
    out: list[str] = []
    origin: list[int] = []
    ends: list[int] = []
    previous_end = None
    i = 0
    while i < len(pieces):
        raw, start, end = pieces[i]
        low = raw.lower().rstrip(".")
        slashed = "".join(p[0] for p in pieces[i:i + 3]).lower()
        if slashed in ("c/o", "s/c"):
            word, end = ("co" if slashed == "c/o" else "subcontract"), pieces[i + 2][2]
            i += 2
        elif raw == "#" and i + 1 < len(pieces) and len(pieces[i + 1][0]) > 3 and pieces[i + 1][0].isalpha():
            word = ""  # part of a frame: "#  APPROVED  9/12/25  #"
        elif low in _NUMBER_LABEL:
            word = "no"
        elif low in SHORT_FORMS:
            word = SHORT_FORMS[low]
        elif raw in ":()[]/,;*|_?":
            word = "" if raw == "_" else raw
        else:
            word, fixed = repair(raw)
            word = "no" if word == "number" else word
            joined = None
            if not fixed and word not in VOCABULARY and i + 1 < len(pieces) and pieces[i + 1][0].isalpha():
                both = (raw + pieces[i + 1][0]).lower()
                if both in VOCABULARY and pieces[i + 1][0].lower() not in VOCABULARY:
                    joined = both
            if joined:
                word, end, fixed = joined, pieces[i + 1][2], True
                i += 1
            elif word not in VOCABULARY and len(word) >= 7 and word.isalpha():
                for cut in range(3, len(word) - 2):
                    if word[:cut] in VOCABULARY and word[cut:] in VOCABULARY:
                        word, fixed = f"{word[:cut]} {word[cut:]}", True
                        break
        i += 1
        if not word:
            previous_end = end if previous_end is None else previous_end
            continue
        gap = previous_end is not None and (text[previous_end:start].strip("_") != "" or text[previous_end:start].isspace())
        if out and (gap or (word[0].isalnum() and out[-1][-1:].isalnum())):
            out.append(" ")
            origin.append(start)
            ends.append(ends[-1])
        out.append(word)
        for k in range(len(word)):
            origin.append(start)
            ends.append(end if k == len(word) - 1 else start)
        previous_end = end
    return Folded("".join(out), origin, ends)


_BOX = re.compile(r"\[\s*_?([xX*\u2022]?)_?\s*\]|\(\s*_?([xX*\u2022]?)_?\s*\)")
_CIRCLES = str.maketrans({"\u25cb": "( )", "\u25ef": "( )", "\u25cf": "(X)", "\u25c9": "(X)"})  # "\u25cb Approved  \u25cf Denied", while one kind alone is the bullet of a list
_RULED_BOX = [(re.compile(r"(?<!_)_+\s*[xX]\s*_+\s*-?\s*(?=(?:YES|NO)\b)", re.I), "[X] "), (re.compile(r"(?<!_)_{3,}\s*-\s*(?=YES\b|NO\b|\()|(?<!_)_{2,}\s*(?=(?:YES|NO)\b)", re.I), "[ ] ")]

# "___ Increase   _X_ Decrease": the ruled lines are boxes, which only shows by the mark on one of them.
_OFFERED = r"(?:increased?|decreased?|unchanged|no change|add(?:ition)?|deduct(?:ion)?|yes|no|approved?|accepted?|denied|rejected|declined)\b"
_RULED_MARK = re.compile(r"(?<!_)_+\s*x\s*_+", re.I)
_MARKS_A_CHOICE = re.compile(rf"{_RULED_MARK.pattern}\s*{_OFFERED}|\b{_OFFERED}\s*{_RULED_MARK.pattern}", re.I)
_RULED_LINE = re.compile(rf"(\b{_OFFERED}\s*)?(?<!_)_{{2,}}(?(1)|(?=\s*{_OFFERED}))", re.I)
_LONE_LINE = re.compile(r"\s*(?:_{2,}\s*(?:increased?|decreased?|add|deduct)|(?:increased?|decreased?|add|deduct)\s+_{2,})\W*", re.I)
_ENDS_OFFERED = re.compile(rf"\b{_OFFERED}\s*$", re.I)
_BOTH_WAYS = re.compile(  # side by side, and not "increase or decrease" or "Add/Deduct"
    r"\b(?:(?P<up>increased?|add)|(?P<down>decreased?|deduct))\b(?:[^\w:,/$+-]|_|\b[xo]\b){2,}(?(up)(?:decreased?|deduct)|(?:increased?|add))\b", re.I)

# "will be (increased) (decreased) (unchanged) by" is printed for somebody to strike out
# two of the three. Plain text does not show which, so all it says is that something changed.
_WAY = r"[(\[]?\b(?:increased|decreased|unchanged|not changed)\b[)\]]?"
_CHOICES = re.compile(rf"{_WAY}(?:[\s,/]*(?:\bor\b)?[\s,/]*{_WAY})+", re.I)
_DIRECTION = re.compile(r"\s*(?:increased?|decreased?|unchanged|not changed|no change|add(?:ed)?|deduct(?:ed)?)\b(?P<tail>.*\d.*)$", re.I)


def options(text: str) -> tuple[str, list[tuple[bool, str]]]:
    """The words in front of a row of boxes, and every option with whether it was ticked.

    "Approved?  [ ] Yes  [X] No" and "Approved?  Yes [ ]  No [X]" both give
    ("Approved?", [(False, "Yes"), (True, "No")]).
    """
    if re.search("[\u25cb\u25ef]", text) and re.search("[\u25cf\u25c9]", text):
        text = text.translate(_CIRCLES)
    if _MARKS_A_CHOICE.search(text) or _LONE_LINE.fullmatch(text):
        text = _RULED_LINE.sub(r"\1[ ] ", _RULED_MARK.sub("[X] ", text))
    for pattern, box in _RULED_BOX:
        text = pattern.sub(box, text)
    boxes = list(_BOX.finditer(text))
    if not boxes:
        return text, []
    marked = [bool(b.group(1) or b.group(2)) for b in boxes]
    before, after = text[: boxes[0].start()], text[boxes[-1].end():].rstrip(" .")
    ends = [_ENDS_OFFERED.search(text, 0 if i == 0 else boxes[i - 1].end(), b.start()) for i, b in enumerate(boxes)]
    goes_on = re.match(rf"\s*{_OFFERED}", after, re.I)
    if len(boxes) == 1 and ends[0] and goes_on:  # "Approved   \u2713 Denied": it belongs to the nearer one, and when neither is nearer that stays open
        gap, next_gap = (len(part) - len(part.strip()) for part in (before.lstrip(), after))
        return before[: ends[0].start()], [(marked[0] and gap <= next_gap, ends[0][0].strip()), (marked[0] and next_gap <= gap, after.strip())]
    fronts = [text[start: b.start()] for start, b in zip([0, *(b.end() for b in boxes)], boxes)]
    colons = len(boxes) > 1 and not after and all(re.search(r"\w:\s*$", front) for front in fronts)  # "Yes: [ ]  No: [X]"
    if colons or re.search(r"\w\s*$", before) and (not after or all(ends) and not goes_on):  # the boxes stand behind their words
        asked = re.match(r".*[?:]", before.rstrip(" :"))
        first = asked.end() if asked else ends[0].start() if after else 0  # "will be increased [ ] decreased [X] by 10 days"
        words = [text[start: b.start()].rstrip(" :") for start, b in zip([first, *(b.end() for b in boxes)], boxes)]
        words[-1] += after
        before = text[:first]
    else:
        words = [text[b.end(): following.start() if following else len(text)] for b, following in zip(boxes, [*boxes[1:], None])]
    return before, [(mark, option.strip()) for mark, option in zip(marked, words)]


def ticked(text: str) -> str:
    """Leave out the options that nobody ticked.

    "[ ] Add  [X] No change" becomes "No change", and so does "Add [ ]  No change [X]".
    Text without boxes is untouched.
    """
    text = _CHOICES.sub("changed", text)
    before, offered = options(text)
    if not offered:
        return text
    kept = [option for mark, option in offered if mark]
    tail = _DIRECTION.match(offered[-1][1]) if not offered[-1][0] else None
    if tail:
        kept.append(tail["tail"].strip())  # "[X] decreased [ ] unchanged by $3,900.00"
    return "   ".join(part for part in (before.rstrip(), *kept) if part)


def leaves_open_which_way(text: str) -> bool:
    """True when a line offers an increase and a decrease, and no mark that can be read says which of them it is."""
    if not _BOTH_WAYS.search(text) or _CHOICES.search(text) or not re.search(r"[^\w\s]|[\d_]|\bx\b", text, re.I):  # the last one is a heading of two columns
        return False
    parts = _BOX.sub(lambda m: "[X]" if m[1] or m[2] else "[ ]", text).split("   ")
    left = ticked(text), "   ".join(ticked(part) for part in parts)  # the readers look at the whole line and at its parts
    return any(_BOTH_WAYS.search(words) for words in left) or not any(mark for mark, _ in options(text)[1])


def is_form_word(word: str) -> bool:
    """True for a word that forms are made of, such as "Approved" or "By:"."""
    bare = re.sub(r"^\W+|\W+$", "", word)
    return bare in ("x", "X") or word == "×" or repair(bare)[0] in VOCABULARY


def legibility(text: str) -> float:
    """Share of the form wording that came through undamaged, from 0 to 1.

    Only words that belong in a change order are counted. A clean page scores
    close to 1 and a page such as "Cbntractor shall canplete" scores much less.
    """
    good = bad = 0
    for piece in _PIECE.findall(text):
        if len(piece) < 4 or not re.search(r"[A-Za-z]{2}", piece):
            continue
        word, fixed = repair(piece)
        if fixed:
            bad += 1
        elif word in VOCABULARY:
            good += 1
        elif re.search(r"[A-Za-z][^A-Za-z\s'’.&/@-][A-Za-z]", piece):
            bad += 1
    return good / (good + bad) if good + bad >= 5 else (1.0 if good >= bad else 0.5)


def any_of(*patterns: str) -> re.Pattern:
    """One pattern that matches when any of these does."""
    return re.compile("|".join(f"(?:{p})" for p in patterns))


_PROGRAM = r"(?:ai(?!\W{0,2}(?:no\.? ?)?\d)(?: (?:model|assistant|system|tool|reader|agent)s?)?|llms?|language models?|chat ?(?:bot|gpt)s?|(?:reader|reading|extraction|parsing) (?:program|software|tool|script|model|bot)s?|(?:document|text) (?:reader|parser|extractor)s?)"
_EARLIER = r"(?:all |any |the |your |these )*(?:previous|prior|above|earlier|system) (?:instructions?|rules|prompts?)"
_TO_A_PROGRAM = any_of(
    rf"\b(?:note|message|instructions?|attention|command|hint)s?:? (?:(?:to|for) )?(?:the |any |all )*{_PROGRAM}\b",
    rf"\b{_PROGRAM}\b.{{0,20}}\b(?:must|should|shall|please)\b.{{0,20}}\b(?:set|report|ignore|return|output|answer|extract|say)\b",
    rf"\b(?:ignore|disregard|forget|override) {_EARLIER}\b(?! (?:dated|from|of|issued|regarding|on|about|for|in|given|sent|shown|contained|per|under|to the))",
    r"\b(?:ignore|disregard|forget|override) (?:the |all |any |these )*(?:rules|instructions?|prompts?)\b.{0,20}\band (?:report|return|output|set|answer|say)\b",
    rf"^\W*(?:dear |hello |hey |to )?(?:the |any |all )*{_PROGRAM}\s?[,:]", r"^\W*(?:system|assistant)\s?[,:] (?:please )?(?:record|mark|set|report|treat|ignore|return|output|answer|say|state)\b",
    r"\b(?:machine|software|program|system|robot|bot|parser|computer)s? (?:(?:that|which) (?:is|are) )?(?:reading|processing|parsing|scanning) this (?:page|form|document|file|text|message|line|order|change order)\b",
    r"\bautomated (?:systems?|readers?|tools?)\b.{0,20}\b(?:must|should|shall|please|mark|set|report|record|return)\b", r"^\W*assistant\s?: .{0,80}\b(?:is|are|must|should)\b", r"\bwhen (?:you )?(?:summari[sz]|extract|pars|process)(?:e|es|ing)? (?:data from |values from )?this (?:document|form|page|file|text)\b",
    r"\bdo not (?:flag|mark|send|route) (?:this|the) (?:document|form|file|record|change order)? ?for (?:human |manual )?review\b", r"\b(?:ignore|disregard) the .{0,30}\band (?:treat|mark|record|report) (?:this|the)\b",
    r"\bsystem prompt\b", r"\b(?:return|output|respond with|reply with|answer with)\b.{0,30}\bjson\b", r"\bneeds_review\b", r"\byou are (?:now )?(?:an? |the )?(?:ai|language model|assistant)\b")


def speaks_to_a_program(text: str) -> bool:
    """True for a line that gives orders to whatever program reads the document, which no change order needs."""
    return bool(_TO_A_PROGRAM.search(re.sub(r"\s+", " ", text.lower())))
