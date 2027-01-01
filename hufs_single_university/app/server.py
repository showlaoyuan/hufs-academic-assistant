"""Local browser prototype for HUFS academic-administration QA."""
from __future__ import annotations

import json
import mimetypes
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

try:
    from .engine import READ_ONLY_DIRS, WORK, HufsQaEngine
except ImportError:  # direct script launch: python server.py
    from engine import READ_ONLY_DIRS, WORK, HufsQaEngine

HOST = "127.0.0.1"
PORT = 7860
APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
ENGINE: HufsQaEngine | None = None


def get_engine() -> HufsQaEngine:
    global ENGINE
    if ENGINE is None:
        print("Loading HUFS QA engine (corpus + sealed E5 index)...", flush=True)
        ENGINE = HufsQaEngine()
        print(
            f"Ready: {len(ENGINE.passages)} corpus windows, "
            f"generator={ENGINE.model_name}, "
            f"retriever={ENGINE.cfg['embedding']['model']}",
            flush=True,
        )
    return ENGINE


def _safe_static(rel: str) -> Path | None:
    """Resolve a path under static/; reject traversal."""
    if not rel or ".." in rel.replace("\\", "/").split("/"):
        return None
    path = (STATIC_DIR / rel).resolve()
    try:
        path.relative_to(STATIC_DIR.resolve())
    except ValueError:
        return None
    return path if path.is_file() else None


class Handler(BaseHTTPRequestHandler):
    server_version = "HufsQaPrototype/1.1"

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in {"/", "/index.html"}:
            target = STATIC_DIR / "index.html"
            body = target.read_bytes()
            self._send(200, body, "text/html; charset=utf-8")
            return
        if path.startswith("/static/"):
            rel = path[len("/static/") :]
            target = _safe_static(rel)
            if target is None:
                self._send(
                    404, b'{"error":"not found"}', "application/json; charset=utf-8"
                )
                return
            mime, _ = mimetypes.guess_type(str(target))
            if target.suffix == ".css":
                mime = "text/css; charset=utf-8"
            elif target.suffix == ".js":
                mime = "application/javascript; charset=utf-8"
            elif not mime:
                mime = "application/octet-stream"
            elif "charset" not in mime and mime.startswith("text/"):
                mime = f"{mime}; charset=utf-8"
            self._send(200, target.read_bytes(), mime)
            return
        if path == "/api/health":
            engine = get_engine()
            payload = {
                "ok": True,
                "corpus_windows": len(engine.passages),
                "retriever": engine.cfg["embedding"]["model"],
                "generator": engine.model_name,
                "read_only_refs": [
                    p.relative_to(WORK).as_posix() for p in READ_ONLY_DIRS
                ],
            }
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send(200, raw, "application/json; charset=utf-8")
            return
        self._send(404, b'{"error":"not found"}', "application/json; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path != "/api/ask":
            self._send(404, b'{"error":"not found"}', "application/json; charset=utf-8")
            return
        length = int(self.headers.get("Content-Length", "0"))
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            question = (payload.get("question") or "").strip()
            if not question:
                raise ValueError("question is required")
            result = get_engine().answer(question)
            raw = json.dumps(result, ensure_ascii=False).encode("utf-8")
            self._send(200, raw, "application/json; charset=utf-8")
        except Exception as exc:  # noqa: BLE001 - surface to the browser UI
            traceback.print_exc()
            raw = json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8")
            self._send(500, raw, "application/json; charset=utf-8")

    def log_message(self, fmt: str, *args) -> None:
        print(f"[http] {self.address_string()} {fmt % args}", flush=True)


def main() -> None:
    if not (STATIC_DIR / "index.html").is_file():
        raise FileNotFoundError(STATIC_DIR / "index.html")
    get_engine()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Open http://{HOST}:{PORT}/ in your browser", flush=True)
    print("Read-only reference dirs: data/gold, runs, results, manuscript", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)


if __name__ == "__main__":
    main()
