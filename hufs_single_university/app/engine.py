"""Live HUFS academic-administration QA: E5 Top-5 retrieval + Qwen generation.

Reads the frozen Korean corpus and sealed E5 passage index. Does not write to
gold, runs, results, or manuscript directories.
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

WORK = Path(__file__).resolve().parents[1]
REPO = WORK.parent
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(WORK / "scripts"))

import undergraduate_formal_common as common  # noqa: E402
import run_e2_dev as e2  # noqa: E402
import run_e5_dev as e5  # noqa: E402

CORPUS_PATH = WORK / "data/gold/test_frozen_v1/corpus.jsonl"
INDEX_DIR = WORK / "runs/e1_e5_test_001"
EVIDENCE_NPY = INDEX_DIR / "evidence.npy"
TOP_K = 5
READ_ONLY_DIRS = (
    WORK / "data/gold",
    WORK / "runs",
    WORK / "results",
    WORK / "manuscript",
)


@dataclass(frozen=True)
class RetrievedBlock:
    rank: int
    score: float
    source_id: str
    chunk_id: str
    title: str
    filename: str
    location: str
    text_ko: str


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


class HufsQaEngine:
    def __init__(self) -> None:
        self._assert_read_only_inputs()
        self.passages = common.read_jsonl(CORPUS_PATH)
        self.doc_matrix = np.load(EVIDENCE_NPY, allow_pickle=False).astype(np.float32)
        if self.doc_matrix.shape != (len(self.passages), 768):
            raise ValueError(
                f"Sealed E5 index shape {self.doc_matrix.shape} does not match "
                f"{len(self.passages)} corpus windows"
            )
        if not np.allclose(np.linalg.norm(self.doc_matrix, axis=1), 1, atol=1e-5):
            raise ValueError("Sealed E5 passage vectors are not L2-normalized")
        self.cfg = {
            "embedding": {
                "model": "intfloat/multilingual-e5-base",
                "snapshot": e5.REVISION,
                "dimension": 768,
                "max_seq_length": 512,
                "pooling": "mean",
                "normalize_embeddings": True,
                "query_prefix": "query: ",
                "passage_prefix": "passage: ",
                "device": "cpu",
                "batch_size": 16,
                "local_files_only": True,
            }
        }
        # Reuse the sealed formal E2/E3 generation settings.
        self.system_prompt = e2.SYSTEM
        self.model_name = e2.MODEL
        self.endpoint = e2.ENDPOINT
        self._encoder = None

    @staticmethod
    def _assert_read_only_inputs() -> None:
        for path in (CORPUS_PATH, EVIDENCE_NPY, INDEX_DIR / "manifest.json"):
            if not path.is_file():
                raise FileNotFoundError(path)
        for directory in READ_ONLY_DIRS:
            if not directory.is_dir():
                raise FileNotFoundError(directory)

    def _load_encoder(self):
        if self._encoder is not None:
            return self._encoder
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        os.environ["TOKENIZERS_PARALLELISM"] = "false"
        from sentence_transformers import SentenceTransformer

        baseline = common.read_json(INDEX_DIR / "manifest.json")
        for name, digest in baseline["model_files"].items():
            if common.sha_file(e5.SNAPSHOT / name) != digest:
                raise ValueError(f"E5 snapshot mismatch: {name}")
        model = SentenceTransformer(
            str(e5.SNAPSHOT),
            device="cpu",
            local_files_only=True,
            trust_remote_code=False,
        )
        model.max_seq_length = 512
        dim = (
            model.get_embedding_dimension()
            if hasattr(model, "get_embedding_dimension")
            else model.get_sentence_embedding_dimension()
        )
        if dim != 768:
            raise ValueError("Unexpected E5 embedding dimension")
        self._encoder = model
        return model

    @staticmethod
    def detect_language(text: str) -> str:
        hangul = len(re.findall(r"[\uac00-\ud7a3]", text))
        han = len(re.findall(r"[\u4e00-\u9fff]", text))
        latin = len(re.findall(r"[A-Za-z]", text))
        counts = {"ko": hangul, "zh": han, "en": latin}
        if max(counts.values()) == 0:
            return "zh"
        return max(counts, key=counts.get)

    @staticmethod
    def location_of(row: dict) -> str:
        location = row.get("locator")
        if location:
            return location
        if "pdf_page" in row:
            return f"PDF {row['pdf_page']}"
        return ""

    def retrieve(self, question: str, top_k: int = TOP_K) -> list[RetrievedBlock]:
        question = question.strip()
        if not question:
            raise ValueError("Question is empty")
        model = self._load_encoder()
        prefixed = self.cfg["embedding"]["query_prefix"] + question
        vector, _ = common.encode_checked(model, [prefixed], self.cfg)
        scores = self.doc_matrix @ vector[0]
        order = np.argsort(-scores, kind="stable")[:top_k]
        blocks = []
        for rank, idx in enumerate(order, 1):
            row = self.passages[int(idx)]
            blocks.append(
                RetrievedBlock(
                    rank=rank,
                    score=float(scores[int(idx)]),
                    source_id=f"S{rank}",
                    chunk_id=row["chunk_id"],
                    title=row["title"],
                    filename=row.get("filename") or Path(row["source_path"]).name,
                    location=self.location_of(row),
                    text_ko=row["quote_ko"],
                )
            )
        return blocks

    def _api_key(self) -> str:
        from dotenv import dotenv_values

        key = os.getenv("DASHSCOPE_API_KEY") or dotenv_values(REPO / ".env").get(
            "DASHSCOPE_API_KEY"
        )
        if not key:
            raise ValueError("DASHSCOPE_API_KEY is required in the project .env file")
        return key

    @staticmethod
    def bind_citations(
        citations: list, blocks: list[RetrievedBlock]
    ) -> list[dict]:
        """Keep only citations that map to this turn's retrieved evidence.

        Filename and location always come from the sealed corpus window so the
        UI never displays invented coordinates.
        """
        by_id = {block.source_id: block for block in blocks}
        bound: list[dict] = []
        seen: set[tuple[str, str]] = set()
        for cite in citations:
            if not isinstance(cite, dict):
                continue
            block = by_id.get(str(cite.get("source_id") or "").strip())
            if block is None:
                continue
            quote = str(cite.get("quote_ko") or "").strip()
            if not quote:
                continue
            if quote not in block.text_ko and _compact(quote) not in _compact(
                block.text_ko
            ):
                # Reject invented excerpts that are not present in this hit.
                continue
            key = (block.source_id, quote)
            if key in seen:
                continue
            seen.add(key)
            bound.append(
                {
                    "source_id": block.source_id,
                    "chunk_id": block.chunk_id,
                    "title": block.title,
                    "filename": block.filename,
                    "location": block.location,
                    "quote_ko": quote,
                }
            )
        return bound

    def generate(self, question: str, blocks: list[RetrievedBlock]) -> dict:
        import httpx

        sources = [
            {
                "source_id": b.source_id,
                "title": b.title,
                "filename": b.filename,
                "location": b.location,
                "text_ko": b.text_ko,
            }
            for b in blocks
        ]
        payload = {
            "model": self.model_name,
            "temperature": 0,
            "max_tokens": 800,
            "enable_thinking": False,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {
                    "role": "user",
                    "content": json.dumps(
                        {"question": question.strip(), "sources": sources},
                        ensure_ascii=False,
                    ),
                },
            ],
        }
        with httpx.Client(timeout=90, follow_redirects=False) as client:
            response = client.post(
                self.endpoint + "/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key()}"},
                json=payload,
            )
            response.raise_for_status()
            raw = response.json()
        content = raw["choices"][0]["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Empty model response")
        if raw.get("model") != self.model_name:
            raise ValueError(f"Unexpected model version: {raw.get('model')}")
        answer = json.loads(content)
        if not isinstance(answer, dict) or not isinstance(answer.get("answer"), str):
            raise ValueError("Invalid answer JSON")
        citations = answer.get("citations") or []
        if not isinstance(citations, list):
            raise ValueError("citations must be a list")
        return {
            "answer": answer["answer"].strip(),
            "citations": self.bind_citations(citations, blocks),
            "raw_model": raw.get("model"),
            "usage": raw.get("usage"),
        }

    @staticmethod
    def classify_behavior(answer: str, citations: list[dict], language: str) -> str:
        """Coarse UI label for academic-administration response modes."""
        text = answer.lower()
        if citations:
            return "answer"
        clarify_markers = {
            "zh": ("请补充", "请说明", "请问您", "需要确认", "是否", "哪一类"),
            "ko": ("알려", "확인", "어느", "어떤", "필요", "말씀"),
            "en": ("please provide", "please clarify", "could you", "which", "need to know"),
        }
        refuse_markers = {
            "zh": ("无法确认", "没有足够", "资料未", "证据不足", "未能在", "不能确定"),
            "ko": ("확인할 수 없", "근거가 부족", "자료에 없", "제공되지 않", "단정할 수 없"),
            "en": (
                "cannot confirm",
                "insufficient",
                "not enough evidence",
                "does not establish",
                "unable to determine",
                "not stated",
            ),
        }
        for marker in refuse_markers.get(language, ()) + refuse_markers["en"]:
            if marker.lower() in text:
                return "insufficient_evidence"
        for marker in clarify_markers.get(language, ()) + clarify_markers["en"]:
            if marker.lower() in text:
                return "clarify"
        return "answer_without_citation"

    def answer(self, question: str) -> dict:
        language = self.detect_language(question)
        blocks = self.retrieve(question)
        generation = self.generate(question, blocks)
        behavior = self.classify_behavior(
            generation["answer"], generation["citations"], language
        )
        return {
            "question": question.strip(),
            "language": language,
            "behavior": behavior,
            "answer": generation["answer"],
            "citations": generation["citations"],
            "retrieved": [
                {
                    "rank": b.rank,
                    "score": round(b.score, 6),
                    "source_id": b.source_id,
                    "chunk_id": b.chunk_id,
                    "title": b.title,
                    "filename": b.filename,
                    "location": b.location,
                    "text_ko": b.text_ko,
                }
                for b in blocks
            ],
            "model": generation["raw_model"],
            "retriever": "intfloat/multilingual-e5-base",
            "top_k": TOP_K,
            "usage": generation.get("usage"),
            "read_only_refs": [
                str(p.relative_to(WORK).as_posix()) for p in READ_ONLY_DIRS
            ],
        }
