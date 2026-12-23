"""Read a PDF into rows of cells.

Three things make change order PDFs awkward, and each one is handled here:

* Values are often typed on top of a blank form as annotations or form fields, so
  they are missing from the normal page text. Every page is flattened first.
* Scans may carry no text at all, or a text layer full of mistakes. Those pages go
  through character recognition.
* A signature is ink, not text, so every page is also looked at as a picture. See
  signatures.py.
"""

from __future__ import annotations

import copy
import ctypes
import io
import logging
import math
import re
import sys
from collections import defaultdict
from collections.abc import Iterator
from functools import lru_cache, partial

import numpy as np
import pdfplumber
import pypdfium2 as pdfium
from PIL import Image

from .layout import Cell, Document, Page, Row, Unreadable, Word, close_up, rows_from_words
from .signatures import INK_DPI, blank_lines, read_signatures
from .tickboxes import add_tick_boxes, drawn_boxes, stands_in_a_word
from .wording import fold, is_form_word, legibility

OCR_DPI = 170
READABLE = 0.85  # legibility below this means the text layer of a scan cannot be trusted
CLEAR, SURE = 0.9, 0.97  # what the recogniser has to score for print, and for lines that are taller than the rest

_MATTERS = re.compile(r"change (?:order|record|request)|contract (?:sum|price|amount|time)")

logging.getLogger("pdfminer").setLevel(logging.ERROR)


def from_pdf(data: bytes, name: str) -> Document:
    """Read every page of a PDF."""
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as problem:
        locked = "password" in str(problem).lower()
        raise Unreadable(f"{name} is protected with a password" if locked else f"{name} is damaged and cannot be opened") from None
    total, broken = len(pdf), _broken_pages(pdf)
    if len(broken) == total:
        raise Unreadable(f"{name} is damaged and cannot be opened")
    if broken:  # pdfminer would leave them out without a word and number the rest wrongly
        good = pdfium.PdfDocument.new()
        good.import_pages(pdf, [i for i in range(total) if i + 1 not in broken])
        data = _saved(good)
        pdf = pdfium.PdfDocument(data)
    ticks, flat = _checkboxes(data), _flatten(pdf)
    pictures = pdfium.PdfDocument(flat)
    try:
        printed = list(pdfplumber.open(io.BytesIO(flat)).pages)
    except Exception:  # pdfminer fails in many ways on a file that pdfium can still draw
        printed = []
    if len(printed) != len(pictures):
        printed = [None] * len(pictures)

    doc, k = Document([]), 0
    for number in range(1, total + 1):
        if number in broken:
            doc.problems.append(f"page {number} is damaged and could not be read")
            doc.pages.append(Page(number, []))
        else:
            doc.pages.append(_read_page(doc, printed[k], pictures[k], ticks.get(k + 1, []), number, total))
            k += 1
    return doc


def _broken_pages(pdf) -> list[int]:
    broken = []
    for i in range(len(pdf)):
        try:
            pdf[i].close()
        except pdfium.PdfiumError:
            broken.append(i + 1)
    return broken


def _flatten(pdf) -> bytes:
    """A copy in which everything that was typed or drawn on top is part of the pages."""
    pdf.init_forms()
    for i in range(len(pdf)):
        page = pdf[i]
        pdfium.raw.FPDFPage_Flatten(page.raw, pdfium.raw.FLAT_NORMALDISPLAY)
        page.close()
    return _saved(pdf)


def _saved(pdf) -> bytes:
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue()


def _read_page(doc: Document, source, picture, ticks: list, number: int, total: int) -> Page:
    which = f"page {number} of {total}"
    try:
        words, turned, scanned = _printed_words(source, ticks), _turned_rows(source, number), _is_scan(source)
    except Exception:  # nothing useful in the text layer, but the page can still be read from its picture
        words, turned, scanned = [], [], True
    look = _without_stamps(picture) if turned else _render(picture, INK_DPI)
    look = _on_white(look) if scanned else look
    text = " ".join(w.text for w in words)
    page = None
    if _needs_recognition(text, scanned):
        if len(text) < 100 and not _looks_printed(picture):
            print(f"note: {which} is a photo or an empty page and was not read", file=sys.stderr)
        else:
            print(f"note: reading {which} from its picture", file=sys.stderr)
            read, look = _read_scan(_render(picture, OCR_DPI), look)
            if read is None:
                doc.problems.append(f"page {number} is a scan and could not be read")
            elif len(read) >= 3:
                page = Page(number, rows_from_words(read, number, scanned=True), "ocr")
    if page is None:
        page = Page(number, rows_from_words(add_tick_boxes(words, drawn_boxes(look, 72 / INK_DPI, scanned), scanned), number) + turned, "pdf")
    page.signatures = read_signatures(page, look, scanned)
    if scanned or page.signatures or not page.rows:
        page.image = partial(_render, picture, INK_DPI)
    return page


