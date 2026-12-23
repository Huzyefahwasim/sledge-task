"""Shared helpers: a fake server for the model and small PDFs made on the fly."""

from __future__ import annotations

import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageDraw, ImageFont

from changeorder.fields import FIELDS

ROOT = Path(__file__).resolve().parent.parent

FORM = """\
                        CHANGE ORDER

Project: Harlow Creek Pump Station          Change Order No.: 004
Contract No.: HC-2023-17                    Date: March 12, 2025
Requested by: Dana Whitlock, City of Harlow

Description of change:
Replace the cast iron discharge header with ductile iron because the
existing header is cracked at two flanges.

Original contract sum                 $1,250,000.00
Net change by previous change orders     $18,400.00
Contract sum before this change order $1,268,400.00
This change order will add               $12,650.00
New contract sum                      $1,281,050.00

Contract time will be increased by 14 calendar days.

Contractor: ____________________     Date: __________
Owner:      ____________________     Date: __________
"""


def made_up_counts(share: float = 0.99, **shares: float) -> dict:
    """A confidence table in which every answer was right this often, whatever it rests on.

    A single field can get a share of its own, as in made_up_counts(amount=0.6).
    """
    right = {name: (round(10_000 * shares.get(name, share)), 10_000) for name in FIELDS}
    found, empty = ("confirmed", "label", "wording", "worked out", "contested"), ("blank", "open", "unread", "absent")
    return {"rules": dict.fromkeys(found, {"rules": right}) | dict.fromkeys(empty, {"none": right})}


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    """Tests never talk to a real server, whatever is set in the shell that runs them."""
    for name in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_TIMEOUT"):
        monkeypatch.delenv(name, raising=False)


class FakeApi:
    """An OpenAI compatible server that answers from a list and remembers what it was asked."""

    def __init__(self) -> None:
        self.answers: list = []        # each one is (status, body), a string to send as the message, or a function that returns one
        self.requests: list[dict] = []
        self.models = ["gpt-6-luna"]
        self.key_seen: str | None = None
        self.headers: dict[str, str] = {}
        api = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                api.requests.append(body)
                api.key_seen, api.headers = self.headers.get("Authorization"), dict(self.headers)
                answer = api.answers.pop(0) if len(api.answers) > 1 else api.answers[0]
                answer = answer() if callable(answer) else answer
                status, payload = answer if isinstance(answer, tuple) else (200, _completion(answer))
                self._send(status, payload)

            def do_GET(self) -> None:
                self._send(200, {"object": "list", "data": [{"id": m, "object": "model", "created": 0, "owned_by": "test"} for m in api.models]})

            def _send(self, status: int, payload: dict) -> None:
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                try:
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass  # the client did not wait

            def log_message(self, *args) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()
        self.url = f"http://127.0.0.1:{self._server.server_port}/v1"

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def _completion(text: str) -> dict:
    return {
        "id": "x", "object": "chat.completion", "created": 0, "model": "test",
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
    }


def refusal(status: int, message: str) -> tuple[int, dict]:
    return status, {"error": {"message": message, "type": "invalid_request_error", "code": None, "param": None}}


@pytest.fixture
def api(monkeypatch):
    server = FakeApi()
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", server.url)
    yield server
    server.close()


def good_reply() -> dict:
    """What a careful model would say about FORM."""
    return {
        "project_name": {"quote": "Project: Harlow Creek Pump Station", "value": "Harlow Creek Pump Station"},
        "contract_number": {"quote": "Contract No.: HC-2023-17", "value": "HC-2023-17"},
        "change_order_number": {"quote": "Change Order No.: 004", "value": "4"},
        "date": {"quote": "Date: March 12, 2025", "value": "2025-03-12"},
        "requested_by": {"quote": "Requested by: Dana Whitlock, City of Harlow", "value": "Dana Whitlock"},
        "description": {
            "quote": "Replace the cast iron discharge header with ductile iron",
            "value": "Replace the cast iron discharge header with ductile iron because the existing header is cracked at two flanges.",
        },
        "amount": {"quote": "This change order will add               $12,650.00", "value": 12650},
        "schedule_impact_days": {"quote": "increased by 14 calendar days", "value": 14},
        "approval_status": {"quote": "Owner:      ____________________", "value": "pending"},
    }


def text_pdf(text: str, drawing: str = "") -> bytes:
    """A one page PDF with the text printed on it, column for column, and anything else drawn on top."""
    lines = [drawing]
    for n, line in enumerate(text.split("\n")):
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        lines.append(f"BT /F1 9 Tf 40 {760 - 12 * n} Td ({safe}) Tj ET")
    stream = "\n".join(lines).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    return bytes(out)


def page_picture(text: str, drawing: str = "", dpi: int = 170) -> Image.Image:
    """The page of text_pdf as a picture. Pillow brings its own font along, so it looks the same on every computer."""
    page = pdfium.PdfDocument(text_pdf("", drawing))[0].render(scale=dpi / 72).to_pil().convert("RGB")
    brush, font = ImageDraw.Draw(page), ImageFont.load_default(size=9 * dpi / 72)
    for n, line in enumerate(text.split("\n")):
        for column, piece in _pieces(line):
            brush.text(((40 + 5.4 * column) * dpi / 72, (32 + 12 * n) * dpi / 72), piece, fill="black", font=font, anchor="ls")
    return page


def packet(*files: bytes) -> bytes:
    """Several PDFs in one."""
    whole = pdfium.PdfDocument.new()
    for data in files:
        whole.import_pages(pdfium.PdfDocument(data))
    out = io.BytesIO()
    whole.save(out)
    return out.getvalue()


def picture_pdf(text: str) -> bytes:
    """The same page as a picture, the way a scanner would save it."""
    page = Image.new("RGB", (1275, 1650), "white")
    brush, font = ImageDraw.Draw(page), ImageFont.load_default(size=22)
    for n, line in enumerate(text.split("\n")):
        for column, piece in _pieces(line):
            brush.text((90 + column * 12, 80 + 34 * n), piece, fill="black", font=font)
    packed = io.BytesIO()
    page.save(packed, "PDF", resolution=150)
    return packed.getvalue()


def _pieces(line: str) -> list[tuple[int, str]]:
    """Runs of words with the column they start in, so that a proportional font keeps the layout."""
    import re
    return [(m.start(), m.group()) for m in re.finditer(r"\S+(?: \S+)*", line)]
