"""Stateless Web adapter for the frozen HUFS E3 request format."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from functools import cached_property
from urllib.parse import urlsplit

import httpx

from hufs_single_university.app import engine as research


LOG = logging.getLogger("hufs.web")
FORMAL = research.WORK / "runs/formal_e2_e3_test_001/manifest.json"
GOLD = research.CORPUS_PATH.parent / "manifest.json"
EXPECTED_DECODE = {
    "model": "qwen3.7-plus-2026-05-26", "temperature": 0, "max_tokens": 800,
    "enable_thinking": False, "response_format": {"type": "json_object"},
}
ENDPOINT = "https://dashscope.aliyuncs.com/compatible-mode/v1"
MAX_QUESTION = 2000


class APIError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


def verified_url(value: str) -> str | None:
    parts = urlsplit(value)
    if (parts.scheme == "https" and parts.netloc == parts.hostname and parts.hostname
            and (parts.hostname == "hufs.ac.kr" or parts.hostname.endswith(".hufs.ac.kr"))):
        return value
    return None


def verbatim_span(quote: str, original: str) -> str | None:
    """Match ignoring whitespace, but return the actual characters from the corpus."""
    if quote in original:
        return quote
    indices = [m.start() for m in re.finditer(r"\S", original)]
    compact = "".join(original[i] for i in indices)
    needle = re.sub(r"\s+", "", quote)
    position = compact.find(needle) if needle else -1
    return original[indices[position]:indices[position + len(needle) - 1] + 1] if position >= 0 else None


def parse_response(raw: dict, model: str) -> tuple[str, list]:
    try:
        if raw["model"] != model:
            raise APIError(502, "unexpected_model")
        choice = raw["choices"][0]
        if choice["finish_reason"] == "length":
            raise APIError(502, "output_truncated")
        if choice["finish_reason"] != "stop":
            raise APIError(502, "incomplete_output")
        result = json.loads(choice["message"]["content"])
        answer, citations = result["answer"], result.get("citations", [])
        if not isinstance(answer, str) or not answer.strip() or not isinstance(citations, list):
            raise ValueError
        return answer.strip(), citations
    except (ValueError, KeyError, IndexError, TypeError):
        raise APIError(502, "invalid_model_output") from None


class LiveRag:
    def __init__(self) -> None:
        self.engine = research.HufsQaEngine()
        common = research.common
        formal = common.read_json(FORMAL)
        gold = common.read_json(GOLD)
        index = common.read_json(research.INDEX_DIR / "manifest.json")
        if not all((
            formal["decode_payload"] == EXPECTED_DECODE,
            formal["automatic_retries"] == 0,
            formal["endpoint"] == self.engine.endpoint == ENDPOINT,
            formal["model"] == self.engine.model_name == EXPECTED_DECODE["model"],
            formal["prompt_sha256"] == hashlib.sha256(self.engine.system_prompt.encode()).hexdigest(),
            formal["test_manifest_sha256"] == index["test_manifest_sha256"] == common.sha_file(GOLD),
            formal["e1_rankings_sha256"] == index["outputs"]["rankings.jsonl"],
            gold["files"]["corpus.jsonl"] == common.sha_file(research.CORPUS_PATH),
            index["outputs"]["evidence.npy"] == common.sha_file(research.EVIDENCE_NPY),
            index["config"] == self.engine.cfg,
            index["retrieval"]["e3_retriever"] == "e5",
            index["retrieval"]["e3_top_k"] == research.TOP_K == 5,
            gold["n_chunks"] == len(self.engine.passages) == 70,
            [r["chunk_id"] for r in self.engine.passages] == [r[0] for r in index["evidence_rows_and_tokens"]],
        )):
            raise ValueError("Frozen research input verification failed")
        self.decode = formal["decode_payload"]
        self.passages = {row["chunk_id"]: row for row in self.engine.passages}
        self.frozen_at = gold["frozen_at"]
        self.encoder_lock = threading.Lock()

    @cached_property
    def credential(self) -> str:
        try:
            return self.engine._api_key()
        except ValueError:
            raise APIError(503, "missing_credential") from None

    def warm_encoder(self) -> None:
        with self.encoder_lock:
            self.engine._load_encoder()

    def ask(self, question: str) -> dict:
        key = self.credential
        try:
            with self.encoder_lock:
                blocks = self.engine.retrieve(question)
        except ValueError as exc:
            if str(exc).startswith("Input exceeds the approved 512-token limit"):
                raise APIError(422, "embedding_limit") from None
            raise

        candidates = []
        sources = []
        for b in blocks:
            row = self.passages[b.chunk_id]
            source = dict(source_id=b.source_id, title=b.title, filename=b.filename,
                          location=b.location, text_ko=b.text_ko)
            sources.append(source)
            candidates.append({**source, "chunk_id": b.chunk_id, "rank": b.rank,
                               "score": round(b.score, 6), "official_url": verified_url(row["url"])})
        payload = {**self.decode, "messages": [
            {"role": "system", "content": self.engine.system_prompt},
            {"role": "user", "content": json.dumps({"question": question, "sources": sources}, ensure_ascii=False)},
        ]}
        try:
            with httpx.Client(timeout=httpx.Timeout(90, connect=10), follow_redirects=False) as client:
                response = client.post(ENDPOINT + "/chat/completions",
                                       headers={"Authorization": f"Bearer {key}"}, json=payload)
                response.raise_for_status()
            raw = response.json()
        except httpx.TimeoutException:
            raise APIError(504, "provider_timeout") from None
        except httpx.HTTPStatusError as exc:
            LOG.warning("Generation provider HTTP %s", exc.response.status_code)
            raise APIError(503 if exc.response.status_code == 429 else 502, "provider_rejected") from None
        except httpx.RequestError:
            raise APIError(502, "provider_unreachable") from None
        except ValueError:
            raise APIError(502, "invalid_model_output") from None

        answer, proposed = parse_response(raw, self.engine.model_name)
        by_id = {c["source_id"]: c for c in candidates}
        citations = []
        seen = set()
        for citation in proposed:
            if not isinstance(citation, dict) or not all(isinstance(citation.get(k), str)
                    for k in ("source_id", "filename", "location", "quote_ko")):
                continue
            candidate = by_id.get(citation["source_id"].strip())
            if not candidate or any(citation[k].strip() != candidate[k] for k in ("filename", "location")):
                continue
            quote = citation["quote_ko"].strip()
            if not quote or not (span := verbatim_span(quote, candidate["text_ko"])):
                continue
            identity = (candidate["source_id"], span)
            if identity in seen:
                continue
            seen.add(identity)
            citations.append({k: candidate[k] for k in (
                "source_id", "chunk_id", "title", "filename", "location", "official_url") } | {"quote_ko": span})

        # Do not let a provider echo a configured credential through generated text.
        if key in answer:
            raise APIError(502, "invalid_model_output")
        return {
            "answer": answer, "question_language_hint": self.engine.detect_language(question),
            "citations": citations, "retrieved": candidates, "unbound_citations": len(proposed) - len(citations),
            "model": self.engine.model_name, "retriever": self.engine.cfg["embedding"]["model"],
            "top_k": research.TOP_K, "corpus_frozen_at": self.frozen_at,
        }
