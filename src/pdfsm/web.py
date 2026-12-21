"""Tiny local web UI built on the standard library's http.server.

The browser sends files as base64 inside JSON, the server answers with the
resulting PDF (merge) or a ZIP of PDFs (split). Nothing is written to disk.
"""

from __future__ import annotations

import base64
import binascii
import io
import json
import os
import threading
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any, Dict, Tuple

from pypdf.errors import PdfReadError, PyPdfError

from . import core

MAX_BODY = 512 * 1024 * 1024  # 512 MiB


def _decode(blob: Any) -> bytes:
    if not isinstance(blob, str) or not blob:
        raise core.SpecError("missing file data")
    try:
        return base64.b64decode(blob, validate=True)
    except (binascii.Error, ValueError):
        raise core.SpecError("file data is not valid base64") from None


def _stem(name: Any) -> str:
    base = os.path.basename(str(name or "document"))
    stem = os.path.splitext(base)[0] or "document"
    return "".join(c if c.isalnum() or c in "-_. " else "_" for c in stem)


def handle_info(req: Dict[str, Any]) -> Tuple[str, bytes, str]:
    body = json.dumps({"pages": core.page_count(_decode(req.get("data")))}).encode()
    return "application/json", body, ""


def handle_merge(req: Dict[str, Any]) -> Tuple[str, bytes, str]:
    items = req.get("items")
    if not isinstance(items, list):
        raise core.SpecError("items must be a list")
    merged = core.merge(
        [core.MergeItem(_decode(it.get("data")), it.get("pages") or None) for it in items]
    )
    return "application/pdf", merged, "merged.pdf"


def handle_split(req: Dict[str, Any]) -> Tuple[str, bytes, str]:
    stem = _stem(req.get("name"))
    every = req.get("every")
    try:
        every = int(every) if every not in (None, "") else None
    except (TypeError, ValueError):
        raise core.SpecError("'every' must be a whole number") from None
    ranges = req.get("ranges") or []
    if isinstance(ranges, str):
        ranges = ranges.split(";")
    parts = core.split(
        _decode(req.get("data")),
        mode=str(req.get("mode") or "each"),
        every=every,
        ranges=[str(r) for r in ranges],
        stem=stem,
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in parts:
            zf.writestr(name, data)
    return "application/zip", buf.getvalue(), f"{stem}_split.zip"


ROUTES = {"/api/info": handle_info, "/api/merge": handle_merge, "/api/split": handle_split}


class Handler(BaseHTTPRequestHandler):
    server_version = "pdfsm"

    def log_message(self, fmt: str, *args: Any) -> None:  # keep the console quiet
        pass

    def _send(self, status: int, ctype: str, body: bytes, filename: str = "") -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, msg: str) -> None:
        self._send(status, "application/json", json.dumps({"error": msg}).encode())

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            html = resources.files("pdfsm").joinpath("static/index.html").read_bytes()
            self._send(200, "text/html; charset=utf-8", html)
        else:
            self._error(404, "not found")

    def do_POST(self) -> None:
        route = ROUTES.get(self.path)
        if route is None:
            return self._error(404, "not found")
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._error(400, "bad Content-Length")
        if length <= 0 or length > MAX_BODY:
            return self._error(413 if length > 0 else 400, "request body missing or too large")
        try:
            req = json.loads(self.rfile.read(length))
            if not isinstance(req, dict):
                raise core.SpecError("request must be a JSON object")
            ctype, body, filename = route(req)
        except json.JSONDecodeError:
            return self._error(400, "request is not valid JSON")
        except core.SpecError as e:
            return self._error(400, str(e))
        except (PdfReadError, PyPdfError) as e:
            return self._error(400, f"could not read PDF: {e}")
        except Exception as e:  # malformed PDFs can raise almost anything
            return self._error(500, f"unexpected error: {e!r}")
        self._send(200, ctype, body, filename)


def make_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), Handler)


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    httpd = make_server(host, port)
    url = f"http://{host}:{httpd.server_address[1]}/"
    print(f"pdfsm running at {url}  (Ctrl+C to stop)", flush=True)
    if open_browser:
        threading.Timer(0.3, webbrowser.open, args=(url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        httpd.server_close()