def _needs_recognition(text: str, scanned: bool) -> bool:
    """Decide whether a page has to be read from its picture.

    A scanner's own text layer is good enough for a supplier quote at the back of
    a packet. It is not good enough for the change order itself, and it is no use
    at all when it is mostly noise.
    """
    if len(text) < 100:
        return scanned or not text
    return scanned and (legibility(text) < READABLE or bool(_MATTERS.search(fold(text).text)))


def _looks_printed(picture) -> bool:
    """True for ink on paper: most of the page has about the same light colour and some of it is dark."""
    grey = np.asarray(_render(picture, 50).convert("L"))
    levels = np.bincount(grey.ravel(), minlength=256)
    paper = 110 + int(levels[110:].argmax())
    return levels[paper - 30: paper + 31].sum() > 0.5 * grey.size and levels[: paper - 60].sum() > 0.001 * grey.size


def _checkboxes(data: bytes) -> dict[int, list[Word]]:
    """Every form checkbox as "[X]" or "[ ]", by page number."""
    found: dict[int, list[Word]] = {}
    try:
        pages = pdfplumber.open(io.BytesIO(data)).pages
    except Exception:  # pdfium repairs files that this library gives up on, and the flat copy will be fine
        return found
    for number, page in enumerate(pages, 1):
        try:
            notes = page.annots
        except Exception:  # one bad annotation spoils the list, so take them one by one
            notes = _annotations(page)
        for note in notes:
            info = note["data"]
            state = info.get("AS")
            if state is None or "Widget" not in str(info.get("Subtype")):
                continue
            mark = "[ ]" if "Off" in str(state) else "[X]"
            found.setdefault(number, []).append(Word(mark, note["x0"], note["x1"], note["top"], note["bottom"]))
    return found


def _annotations(page) -> list[dict]:
    good = []
    for note in page.page_obj.annots if isinstance(page.page_obj.annots, list) else []:
        single = copy.copy(page.page_obj)
        single.annots = [note]
        try:
            good += type(page)(page.pdf, single, page.page_number, page.initial_doctop).annots
        except Exception:
            continue
    return good


def _printed_words(page, ticks: list[Word]) -> list[Word]:
    """Words of the text layer. Gaps decide where words end, and spaces with nothing over them.

    A form leaves runs of space characters under the values typed onto it. Those
    would otherwise cut "5/14/2024" into four pieces, so they are left out. A font that does
    not say how wide its letters are has no gaps to go by, and there the spaces stay. The
    letters of a large stamp are read on their own, or they would end up inside of the words
    on the lines that they cross.
    """
    level = defaultdict(list)
    for o in page.chars:
        o["text"] = _symbol(o)
        if not o["text"].isspace():
            level[round(o["bottom"])].append(o)

    def inside_tick(o: dict) -> bool:
        return any(t.x0 - 1 <= (o["x0"] + o["x1"]) / 2 <= t.x1 + 1 and t.top - 1 <= (o["top"] + o["bottom"]) / 2 <= t.bottom + 1 for t in ticks)

    def is_under_a_letter(o: dict) -> bool:
        width, line = o["x1"] - o["x0"], round(o["bottom"])
        return any(min(o["x1"], c["x1"]) - max(o["x0"], c["x0"]) > 0.25 * width for y in range(line - 3, line + 4) for c in level[y])

    kept = page.filter(
        lambda o: o["object_type"] != "char" or not (o["text"].isspace() and o["x1"] > o["x0"] and is_under_a_letter(o) or inside_tick(o) or _is_turned(o))
    )
    large = 3 * max(5.0, float(np.median([o["size"] for o in page.chars] or [0])))
    parts = [kept]
    if any(o["size"] > large for o in kept.chars):
        parts = [kept.filter(lambda o: o.get("size", 0) <= large), kept.filter(lambda o: o.get("size", 0) > large)]
    found = [w for part in parts for w in part.extract_words(x_tolerance_ratio=0.15, y_tolerance=2)]
    return [Word(w["text"], w["x0"], w["x1"], w["top"], w["bottom"]) for w in found] + ticks


