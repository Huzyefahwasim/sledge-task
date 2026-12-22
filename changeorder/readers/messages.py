"""Which message in a chain sets out the change, and the words people use when they ask for one."""

from __future__ import annotations

import re

from ..evidence import Context
from ..parse import find_days, find_money
from ..sections import Section
from ..wording import fold
from .order_number import names_an_order

ASKING = re.compile(
    r"\b(?:we|i) (?:need|want|would like|propose|request|ask|are asking|are requesting|have to|had to)\b|\bi'd like to\b|\bplease (?:issue|approve|sign|take this as|consider)\b|\bour price\b|"
    r"\byes or a no\b|\bour change (?:order|request)\b|\bask for a (?:change|variation)\b|\bit is requested\b")

_AN_OBJECT = r"(?:the|a|an|all|both|each|every|one|two|three|four|five|six|\d+|new|existing)"
_NO_WORK = r"(?:contract|agreement|price|sum|amount|cost|time|schedule|date|terms|order|meeting|question|issue|bids?|invoice|bill|form|letter|e?mail(?! ?box)|file|attach\w+|log|number|total|budget|quote|proposal|request|figures?|books?|payment)"

# Words that say what is done on the site. Some mean work in every form, as "replace" and
# "replacement" do. Others only do with something behind them: "open the wall", but not "open items".
DOING = re.compile("|".join([
    r"\b(?:replac\w+|remov\w+|install\w*|furnish\w*|relocat\w+|delet\w+|reduc\w+|extend\w*|mov(?:e|ed|es|ing)|swap\w*|patch\w*|repair\w*|repour\w*|omit\w*|rerout\w+|fill\w*|supply|splice\w*)\b",
    r"\b(?:enlarg\w+|provide\w*|excavat\w+|demolish\w*|cut|poured|pouring|upgrad\w+|shore|laid|paint(?:s|ed|ing)?(?! (?:colou?rs?|cans?|samples?)\b)|build|dig|widen\w*|substitut\w+|convert\w*|haul(?:s|ed|ing)?|salvag\w+)\b",
    r"\badd(?:s|ed|ing)?\b(?! (?:work|scope|costs?|time|days?)\b)|(?<!the )(?<!slab )(?<!one )(?<!next )\bpour (?!(?:in|on|is|has|was|which|until|date)\b)\w|\b(?:line|lay) (?:the|a|an|all|both|each|new|existing|\d[\d,]* (?:more |additional )?(?:feet|foot|ft|lf|linear|yards|met\w+))\b",
    r"\b(?:lengthen\w*|shorten\w*|deepen\w*|heighten\w*|thicken\w*|strengthen\w*|upsiz\w+|downsiz\w+|undercut\w*|backfill\w*|overlay\w*|dismantl\w+|erect(?:s|ed|ing)?|construct(?:s|ed|ing)?)\b",
    r"\b(?:re(?:install|build|pav|surfac|grad|wir|paint|finish|configur|align|connect|hang|weld)\w*|rebuilt|disconnect\w*|drill(?:s|ed|ing)?|grout(?:s|ed|ing)?|weld(?:s|ed|ing)?|grind(?:s|ing)?|caulk\w*)\b|\beliminat(?:e|es|ed|ing) (?!(?:\w+ ){0,2}(?:need|risks?|conflicts?|problems?|delays?|hazards?|doubts?|costs?)\b)\w",
    r"\b(?:leave|left|take|taken|taking|tear|tearing|tore|torn) (?:out|up|down|off)\b|\b(?:break|breaking|broke|broken) (?:out|up)\b|\bput(?:ting)? (?:in|up|back|down)\b|\bdig(?:ging)? up\b|\bclose in\b|\bgo with\b|\bhook(?:ed|ing)? up\b",
    rf"\b(?:tak(?:e|es|ing)|leav(?:e|es|ing)) {_AN_OBJECT} .{{1,40}}? (?:out|off|down)\b|\bsend (?!.{{0,30}}\b(?:cop(?:y|ies)|form|signed|page|papers?|it|them|both|one|other)\b).{{3,40}} back\b|\btake .{{3,40}} off\b|\bturns? .{{3,60}} into\b|\binstead of\b|\bin place of\b|\bin lieu of\b",
    rf"\b(?:open|lower|rais|carry|switch|hang|shift|seal|revers|expand|fram|connect|adjust|modify|revis|chang)(?:e|ing)? (?:up |out |in )?{_AN_OBJECT}\b(?! {_NO_WORK}\b)",
    r"\b(?:pull|drive) (?:the|those|these|all|both|\d+|new|existing)\b|\b(?:is|are|be) (?:raised|lowered|switched|shifted|reversed|connected|hung)\b|\br[au]n .{0,40}?\b(?:line|pipe|piping|conduit|duct|cable|wire|wiring|circuit)s?\b",
    r"\b(?:chang(?:e|es|ing)|switch(?:es|ing)?) (?!(?:orders?|requests?|notices?|is|be|was|will|has|to|from|in|of|for|and|how|what|when|your)\b)[^.;:]{3,60}? (?:to|from)\b|\btak(?:e|ing) [^.;:]{3,60}? from [^.;:]{1,40}? to\b",
]))


def change_message(context: Context) -> Section | None:
    """In a chain of emails, the one that sets out the change."""
    def signals(part: Section) -> float:
        text = " ".join(r.text for r in context.rows[part.start:part.end])
        words = fold(text).text
        return (
            names_an_order(words) + 2 * bool(re.search(r"\bthis is (?:our )?change|\btake this as\b", words))
            + bool(find_money(text)) + bool(find_days(text)) + bool(ASKING.search(words)) + 0.4 * min(len(DOING.findall(text.lower())), 3) - 1.5 * bool(re.search(r"\bwithdr[ae]w|\breject|\bturned us down|\bvoided\b", words))
        )

    messages = [p for p in context.parts if p.kind == "message"]
    if not messages or any(p.kind == "primary" for p in context.parts):
        return None
    return max(messages, key=lambda p: (signals(p), p.start))
