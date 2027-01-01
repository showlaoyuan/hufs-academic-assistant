"""Shared I/O and the existing normalized-dot-product workflow, isolated from history.

Imports do not load an embedding model, call a generator, or create artifacts.
Only explicit build/E1/E3 entry points may do those things.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = "configs/undergraduate_formal_v1.json"
CODE_FILES = (
    "scripts/undergraduate_formal_common.py", "scripts/build_undergraduate_index.py",
    "scripts/run_undergraduate_e1.py", "scripts/run_undergraduate_e3.py",
    "scripts/3_build_embeddings.py", "scripts/retrieve.py", "scripts/5_generate_answer.py",
)


def now() -> str:
    return datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")


def path(value: str | Path) -> Path:
    candidate = Path(value)
    return (candidate if candidate.is_absolute() else ROOT / candidate).resolve()


def relative(value: Path) -> str:
    return value.resolve().relative_to(ROOT).as_posix()


def sha_file(value: Path) -> str:
    digest = hashlib.sha256()
    with value.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def read_json(value: Path) -> dict:
    return json.loads(value.read_text(encoding="utf-8-sig"))


def read_jsonl(value: Path) -> list[dict]:
    return [json.loads(line) for line in value.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def write_json(value: Path, data: object) -> None:
    with value.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def write_jsonl(value: Path, rows: list[dict]) -> None:
    with value.open("x", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def load_config(value: str) -> tuple[dict, Path]:
    filename = path(value)
    cfg = read_json(filename)
    # These are the researcher-approved constants, not alternative experiments.
    emb, ret = cfg["embedding"], cfg["retrieval"]
    if (emb["model"], emb["snapshot"], emb["max_seq_length"], emb["dimension"], emb["pooling"],
        emb["normalize_embeddings"], emb["text_field"], cfg["chunking"], ret["primary_top_k"],
        ret["saturation_top_k"], cfg["e3"]["top_k"]) != (
        "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "e8f8c211226b894fcb81acc59f3b34ba3efd5f42", 512, 384, "mean", True, "text", False, 1, 5, 1):
        raise ValueError("Configuration differs from the approved formal setup")
    amendment = path(cfg["amendment"])
    if not amendment.is_file() or not amendment.read_text(encoding="utf-8-sig").strip():
        raise FileNotFoundError(
            f"Save the researcher's complete approved amendment verbatim before execution: {amendment}")
    for key in ("corpus", "questions"):
        if sha_file(path(cfg[key])) != cfg[key + "_sha256"]:
            raise ValueError(f"Frozen {key} hash mismatch")
    return cfg, filename


def input_hashes(cfg: dict, config_path: Path, extra: tuple[Path, ...] = ()) -> dict[str, str]:
    files = [config_path, *(path(cfg[key]) for key in (
        "protocol", "amendment", "corpus", "core_manifest", "questions", "gold_manifest")),
        *(path(name) for name in CODE_FILES), *extra]
    return {relative(p): sha_file(p) for p in files}


def verify_hashes(expected: dict[str, str]) -> None:
    changed = [name for name, digest in expected.items() if sha_file(path(name)) != digest]
    if changed:
        raise ValueError("Recorded inputs changed: " + ", ".join(changed))


def new_directory(value: str, cfg: dict) -> Path:
    destination, allowed = path(value), path(cfg["experiment_root"])
    experiment_base = ROOT / "data/experiments"
    if allowed == experiment_base or not allowed.is_relative_to(experiment_base):
        raise ValueError("Experiment root must be a version directory under data/experiments")
    if destination == allowed or not destination.is_relative_to(allowed):
        raise ValueError(f"Output must be a new child directory of {allowed}")
    if destination.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.mkdir(exist_ok=False)
    return destination


class EventLog:
    def __init__(self, directory: Path, stage: str) -> None:
        self.stage = stage
        self.stream = (directory / "events.jsonl").open("x", encoding="utf-8", newline="\n")

    def event(self, event: str, **data) -> None:
        row = {"time": now(), "stage": self.stage, "event": event, **data}
        self.stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        self.stream.flush()
        print(json.dumps(row, ensure_ascii=False), flush=True)

    def close(self) -> None:
        self.stream.close()


def save_setup(directory: Path, cfg: dict, inputs: dict[str, str]) -> None:
    write_json(directory / "config_snapshot.json", cfg)
    write_json(directory / "input_hashes.json", inputs)
    (directory / "protocol_amendment.md").write_bytes(path(cfg["amendment"]).read_bytes())
    snapshots = directory / "code_snapshot"
    snapshots.mkdir()
    for name in CODE_FILES:
        target = snapshots / Path(name).name
        with target.open("xb") as stream:
            stream.write(path(name).read_bytes())


def seal(directory: Path, stage: str, status: str, inputs: dict[str, str], **extra) -> dict:
    verify_hashes(inputs)
    files = {p.relative_to(directory).as_posix(): sha_file(p) for p in sorted(directory.rglob("*"))
             if p.is_file() and p.name not in {"manifest.json", "SHA256SUMS"}}
    manifest = {"stage": stage, "status": status, "finished_at": now(), "input_hashes": inputs,
                "files": files, **extra}
    write_json(directory / "manifest.json", manifest)
    files["manifest.json"] = sha_file(directory / "manifest.json")
    with (directory / "SHA256SUMS").open("x", encoding="utf-8", newline="\n") as stream:
        for name, digest in sorted(files.items()):
            stream.write(f"{digest}  {name}\n")
    return manifest


def load_sealed(directory: Path, cfg: dict, stage: str) -> dict:
    manifest = read_json(directory / "manifest.json")
    if manifest["stage"] != stage or manifest["status"] != "completed":
        raise ValueError(f"Incomplete or wrong-stage artifact: {directory}")
    for line in (directory / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        target = (directory / name).resolve()
        if not target.is_relative_to(directory.resolve()) or sha_file(target) != digest:
            raise ValueError(f"Artifact checksum mismatch: {name}")
    if read_json(directory / "config_snapshot.json") != cfg:
        raise ValueError("Upstream artifact uses a different configuration")
    verify_hashes(manifest["input_hashes"])
    return manifest


def model_path(cfg: dict) -> Path:
    return ROOT / ".cache/sentence_transformers" / (
        "models--sentence-transformers--paraphrase-multilingual-MiniLM-L12-v2/snapshots") / cfg["embedding"]["snapshot"]


def load_model(cfg: dict):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    from sentence_transformers import SentenceTransformer
    snapshot = model_path(cfg)
    pooling = read_json(snapshot / "1_Pooling/config.json")
    if not pooling["pooling_mode_mean_tokens"] or any(value for key, value in pooling.items()
            if key.startswith("pooling_mode_") and key != "pooling_mode_mean_tokens"):
        raise ValueError("The frozen snapshot must use mean pooling only")
    model = SentenceTransformer(str(snapshot), local_files_only=True, device=cfg["embedding"]["device"])
    model.max_seq_length = cfg["embedding"]["max_seq_length"]
    if model.get_sentence_embedding_dimension() != cfg["embedding"]["dimension"]:
        raise ValueError("Unexpected embedding dimension")
    return model


def encode_checked(model, texts: list[str], cfg: dict):
    """Retain the old model.encode settings, refusing silent truncation."""
    import numpy as np
    counts = []
    for text in texts:
        ids = model.tokenizer(text, truncation=False, add_special_tokens=True)["input_ids"]
        if len(ids) > cfg["embedding"]["max_seq_length"]:
            raise ValueError("Input exceeds the approved 512-token limit; no automatic splitting")
        actual = model.tokenize([text])["input_ids"][0].tolist()
        if actual != ids:
            raise ValueError("Model tokenization changed or truncated the original text")
        counts.append(len(ids))
    matrix = model.encode(texts, batch_size=cfg["embedding"]["batch_size"], convert_to_numpy=True,
                          normalize_embeddings=True, show_progress_bar=False)
    matrix = np.asarray(matrix, dtype=np.float32)
    if matrix.shape != (len(texts), cfg["embedding"]["dimension"]) or not np.isfinite(matrix).all():
        raise ValueError("Invalid embedding matrix")
    if not np.allclose(np.linalg.norm(matrix, axis=1), 1, atol=1e-6):
        raise ValueError("Embeddings are not L2-normalized")
    return matrix, counts


def load_index(directory: Path, cfg: dict, vectors: bool = True):
    manifest = load_sealed(directory, cfg, "index")
    units = read_jsonl(directory / "evidence_rows.jsonl")
    if len(units) != 18 or any(u["row"] != i or u["chunk_id"] != u["evidence_id"]
                              for i, u in enumerate(units)):
        raise ValueError("Invalid evidence row mapping")
    matrix = None
    if vectors:
        import numpy as np
        matrix = np.load(directory / "chunk_embeddings.npy", allow_pickle=False)
        if matrix.shape != (18, 384):
            raise ValueError("Invalid formal index shape")
    return units, matrix, manifest


def rank_school(query_vector, units: list[dict], matrix, school_id: str) -> list[dict]:
    """The existing dot product and argsort, with an explicit school filter."""
    import numpy as np
    indices = [i for i, unit in enumerate(units) if unit["school_id"] == school_id]
    if not indices:
        raise ValueError(f"No evidence for explicit school_id={school_id}")
    scores = matrix[indices] @ query_vector
    order = np.argsort(-scores, kind="stable")
    return [{"rank": rank, "score": float(scores[j]), "row": indices[j],
             **{key: units[indices[j]][key] for key in (
                 "evidence_id", "school_id", "source_id", "official_locator", "source_locator_ids", "text_sha256")}}
            for rank, j in enumerate(order, 1)]


def retrieval_metrics(ranking: list[dict], gold_ids: list[str]) -> dict:
    gold = set(gold_ids)
    if not gold:
        raise ValueError("Gold evidence IDs are required, including boundary evidence for refusal items")
    first = next((r["rank"] for r in ranking if r["evidence_id"] in gold), None)
    metrics = {"first_gold_rank": first, "reciprocal_rank": 1 / first if first else 0.0,
               "reciprocal_rank_at_10": 1 / first if first and first <= 10 else 0.0,
               "school_candidate_count": len(ranking), "top5_saturated": len(ranking) <= 5}
    for k in (1, 5):
        hits = len(gold.intersection(r["evidence_id"] for r in ranking[:k]))
        metrics[f"recall_at_{k}"] = hits / len(gold)
        metrics[f"success_at_{k}"] = int(hits > 0)
    return metrics


def metric_summary(rows: list[dict]) -> dict:
    names = ("recall_at_1", "success_at_1", "reciprocal_rank", "reciprocal_rank_at_10",
             "recall_at_5", "success_at_5")

    def means(items: list[dict]) -> dict:
        averaged = {name: sum(r["metrics"][name] for r in items) / len(items)
                    if items else None for name in names}
        averaged["mrr"] = averaged.pop("reciprocal_rank")
        averaged["mrr_at_10"] = averaged.pop("reciprocal_rank_at_10")
        return {"query_count": len(items), **averaged}

    return {"statistical_unit": "knowledge_id; three paired language queries",
            "primary_metrics": ["recall_at_1", "success_at_1", "mrr"],
            "top5_interpretation": "saturation diagnostic only; not a discriminative primary result",
            "unanswerable_interpretation": "Retrieval targets boundary evidence; these scores do not establish answerability",
            "all_queries": means(rows),
            "by_language": {lang: means([r for r in rows if r["question_language"] == lang])
                            for lang in ("zh", "ko", "en")},
            "by_answerability": {str(flag).lower(): means([r for r in rows if r["answerable"] == flag])
                                 for flag in (True, False)},
            "school_candidate_counts": dict(Counter({r["school_id"]: r["metrics"]["school_candidate_count"] for r in rows})),
            "all_top5_saturated": all(r["metrics"]["top5_saturated"] for r in rows)}


def question_fields(question: dict) -> dict:
    # References and necessary fact lists are never part of a generation request.
    return {key: question[key] for key in (
        "question_id", "knowledge_id", "question_language", "question", "school_id", "answerable")}


def table_data(unit: dict, cfg: dict) -> dict:
    structure = unit.get("evidence_structure") or {}
    return {key: structure[key] for key in cfg["e3"]["table_keys"] if key in structure}


def build_context(unit: dict, cfg: dict) -> str:
    """Keep the full frozen text and table data; exclude research/Gold notes."""
    block = (f"[E1]\nEvidence ID: {unit['evidence_id']}\nSource ID: {unit['source_id']}\n"
             f"Source: {unit['official_original_path']}\nOfficial locator: {unit['official_locator']}\n"
             f"Source locator IDs: {json.dumps(unit['source_locator_ids'], ensure_ascii=False)}\n"
             f"Text:\n{unit['text']}")
    tables = table_data(unit, cfg)
    if tables:
        block += "\nFrozen table data:\n" + json.dumps(tables, ensure_ascii=False, indent=2)
    return block


def language_prompt(template: str, language: str) -> str:
    settings = {
        "zh": ("中文", "最终中文回答", "无法从现有文档中确认。"),
        "ko": ("韩文", "최종 한국어 답변", "현재 문서에서 확인할 수 없습니다."),
        "en": ("英文", "Final English answer", "Cannot be confirmed from the available documents."),
    }
    name, answer_label, refusal = settings[language]
    return template.replace("使用中文回答。", f"使用{name}回答。") \
        .replace("最终中文回答", answer_label).replace("无法从现有文档中确认。", refusal)