# Boxes and check marks in the symbol fonts of a word processor, by their code.
_SYMBOLS = {0x6F: "\u2610", 0x71: "\u2610", 0x72: "\u2610", 0xA8: "\u2610", 0xA3: "\u2610", 0x78: "\u2612", 0xFD: "\u2612", 0xFE: "\u2611", 0x51: "\u2612", 0x52: "\u2611", 0x53: "\u2612", 0x54: "\u2612"}


def _symbol(o: dict) -> str:
    """The text of a letter. A tick box in a symbol font comes out as "o" or as a code without a meaning."""
    text = o["text"]
    if "ingdings" in o.get("fontname", ""):
        number = re.fullmatch(r"\(cid:(\d+)\)", text)
        code = int(number[1]) if number else ord(text) & 0xFF if len(text) == 1 else -1
    elif len(text) == 1 and 0xF000 <= ord(text) <= 0xF0FF:
        code = ord(text) & 0xFF
    else:
        return text
    return _SYMBOLS.get(code, text)


def _is_turned(o: dict) -> bool:
    """True for a letter of a slanted stamp or watermark, or of a line up the side of the page."""
    a, b = o["matrix"][:2]
    return abs(b) > 0.05 * abs(a) and not o["text"].isspace() or a < 0


def _turned_rows(page, number: int) -> list[Row]:
    """Text that does not run level, line by line, put at the foot of the page where it cannot mix with the rest."""
    lines: list[list[Word]] = []
    before, height = None, float(page.height)
    for o in filter(_is_turned, page.chars):
        a, b, _, _, e, f = o["matrix"]
        size = math.hypot(a, b) or 1.0
        cos, sin = a / size, b / size
        wide = o["adv"] * size if o.get("adv") is not None else o["x1"] - o["x0"]
        tall = ((o["bottom"] - o["top"]) - abs(wide * sin)) / abs(cos) if abs(cos) > abs(sin) else ((o["x1"] - o["x0"]) - abs(wide * cos)) / abs(sin)
        tall = max(tall, 1.0)
        along, across = e * cos + f * sin, f * cos - e * sin
        gap = along - before[0] if before else 0.0
        if not before or abs(across - before[1]) > 0.5 * tall or abs(cos - before[2]) + abs(sin - before[3]) > 0.05 or not -tall < gap < 3 * tall:
            lines.append([Word(o["text"], along, along + wide)])
        elif gap > 0.2 * tall:
            lines[-1].append(Word(o["text"], along, along + wide))
        else:
            last = lines[-1][-1]
            lines[-1][-1] = Word(last.text + o["text"], last.x0, along + wide)
        before = along + wide, across, cos, sin
    return [Row([Cell(close_up(line))], number, height + 40 * k, height + 40 * k + 10) for k, line in enumerate(lines, 1)]


def _without_stamps(page) -> Image.Image:
    """The page as a picture without its stamps, whose letters would pass for signatures where they cross the lines."""
    raw = pdfium.raw
    letters = [(text, raw.FPDFTextObj_GetTextRenderMode(text)) for text in _stamped_on(page)]
    for text, _ in letters:
        raw.FPDFTextObj_SetTextRenderMode(text, raw.FPDF_TEXTRENDERMODE_INVISIBLE)
    look = _render(page, INK_DPI)
    for text, mode in letters:
        raw.FPDFTextObj_SetTextRenderMode(text, mode)
    return look


