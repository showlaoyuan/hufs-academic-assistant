"""Serve the approved frontend over the frozen E3 Web adapter."""
from __future__ import annotations

import argparse
import json
import logging
import re
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .frozen_adapter import APIError, LiveRag, MAX_QUESTION, research, verified_url

EVIDENCE_LIMIT = {
    "zh": ("材料中未包含", "材料中不包含", "其中并未包含"),
    "en": ("the provided official materials do not contain",),
}

GRADUATION_CREDITS = re.compile(
    r"(?=.*(?:本科|학부|undergrad))(?=.*(?:毕业|졸업|graduat))(?=.*(?:学分|학점|credits?))",
    re.IGNORECASE | re.DOTALL,
)
GLOBAL_CAMPUS = re.compile(r"国际校区|全球校区|글로벌\s*캠퍼스|global\s+campus", re.IGNORECASE)
CAMPUS = re.compile(r"首尔|全球|国际校区|서울캠퍼스|글로벌캠퍼스|(?:seoul|global)\s+campus", re.IGNORECASE)
COHORT = re.compile(r"20\d{2}\s*(?:级|年入学|학번|entry|entrant)|(?:入学|entered in|entry year)\s*20\d{2}", re.IGNORECASE)
RETURN_FROM_LEAVE = re.compile(r"复学|복학|return(?:ing)? from (?:a )?leave|reinstatement", re.IGNORECASE)
LEAVE_KIND = re.compile(r"普通休学|一般休学|入伍|服兵役|病休|育儿|일반휴학|군휴학|입대|질병|육아|military|medical|parental|ordinary leave", re.IGNORECASE)
DOCUMENT_REQUEST = re.compile(r"材料|文件|서류|제출물|documents?|paperwork", re.IGNORECASE)
UNDERGRAD = re.compile(r"本科|학부|undergrad", re.IGNORECASE)
GRADUATE = re.compile(r"研究生|硕士|博士|대학원|석사|박사|(?<!under)graduate|master|doctoral|phd", re.IGNORECASE)

# Scope of the three documents in the sealed manifest.
STUDENT_SCOPE = {"01": "graduate", "02": "graduate", "20": "undergraduate"}
WEB_MESSAGES = {
    "zh": {
        "campus_not_covered": "你已说明是 HUFS 国际校区（Global Campus）。这个系统的冻结资料只收录了首尔校区的本科毕业学分表，因此无法用它核定你的学分。请以国际校区对应入学年份的学分表和计算机专业官网的毕业要求为准。",
        "leave_scope": "复学所需材料与休学类型有关。请先说明你是普通休学、入伍休学，还是其他类型。",
        "scope_clarification": "毕业总学分要按校区和入学年份核对。请补充这两项；如果你还没说明专业或是否修读双专业，也请一并注明。",
        "insufficient_evidence": "现有已核验的资料不足以支持这条回答。你可以补充适用条件，或查看下方单独列出的检索候选。",
    },
    "ko": {
        "campus_not_covered": "현재 동결 자료의 학부 졸업학점표는 서울캠퍼스용입니다. 글로벌캠퍼스 전공의 졸업 총학점은 해당 입학연도 기준 졸업학점표와 전공 규정에서 확인해야 합니다.",
        "leave_scope": "복학 서류는 휴학 유형에 따라 달라집니다. 일반휴학, 군휴학 또는 다른 유형 중 무엇인지 알려 주세요.",
        "scope_clarification": "졸업 총학점은 캠퍼스와 입학연도에 따라 확인해야 합니다. 캠퍼스와 학번을 알려 주세요. 전공 및 이중전공 여부도 알려 주시면 적용 기준을 확인할 수 있습니다.",
        "insufficient_evidence": "확인된 공식 근거가 이 답변을 뒷받침하기에 충분하지 않습니다. 적용 조건을 알려 주시거나 아래 검색 후보를 확인해 주세요.",
    },
    "en": {
        "campus_not_covered": "The frozen undergraduate graduation table covers Seoul Campus. It does not establish the credit total for your Global Campus program. The applicable Global Campus table and program rules for your entry year are needed.",
        "leave_scope": "The required return documents depend on the kind of leave. Was yours ordinary, military, or another type of leave?",
        "scope_clarification": "Graduation credits must be checked against your campus and entry year. Please provide both, plus your program and double-major status if you have not already specified them.",
        "insufficient_evidence": "The verified sources are insufficient to support this answer. You can clarify the applicable conditions or inspect the retrieved candidates below.",
    },
}

