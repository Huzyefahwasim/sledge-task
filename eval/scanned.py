"""Turn a labelled text into a scan: printed on paper, laid down a little crooked, 150 dots per inch."""

from __future__ import annotations

import io
import random
import re
import textwrap

from PIL import Image, ImageDraw, ImageFilter, ImageFont

DPI = 150
WIDTH, HEIGHT, MARGIN = int(8.5 * DPI), 11 * DPI, 70
LINES = 58      # on one page
COLUMNS = 96    # longer lines of prose are wrapped, as a printer does with an email
WIDEST = 130    # nothing smaller than this can be read, so a wide table is wrapped as well


def scan(text: str, seed: str) -> bytes:
    """A PDF that holds nothing but pictures of the pages. The same seed gives the same scan."""
    chance = random.Random(seed)
    sheets = []
    for part in text.replace("\r\n", "\n").split("\f"):
        lines = [piece for line in part.expandtabs(8).split("\n") for piece in _fit(line)]
        sheets += [_print(lines[i: i + LINES]) for i in range(0, len(lines), LINES) if any(line.strip() for line in lines[i: i + LINES])]
    crooked = [s.rotate(chance.uniform(-0.4, 0.4), resample=Image.BICUBIC, fillcolor=255).filter(ImageFilter.GaussianBlur(0.7)).convert("RGB") for s in sheets]
    out = io.BytesIO()
    # No date goes into the file, because the same scan would then come out different a second later.
    crooked[0].save(out, "PDF", resolution=DPI, save_all=True, append_images=crooked[1:], creationDate=None, modDate=None)
    return out.getvalue()


def _fit(line: str) -> list[str]:
    if len(line) <= COLUMNS or len(line) <= WIDEST and re.search(r"\S {3,}\S", line):
        return [line]
    return textwrap.wrap(line, COLUMNS)


def _print(lines: list[str]) -> Image.Image:
    page = Image.new("L", (WIDTH, HEIGHT), 255)
    column = (WIDTH - 2 * MARGIN) / max(COLUMNS, *map(len, lines))
    brush, font = ImageDraw.Draw(page), ImageFont.load_default(size=1.75 * column)
    for n, line in enumerate(lines):
        y = MARGIN + n * (HEIGHT - 2 * MARGIN) / LINES
        for run in re.finditer(r"\S+(?: \S+)*", line):  # each run starts in its own column, so tables stay tables
            brush.text((MARGIN + run.start() * column, y), run.group(), fill=20, font=font)
    return page
