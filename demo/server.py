"""Serve the original frontend against isolated synthetic Demo Mode."""
from __future__ import annotations

import argparse
import json
import re
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .engine import DemoEngine, E5Encoder, GENERATION_MODEL, MODEL_ID, TOP_K

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "hufs_thesis_web" / "public"
ASSETS = {
    "/": ("recording/index.html", "text/html"),
    "/workspace": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
}
for name in ("app", "components", "locales", "preview", "research-api"):
    ASSETS[f"/{name}.js"] = (f"{name}.js", "text/javascript")
for filename, media_type in (
    ("style.css", "text/css"),
    ("app.js", "text/javascript"),
    ("answer-preview/result.js", "text/javascript"),
    ("answer-preview/result.css", "text/css"),
):
    ASSETS[f"/recording/{filename}"] = (f"recording/{filename}", media_type)

BANNER = b"""<div role="note" style="position:sticky;top:0;z-index:20;padding:10px 16px;text-align:center;background:#fff4d6;color:#5b4300;font:600 14px system-ui,sans-serif;border-bottom:1px solid #ead28a">Demo Mode &middot; Fictional synthetic data &middot; Not HUFS rules or thesis experiment data</div>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "HufsDemo"
    sys_version = ""

    def setup(self):
        self.request.settimeout(12)
        super().setup()

    def log_message(self, *_):
        return

    def send_body(self, status: int, data: bytes, mime: str):
        try:
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; object-src 'none'",
            )
            self.end_headers()
            self.wfile.write(data)
        except (ConnectionError, socket.timeout):
            return

    def send_json(self, status: int, data: dict):
        self.send_body(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def metadata(self) -> dict:
        engine = self.server.engine
        return {
            "mode": "demo",
            "synthetic": True,
            "connected": True,
            "credential_configured": bool(engine.api_key()),
            "model": GENERATION_MODEL,
            "retriever": MODEL_ID,
            "top_k": TOP_K,
            "corpus_frozen_at": "synthetic-demo-v1",
            "documents": engine.documents(),
        }

    def do_GET(self):
        path = self.path.partition("?")[0]
        if path in ASSETS:
            name, media_type = ASSETS[path]
            data = (PUBLIC / name).read_bytes()
            if media_type == "text/html":
                data = data.replace(b"<body>", b"<body>" + BANNER, 1)
            self.send_body(200, data, media_type + "; charset=utf-8")
        elif path in {"/api/research", "/api/health"}:
            self.send_json(200, {"ok": True, **self.metadata()})
        else:
            self.send_json(404, {"error": {"code": "not_found"}})

    def do_POST(self):
        try:
            if self.path != "/api/ask":
                raise ValueError("not_found")
            origin = self.headers.get("Origin")
            host = self.headers.get("Host", "")
            if origin is not None and origin not in {f"http://{host}", f"https://{host}"}:
                self.send_json(403, {"error": {"code": "cross_origin"}})
                return
            if self.headers.get_content_type() != "application/json":
                self.send_json(415, {"error": {"code": "expected_json"}})
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 48 * 1024:
                self.send_json(413, {"error": {"code": "body_too_large"}})
                return
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            question = payload.get("question") if isinstance(payload, dict) else None
            if not isinstance(question, str) or not question.strip() or len(question) > 2000:
                self.send_json(422, {"error": {"code": "invalid_question"}})
                return
            if not self.server.slots.acquire(blocking=False):
                self.send_json(503, {"error": {"code": "busy"}})
                return
            try:
                result = self.server.engine.ask(question)
            finally:
                self.server.slots.release()
            self.send_json(200, result)
        except Exception:
            self.send_json(502, {"error": {"code": "demo_failure"}})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18869)
    args = parser.parse_args()
    engine = DemoEngine(E5Encoder())
    engine.load_or_build_matrix()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.engine = engine
    server.slots = threading.BoundedSemaphore(2)
    print(f"Demo Mode (synthetic data): http://{args.host}:{args.port}/")
    server.serve_forever()


if __name__ == "__main__":
    main()