PUBLIC = Path(__file__).resolve().parents[1] / "hufs_thesis_web/public"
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


def decode_question(body: bytes) -> str:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        raise APIError(400, "invalid_json") from None
    if not isinstance(payload, dict) or set(payload) != {"question"} or not isinstance(payload["question"], str):
        raise APIError(400, "invalid_question")
    question = payload["question"].strip()
    if not question or re.search(r"[\ud800-\udfff\x00]", question):
        raise APIError(400, "invalid_question")
    if len(question) > MAX_QUESTION:
        raise APIError(422, "question_too_long")
    return question


class ResearchBridge:
    def __init__(self, live: LiveRag):
        self.live = live
        documents = {}
        for row in live.engine.passages:
            document = documents.setdefault(row["doc_id"], {
                "title": row["title"],
                "filename": row["filename"],
                "type": Path(row["filename"]).suffix[1:].upper(),
                "term": row["version"],
                "block_count": 0,
                "url": verified_url(row["url"]),
            })
            document["block_count"] += 1
        self.documents = list(documents.values())

    def ask(self, question: str) -> dict:
        language = self.live.engine.detect_language(question)
        if GRADUATION_CREDITS.search(question):
            if GLOBAL_CAMPUS.search(question) and not re.search(r"首尔|서울\s*캠퍼스|seoul\s+campus", question, re.I):
                return self.web_response(language, "campus_not_covered", [])
            if not (CAMPUS.search(question) and COHORT.search(question)):
                return self.web_response(language, "scope_clarification", [])
        if RETURN_FROM_LEAVE.search(question) and DOCUMENT_REQUEST.search(question) and not LEAVE_KIND.search(question):
            return self.web_response(language, "leave_scope", [])
        try:
            payload = self.live.ask(question)
        except APIError as exc:
            if exc.code != "output_truncated":
                raise
            return self.truncated_evidence(question)
        behavior = self.live.engine.classify_behavior(
            payload["answer"], payload["citations"], payload["question_language_hint"]
        )
        if behavior == "answer_without_citation":
            markers = EVIDENCE_LIMIT.get(payload["question_language_hint"], ())
            if any(marker in payload["answer"].casefold() for marker in markers):
                behavior = "insufficient_evidence"
        undergrad = bool(UNDERGRAD.search(question))
        graduate = bool(GRADUATE.search(question))
        if undergrad != graduate:
            expected = "undergraduate" if undergrad else "graduate"
            citations = payload["citations"]
            wrong_scope = any(
                STUDENT_SCOPE.get(self.live.passages[citation["chunk_id"]]["doc_id"]) != expected
                for citation in citations
            )
            if wrong_scope:
                return self.web_response(language, "insufficient_evidence", payload["retrieved"])
        if not payload["citations"] and behavior == "answer_without_citation":
            return self.web_response(language, "insufficient_evidence", payload["retrieved"])
        return {**payload, "behavior": behavior}

    @staticmethod
    def web_response(language: str, behavior: str, candidates: list[dict]) -> dict:
        return {
            "answer": WEB_MESSAGES[language][behavior],
            "behavior": "scope_clarification" if behavior == "leave_scope" else behavior,
            "question_language_hint": language,
            "citations": [],
            "retrieved": candidates,
            "unbound_citations": 0,
        }

    def truncated_evidence(self, question: str) -> dict:
        # Repeat local retrieval only. An incomplete provider response is never surfaced.
        with self.live.encoder_lock:
            blocks = self.live.engine.retrieve(question)
        retrieved = [{
            "source_id": block.source_id,
            "rank": block.rank,
            "chunk_id": block.chunk_id,
            "filename": block.filename,
            "location": block.location,
            "text_ko": block.text_ko,
            "official_url": verified_url(self.live.passages[block.chunk_id]["url"]),
        } for block in blocks]
        return {
            "error": {"code": "output_truncated"},
            "needs_graduation_scope": bool(GRADUATION_CREDITS.search(question)),
            "answer": "",
            "question_language_hint": self.live.engine.detect_language(question),
            "citations": [],
            "retrieved": retrieved,
        }


