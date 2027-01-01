"""Demo Mode retrieval and answer logic.

The demo reuses the thesis project's citation-binding and behavior-classification
primitives, but reads only fictional synthetic data under ``demo/data``. It never
reads the frozen HUFS corpus, Gold data, formal runs, or formal results.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from hufs_single_university.app.engine import HufsQaEngine, RetrievedBlock

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(__file__).resolve().parent / "data"
CORPUS_PATH = DATA_DIR / "corpus.jsonl"
EVALUATION_PATH = DATA_DIR / "evaluation.jsonl"
CACHE_DIR = ROOT / ".cache" / "demo"
MODEL_DIR = ROOT / ".cache" / "demo-model" / "multilingual-e5-base"
INDEX_PATH = CACHE_DIR / "evidence.npy"
INDEX_MANIFEST = CACHE_DIR / "manifest.json"
MODEL_ID = "intfloat/multilingual-e5-base"
MODEL_REVISION = "d128750597153bb5987e10b1c3493a34e5a4502a"
GENERATION_MODEL = "qwen3.7-plus-2026-05-26"
ENDPOINT = "https://dashscope.aliyuncs.com/compatible-mode/v1"
TOP_K = 5
DEFAULT_THRESHOLD = 0.72

DEMO_SYSTEM = """You answer questions about a fictional university in a public software demo. Write the answer in the language of the question. Use only the supplied synthetic material. Preserve the applicable population, conditions, exceptions, dates, numbers and negation. If essential details about the student or situation are missing, ask a targeted follow-up in that language. If the material cannot establish the answer, explain the evidence limit in that language. Cite the material for each verifiable claim. Copy short Korean evidence excerpts verbatim. A citation must give the supplied filename and location. Do not invent citations. Return a JSON object with answer (string) and citations (array). Each citation has source_id, quote_ko, filename and location (strings). Use an empty array when no source supports a claim."""

MESSAGES = {
    "zh": {
        "clarify_leave": "可以先确认休学类型和当前学期吗？普通休学、入伍休学和病休的规则不同。",
        "clarify_major": "请补充已修学期数和累计平均绩点，我才能按模拟规则判断转专业资格。",
        "clarify_scholarship": "请补充绩点、家庭收入情况或 TOPIK 等级，我才能判断可能符合哪类模拟奖学金。",
        "insufficient": "模拟资料中没有足够证据回答这个问题，因此我不能确认。",
        "retrieval_only": "Demo Mode 未配置 API Key，暂不生成回答。下方是本地 E5 检索到的模拟韩文证据，可展开核验。",
    },
    "ko": {
        "clarify_leave": "휴학 유형과 현재 학기를 알려 주세요. 일반휴학, 군휴학, 질병휴학의 규정이 다릅니다.",
        "clarify_major": "이수 학기 수와 누적 평점평균을 알려 주시면 모의 규정으로 전과 자격을 확인할 수 있습니다.",
        "clarify_scholarship": "평점평균, 소득 상황 또는 TOPIK 등급을 알려 주시면 해당될 수 있는 모의 장학금을 확인할 수 있습니다.",
        "insufficient": "모의 자료에 이 질문에 답할 충분한 근거가 없어 확인할 수 없습니다.",
        "retrieval_only": "Demo Mode에 API Key가 설정되지 않아 답변을 생성하지 않았습니다. 아래는 로컬 E5가 검색한 모의 한국어 근거입니다.",
    },
    "en": {
        "clarify_leave": "Please specify the leave type and your current semester; ordinary, military, and medical leave have different rules.",
        "clarify_major": "Please provide your completed semesters and cumulative GPA so I can check eligibility under the synthetic rules.",
        "clarify_scholarship": "Please provide your GPA, household-income status, or TOPIK level so I can identify a possible synthetic scholarship.",
        "insufficient": "The synthetic materials do not contain enough evidence to answer this question, so I cannot confirm it.",
        "retrieval_only": "Demo Mode has no API key configured, so no answer was generated. The synthetic Korean evidence retrieved locally by E5 is shown below.",
    },
}


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class HashingEncoder:
    """Deterministic test encoder. It is not E5 and must not be used for metrics."""

    dimension = 384

    def encode(self, texts: list[str]) -> np.ndarray:
        vectors = np.zeros((len(texts), self.dimension), dtype=np.float32)
        for row, text in enumerate(texts):
            normalized = re.sub(r"\s+", " ", text.lower())
            grams = [normalized[i : i + 2] for i in range(max(0, len(normalized) - 1))]
            grams += re.findall(r"[\w가-힣]+", normalized)
            for gram in grams:
                digest = hashlib.sha256(gram.encode()).digest()
                vectors[row, int.from_bytes(digest[:4], "little") % self.dimension] += 1.0
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.maximum(norms, 1e-12)


class E5Encoder:
    """Pinned multilingual-E5 encoder using the official ONNX export.

    This avoids a multi-gigabyte PyTorch/CUDA installation for the public demo
    while using the same model revision, prefixes, mean pooling, normalization,
    and 512-token limit as Research Mode.
    """

    dimension = 768

    def __init__(self, model_path: Path | str | None = None):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        root = Path(model_path) if model_path is not None else MODEL_DIR
        onnx_path = root / "onnx" / "model.onnx"
        tokenizer_path = root / "onnx" / "tokenizer.json"
        if not onnx_path.exists() or not tokenizer_path.exists():
            raise FileNotFoundError(
                "Pinned E5 ONNX snapshot is missing. Run bash setup.sh or python build_demo_index.py first."
            )
        self.tokenizer = Tokenizer.from_file(str(tokenizer_path))
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        options = ort.SessionOptions()
        options.intra_op_num_threads = max(1, min(4, os.cpu_count() or 1))
        self.session = ort.InferenceSession(
            str(onnx_path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.input_names = {item.name for item in self.session.get_inputs()}

    def encode(self, texts: list[str]) -> np.ndarray:
        encodings = self.tokenizer.encode_batch(texts)
        input_ids = np.array([item.ids for item in encodings], dtype=np.int64)
        attention_mask = np.array([item.attention_mask for item in encodings], dtype=np.int64)
        feeds = {"input_ids": input_ids, "attention_mask": attention_mask}
        if "token_type_ids" in self.input_names:
            feeds["token_type_ids"] = np.zeros_like(input_ids)
        hidden = self.session.run(None, feeds)[0].astype(np.float32)
        mask = attention_mask[:, :, None].astype(np.float32)
        vectors = (hidden * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1e-12)
        vectors = vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
        if vectors.shape != (len(texts), self.dimension):
            raise ValueError(f"Unexpected E5 vector shape: {vectors.shape}")
        return vectors.astype(np.float32)


@dataclass
class DemoEngine:
    encoder: object
    threshold: float = DEFAULT_THRESHOLD

    def __post_init__(self):
        self.corpus = read_jsonl(CORPUS_PATH)
        if len(self.corpus) != 30 or not all(row.get("synthetic") is True for row in self.corpus):
            raise ValueError("Demo corpus must contain exactly 30 synthetic evidence blocks")
        self.matrix = None

    @property
    def encoder_name(self) -> str:
        return MODEL_ID if isinstance(self.encoder, E5Encoder) else "hashing-test-encoder"

    def build_matrix(self) -> np.ndarray:
        self.matrix = self.encoder.encode([f"passage: {row['text_ko']}" for row in self.corpus])
        return self.matrix

    def load_or_build_matrix(self) -> np.ndarray:
        if isinstance(self.encoder, E5Encoder) and INDEX_PATH.exists() and INDEX_MANIFEST.exists():
            manifest = json.loads(INDEX_MANIFEST.read_text(encoding="utf-8"))
            if (
                manifest.get("corpus_sha256") == sha256_file(CORPUS_PATH)
                and manifest.get("model") == MODEL_ID
                and manifest.get("revision") == MODEL_REVISION
            ):
                matrix = np.load(INDEX_PATH, allow_pickle=False).astype(np.float32)
                if matrix.shape == (len(self.corpus), 768):
                    self.matrix = matrix
                    return matrix
        return self.build_matrix()

    def retrieve(self, question: str, top_k: int = TOP_K) -> list[RetrievedBlock]:
        if self.matrix is None:
            self.load_or_build_matrix()
        vector = self.encoder.encode([f"query: {question.strip()}"])[0]
        scores = self.matrix @ vector
        order = np.argsort(-scores, kind="stable")[:top_k]
        blocks = []
        for rank, idx in enumerate(order, 1):
            row = self.corpus[int(idx)]
            blocks.append(
                RetrievedBlock(
                    rank=rank,
                    score=float(scores[int(idx)]),
                    source_id=f"S{rank}",
                    chunk_id=row["chunk_id"],
                    title=row["title"],
                    filename=row["filename"],
                    location=row["location"],
                    text_ko=row["text_ko"],
                )
            )
        return blocks

    @staticmethod
    def clarification_key(question: str) -> str | None:
        q = question.lower()
        detail = re.search(
            r"普通|入伍|病休|第一学期|几学期|累计|绩点|gpa|收入|topik|일반|군휴학|질병|첫 학기|몇 학기|평점|소득|ordinary|military|medical|first-semester|semester|income|还能|几次|原专业|돌아|몇 번|return|how many",
            q,
        )
        if re.search(r"休学|휴학|leave of absence", q) and not detail and len(q) <= 45:
            return "clarify_leave"
        if re.search(r"转专业|전과|change my major|change majors", q) and not detail and len(q) <= 45:
            return "clarify_major"
        if re.search(r"奖学金|장학금|scholarship", q) and not detail and len(q) <= 45:
            return "clarify_scholarship"
        return None

    @staticmethod
    def in_demo_scope(question: str) -> bool:
        """Transparent topic gate for the six synthetic demo topics.

        E5 cosine scores are not calibrated probabilities: in acceptance
        testing, out-of-scope dormitory/office-hour questions scored as high
        as answerable questions. The demo therefore requires a recognizable
        topic term in addition to the retrieval threshold.
        """
        return bool(
            re.search(
                r"毕业|学分|学期|학점|학기|졸업|graduat|credit|休学|复学|휴학|복학|leave|return from|转专业|전과|major|外语|托业|托福|雅思|汉语|日语|외국어|중국어|일본어|toeic|toefl|ielts|hsk|jlpt|language|奖学金|장학금|scholarship|topik|选课|重修|수강|재수강|course|retake",
                question,
                re.IGNORECASE,
            )
        )

    def decide_behavior(self, question: str, blocks: list[RetrievedBlock]) -> str:
        if self.clarification_key(question):
            return "clarify"
        if not self.in_demo_scope(question) or not blocks or blocks[0].score < self.threshold:
            return "insufficient_evidence"
        return "answer"

    @staticmethod
    def api_key() -> str | None:
        if os.getenv("DASHSCOPE_API_KEY"):
            return os.environ["DASHSCOPE_API_KEY"]
        env_path = ROOT / ".env"
        if env_path.exists():
            try:
                from dotenv import dotenv_values

                return dotenv_values(env_path).get("DASHSCOPE_API_KEY") or None
            except ImportError:
                return None
        return None

    def _generate(self, question: str, blocks: list[RetrievedBlock], key: str) -> dict:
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
            "model": GENERATION_MODEL,
            "temperature": 0,
            "max_tokens": 800,
            "enable_thinking": False,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": DEMO_SYSTEM},
                {"role": "user", "content": json.dumps({"question": question, "sources": sources}, ensure_ascii=False)},
            ],
        }
        with httpx.Client(timeout=90, follow_redirects=False) as client:
            response = client.post(
                ENDPOINT + "/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json=payload,
            )
            response.raise_for_status()
            raw = response.json()
        if raw.get("model") != GENERATION_MODEL:
            raise ValueError("Unexpected generation model version")
        content = raw["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        proposed = parsed.get("citations") or []
        citations = HufsQaEngine.bind_citations(proposed, blocks)
        # Demo citations use the same public fields as Research Mode.
        for citation in citations:
            citation["official_url"] = None
        return {
            "answer": str(parsed["answer"]).strip(),
            "citations": citations,
            "unbound_citations": len(proposed) - len(citations),
        }

    def ask(self, question: str) -> dict:
        question = question.strip()
        if not question:
            raise ValueError("Question is empty")
        language = HufsQaEngine.detect_language(question)
        blocks = self.retrieve(question)
        retrieved = [
            {
                "rank": b.rank,
                "score": round(b.score, 6),
                "source_id": b.source_id,
                "chunk_id": b.chunk_id,
                "title": b.title,
                "filename": b.filename,
                "location": b.location,
                "text_ko": b.text_ko,
                "official_url": None,
                "synthetic": True,
            }
            for b in blocks
        ]
        base = {
            "mode": "demo",
            "synthetic": True,
            "question_language_hint": language,
            "retrieved": retrieved,
            "model": GENERATION_MODEL,
            "retriever": self.encoder_name,
            "top_k": TOP_K,
            "corpus_frozen_at": "synthetic-demo-v1",
        }
        clarify = self.clarification_key(question)
        if clarify:
            return {**base, "behavior": "scope_clarification", "answer": MESSAGES[language][clarify], "citations": [], "unbound_citations": 0}
        if not self.in_demo_scope(question) or not blocks or blocks[0].score < self.threshold:
            return {**base, "behavior": "insufficient_evidence", "answer": MESSAGES[language]["insufficient"], "citations": [], "unbound_citations": 0}
        key = self.api_key()
        if not key:
            return {**base, "behavior": "retrieval_only", "answer": MESSAGES[language]["retrieval_only"], "citations": [], "unbound_citations": 0}
        generated = self._generate(question, blocks, key)
        behavior = HufsQaEngine.classify_behavior(generated["answer"], generated["citations"], language)
        if not generated["citations"]:
            behavior = "insufficient_evidence"
            if behavior == "insufficient_evidence" and generated["answer"]:
                # Keep the model's evidence-limit explanation, but never present
                # an uncited factual answer as verified.
                if HufsQaEngine.classify_behavior(generated["answer"], [], language) == "answer_without_citation":
                    generated["answer"] = MESSAGES[language]["insufficient"]
        return {**base, "behavior": behavior, **generated}

    def documents(self) -> list[dict]:
        documents = {}
        for row in self.corpus:
            doc = documents.setdefault(
                row["doc_id"],
                {
                    "title": row["title"],
                    "filename": row["filename"],
                    "type": "PDF",
                    "term": "synthetic-demo-v1",
                    "block_count": 0,
                    "url": None,
                },
            )
            doc["block_count"] += 1
        return list(documents.values())
