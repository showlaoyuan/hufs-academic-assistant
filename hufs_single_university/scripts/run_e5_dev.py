"""Run the HUFS paired E5 development baseline against the signed development Gold."""
import argparse
import importlib.metadata
import os
from pathlib import Path
import sys
import tempfile

import numpy as np

WORK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORK.parent / "scripts"))
import undergraduate_formal_common as common

REVISION = "d128750597153bb5987e10b1c3493a34e5a4502a"
GOLD = WORK / "data/gold/dev10_frozen_v2"
GOLD_SHA = "3de3a46d3cb950a7b90d02c66946d5f31fb5ee2cf495b5111035b98108325527"
SNAPSHOT = WORK.parent / ".cache/sentence_transformers/models--intfloat--multilingual-e5-base/snapshots/d128750597153bb5987e10b1c3493a34e5a4502a"
CONFIG = {
    "model": "intfloat/multilingual-e5-base", "snapshot": REVISION,
    "dimension": 768, "max_seq_length": 512, "pooling": "mean",
    "normalize_embeddings": True, "query_prefix": "query: ", "passage_prefix": "passage: ",
    "device": "cpu", "batch_size": 16, "local_files_only": True,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    run_id = parser.parse_args().run_id
    if not run_id.isidentifier():
        parser.error("Specify a fresh run directory name")
    destination = WORK / "runs" / run_id
    if destination.exists():
        raise FileExistsError(destination)
    if common.sha_file(GOLD / "manifest.json") != GOLD_SHA:
        raise ValueError("Unexpected Gold manifest")
    for name, digest in common.read_json(GOLD / "manifest.json")["files"].items():
        if common.sha_file(GOLD / name) != digest:
            raise ValueError(f"Frozen input changed: {name}")
    evidence = common.read_jsonl(GOLD / "evidence.jsonl")
    queries = common.read_jsonl(GOLD / "queries.jsonl")
    rules = {r["intent_id"]: r for r in common.read_jsonl(GOLD / "evaluation_map.jsonl")}
    if any(q["split"] != "dev" for q in queries):
        raise ValueError("Expected dev queries")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    from sentence_transformers import SentenceTransformer
    snapshot_hashes = {p.relative_to(SNAPSHOT).as_posix(): common.sha_file(p)
                       for p in sorted(SNAPSHOT.rglob("*")) if p.is_file()}
    if snapshot_hashes["model.safetensors"] != "a18a44fad1d0b46ded15928144138cff1135d5cc8233bdd90be5f18822de09a7":
        raise ValueError("Unexpected E5 weights")
    model = SentenceTransformer(str(SNAPSHOT), device="cpu", local_files_only=True, trust_remote_code=False)
    if model.max_seq_length != CONFIG["max_seq_length"] or model.get_sentence_embedding_dimension() != CONFIG["dimension"]:
        raise ValueError("Unexpected model limits")
    cfg = {"embedding": CONFIG}
    passages = [CONFIG["passage_prefix"] + row["quote_ko"] for row in evidence]
    questions = [CONFIG["query_prefix"] + row["question"] for row in queries]
    docs, doc_lengths = common.encode_checked(model, passages, cfg)
    vectors, question_lengths = common.encode_checked(model, questions, cfg)
    ids = [row["chunk_id"] for row in evidence]
    rows = []
    for q, scores, length in zip(queries, vectors @ docs.T, question_lengths, strict=True):
        ranking = [{"chunk_id": ids[i], "score": float(scores[i])} for i in np.argsort(-scores, kind="stable")]
        rule = rules[q["intent_id"]]
        accepted = set(rule["required_evidence"] + rule["alternative_to_single_required"])
        rank = next((i for i, item in enumerate(ranking, 1) if item["chunk_id"] in accepted), None)
        rows.append({**q, "tokens": length, "ranking": ranking, "first_gold_rank": rank})
    summary = {}
    for language in ("all", "zh", "ko", "en"):
        ranks = [r["first_gold_rank"] for r in rows if r["first_gold_rank"] and language in ("all", r["language"])]
        summary[language] = {"n": len(ranks), "hits_at_1": ranks.count(1), "hits_at_5": sum(i <= 5 for i in ranks),
                             "mrr": sum(1 / i for i in ranks) / len(ranks)}
    out = Path(tempfile.mkdtemp(dir=destination.parent, prefix=run_id + "_staging_"))
    common.write_jsonl(out / "rankings.jsonl", rows)
    common.write_json(out / "summary.json", summary)
    np.save(out / "evidence.npy", docs)
    np.save(out / "queries.npy", vectors)
    common.write_json(out / "manifest.json", {
        "completed_at": common.now(), "split": "dev", "config": cfg,
        "retrieval": {"rank_all": len(ids), "metrics_k": [1, 5], "score": "normalized dot product",
                      "tie_break": "stable evidence row order", "mrr": "first positive in full ranking",
                      "gold_action_for_scoring": "answer"},
        "gold_manifest_sha256": GOLD_SHA, "evidence_rows_and_tokens": list(zip(ids, doc_lengths)),
        "input_fields": ["question", "quote_ko"], "no_truncation_check": "full prefixed token IDs vs actual model input",
        "weight_format": "safetensors", "model_files": snapshot_hashes,
        "versions": {k: importlib.metadata.version(k) for k in ("numpy","torch","transformers","sentence-transformers")},
        "code": {p.name: common.sha_file(p) for p in (Path(__file__), Path(common.__file__))},
        "outputs": {p.name: common.sha_file(p) for p in out.iterdir()},
    })
    out.rename(destination)
    print(summary)


if __name__ == "__main__":
    main()