class Handler(BaseHTTPRequestHandler):
    server_version = "HufsAcademicWeb"
    sys_version = ""

    def setup(self):
        self.request.settimeout(12)
        super().setup()

    def log_message(self, *_):
        # No client-controlled URLs, questions, response bodies, or headers in logs.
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
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
                             "form-action 'self'; object-src 'none'")
            self.end_headers()
            self.wfile.write(data)
        except (ConnectionError, socket.timeout):
            return

    def send_json(self, status: int, data: dict):
        self.send_body(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        path = self.path.partition("?")[0]
        if path in ASSETS:
            name, media_type = ASSETS[path]
            self.send_body(200, (PUBLIC / name).read_bytes(), media_type + "; charset=utf-8")
        elif path in {"/api/research", "/api/health"}:
            bridge = self.server.rag
            try:
                configured = bool(bridge.live.credential)
            except APIError:
                configured = False
            metadata = {
                "connected": True,
                "credential_configured": configured,
                "model": bridge.live.engine.model_name,
                "retriever": bridge.live.engine.cfg["embedding"]["model"],
                "top_k": research.TOP_K,
                "corpus_frozen_at": bridge.live.frozen_at,
                "documents": bridge.documents,
            }
            if path == "/api/research":
                self.send_json(200, metadata)
            else:
                self.send_json(200 if configured else 503, {"ok": configured, **metadata})
        else:
            self.send_json(404, {"error": {"code": "not_found"}})

    def do_POST(self):
        try:
            if self.path != "/api/ask":
                raise APIError(404, "not_found")
            # Same-origin browser requests only; a non-browser client may omit Origin.
            origin = self.headers.get("Origin")
            host = self.headers.get("Host", "")
            if origin is not None and origin not in {f"http://{host}", f"https://{host}"}:
                raise APIError(403, "cross_origin")
            if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
                raise APIError(415, "expected_json")
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,10}", lengths[0]):
                raise APIError(400, "invalid_json")
            length = int(lengths[0])
            if length > 48 * 1024:
                raise APIError(413, "body_too_large")
            question = decode_question(self.rfile.read(length))
            if not self.server.slots.acquire(blocking=False):
                raise APIError(503, "busy")
            try:
                answer = self.server.rag.ask(question)
            finally:
                self.server.slots.release()
            self.send_json(502 if "error" in answer else 200, answer)
        except APIError as exc:
            self.send_json(exc.status, {"error": {"code": exc.code}})
        except socket.timeout:
            self.send_json(408, {"error": {"code": "request_timeout"}})
        except Exception as exc:
            logging.error("Unhandled Web request failure: %s", type(exc).__name__)
            self.send_json(500, {"error": {"code": "service_error"}})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18868)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        live = LiveRag()
        live.warm_encoder()
    except Exception as exc:
        raise SystemExit(f"Cannot initialize frozen E3 ({type(exc).__name__}). See START-HERE.md.") from None
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.rag = ResearchBridge(live)
        server.slots = threading.BoundedSemaphore(1)
        logging.info("HUFS E3: http://127.0.0.1:%s/", server.server_port)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