def _stamped_on(page, form=None, around=None, depth: int = 0) -> Iterator:
    """The slanted texts of a page that are larger than anybody signs, also those inside of annotations."""
    raw, size = pdfium.raw, ctypes.c_float()
    for item in page.get_objects(form=form, max_depth=1):
        matrix = item.get_matrix().multiply(around) if around else item.get_matrix()
        if item.type == raw.FPDF_PAGEOBJ_FORM and depth < 5:
            yield from _stamped_on(page, item, matrix, depth + 1)
        elif item.type == raw.FPDF_PAGEOBJ_TEXT and (abs(matrix.b) > 0.05 * abs(matrix.a) or matrix.a < 0):
            if raw.FPDFTextObj_GetFontSize(item, size) and size.value * math.hypot(matrix.a, matrix.b) > 24:
                yield item


def _is_scan(page) -> bool:
    """True when pictures cover the page. Some scanners cut a sheet into strips."""
    return sum((im["x1"] - im["x0"]) * (im["bottom"] - im["top"]) for im in page.images) > 0.7 * float(page.width * page.height)


def _render(picture, dpi: int) -> Image.Image:
    return picture.render(scale=dpi / 72).to_pil().convert("RGB")


def _on_white(picture: Image.Image) -> Image.Image:
    """A scan in grey with its paper made white, so that grey paper and shadows do not pass for ink."""
    grey = np.asarray(picture.convert("L"), dtype=np.float32)
    size = 40
    high, wide = (-(-n // size) for n in grey.shape)
    tiles = np.pad(grey, ((0, high * size - grey.shape[0]), (0, wide * size - grey.shape[1])), mode="edge").reshape(high, size, wide, size)
    paper = np.percentile(tiles, 85, axis=(1, 3))
    paper = np.maximum(paper, max(110.0, 0.6 * float(np.median(paper)))).astype(np.float32)  # the middle of a photo or a black edge is no paper
    light = np.asarray(Image.fromarray(paper).resize((wide * size, high * size), Image.Resampling.BILINEAR))[: grey.shape[0], : grey.shape[1]]
    return Image.fromarray(np.clip(grey / light * 255, 0, 255).astype(np.uint8))


# Character recognition ------------------------------------------------------

_NARROW_SPACE = re.compile(  # it gets lost in "No.7", "C.O.6", "By:Ann", "/s/Ann Lee", "15A.SIGNED" and "May 2,202510:20 AM"
    r"(?<=\b[Nn][Oo]\.)(?=\d)|(?<=\b[Nn][Rr]\.)(?=\d)|(?<=\bC\.O\.)(?=[\dN])|(?<=[A-Za-z]{2}:)(?=[A-Za-z])|(?<=/s/)(?=[A-Z])|(?<=\b\d[A-Z]\.)(?=[A-Z])|(?<=\b\d\d[A-Z]\.)(?=[A-Z])"
    r"|(?<=\d,)(?=(?:19|20)\d\d(?:\b|\d?\d:\d\d))|(?<=[,/]20\d\d)(?=\d?\d:\d\d)")


@lru_cache(maxsize=1)
def _ocr_engine():
    try:
        from rapidocr import RapidOCR
    except ImportError as problem:
        print(f"note: scanned pages cannot be read, because character recognition does not start: {problem}", file=sys.stderr)
        return None
    return RapidOCR(params={
        "Global.log_level": "error",
        "Global.use_cls": False,       # pages are the right way up
        "Det.limit_type": "max",       # find the lines on a smaller copy: half the time, same lines
        "Det.limit_side_len": 960,
    })


def _read_scan(large: Image.Image, look: Image.Image) -> tuple[list[Word] | None, Image.Image]:
    """The words on a scanned page with its blank lines and tick boxes, and its picture once it is straight.

    A box between words gets skipped, and the words on both sides of it run together. Such
    a page is read once more with the boxes painted over.
    """
    words, tilt = _recognise(large, 72 / OCR_DPI)
    if not words:
        return words, look
    if tilt:
        look = look.rotate(tilt, Image.Resampling.BILINEAR, fillcolor=255)
    boxes = drawn_boxes(look, 72 / INK_DPI, scanned=True)
    if any(stands_in_a_word(box, words) for box, _ in boxes):
        large = large.rotate(tilt, Image.Resampling.BILINEAR, fillcolor="white")
        for box, _ in boxes:
            large.paste("white", tuple(round(v * OCR_DPI / 72) for v in (box.x0 - 1.5, box.top - 1.5, box.x1 + 1.5, box.bottom + 1.5)))
        words = _recognise(large, 72 / OCR_DPI)[0] or words
    return add_tick_boxes(words + blank_lines(words, look), boxes, scanned=True), look


def _recognise(image: Image.Image, scale: float) -> tuple[list[Word] | None, float]:
    """The words in a picture with their positions, and by how many degrees the page is tilted.

    The positions are those on the page once it is straight. Without character recognition
    there are no words but None. Handwriting is made into words too. Those come out taller
    than the rest and with a low score, and then only the words of the form in front of
    them count as clear.
    """
    engine = _ocr_engine()
    if engine is None:
        return None, 0.0
    result = engine(np.asarray(image)[:, :, ::-1])
    if result.boxes is None or not result.txts:
        return [], 0.0
    tilt = _tilt(result.boxes)
    boxes = _straight(np.asarray(result.boxes, dtype=float), tilt, image.size)
    heights = [(max(p[1] for p in box) - min(p[1] for p in box)) * scale for box in boxes]
    usual = float(np.median(heights))
    words = []
    for box, height, text, score in zip(boxes, heights, result.txts, result.scores):
        x0, x1, top = min(p[0] for p in box) * scale, max(p[0] for p in box) * scale, min(p[1] for p in box) * scale
        text = _NARROW_SPACE.sub(" ", text)
        print_ends, middle = len(text), x1
        letter = 0.45 * usual  # wide
        signed = _SIGNED_LABEL.search(text) and (height > 1.25 * usual or x1 - x0 > 1.2 * letter * len(text))
        if signed or score < (SURE if height > 1.5 * usual else CLEAR):
            print_ends = _form_words_end(text)
            middle = x0 + min((x1 - x0) / len(text), letter) * print_ends
        words += _spread(text[:print_ends], x0, middle, top, top + height, True)
        words += _spread(text[print_ends:], middle, x1, top, top + height, False)
    return words, tilt


def _tilt(boxes) -> float:
    """The slope of the lines of text in degrees, or 0 when the page is as good as straight."""
    found = []
    for (ax, ay), (bx, by), (cx, cy), (dx, dy) in boxes:
        wide, high = math.hypot(bx - ax, by - ay), math.hypot(dx - ax, dy - ay)
        found.append((wide / max(high, 1), math.degrees(math.atan2((by - ay) + (cy - dy), (bx - ax) + (cx - dx)))))
    for length, least in ((8, 0.15), (5, 0.5)):  # long lines tell it best, and a page with few of them goes by the shorter ones
        slopes = [slope for ratio, slope in found if ratio > length]
        if len(slopes) >= 4:
            slope = float(np.median(slopes))
            return slope if least < abs(slope) < 10 else 0.0
    return 0.0


def _straight(boxes: np.ndarray, tilt: float, size: tuple[int, int]) -> np.ndarray:
    """The corners of the boxes after the page was turned back around its middle."""
    if not tilt:
        return boxes
    turn, middle = math.radians(tilt), np.array(size) / 2
    return (boxes - middle) @ np.array([[math.cos(turn), -math.sin(turn)], [math.sin(turn), math.cos(turn)]]) + middle


# "Approved by: A", which is a signature when the box is too large for so few letters.
_SIGNED_LABEL = re.compile(r"\b(?:by|sign|signed|signature|x|owner|contractor|subcontractor|architect|engineer|client|customer|homeowner)\b\W*[a-z]{0,3}$", re.I)


def _form_words_end(text: str) -> int:
    """Where the words of the form end and the handwriting begins in "Approved by: Awwm"."""
    end = 0
    for m in re.finditer(r"\S+\s*", text):
        if not is_form_word(m.group().strip()):
            break
        end = m.end()
    return end


def _spread(text: str, x0: float, x1: float, top: float, bottom: float, clear: bool) -> list[Word]:
    """The words of a piece of text, with places worked out from the number of letters."""
    step = (x1 - x0) / max(len(text), 1)
    return [Word(m.group(), x0 + m.start() * step, x0 + m.end() * step, top, bottom, clear) for m in re.finditer(r"\S+", text)]
