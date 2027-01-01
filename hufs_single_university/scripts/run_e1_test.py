"""Freeze the signed HUFS test set and run its offline E1 baseline comparison."""
import argparse
from collections import Counter
import html
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

import run_e2_dev as dev
import run_e5_dev as e5

io = dev.io
WORK = dev.WORK
CANDIDATE = WORK / "data/gold/test_candidate_v2"
TEST = WORK / "data/gold/test_frozen_v1"
DEV_E1 = {"minilm": WORK / "runs/minilm512_dev_001", "e5": WORK / "runs/e5_base_dev_001"}
SCOPE = {"01": [*range(5, 12), *range(14, 21)], "20": [4, *range(7, 27), *range(83, 89)]}
HTML_LINES = (5168, 5239)
MAX_TOKENS = 512
OVERLAP_BUDGET = 340


def require(ok, message):
    if not ok:
        raise ValueError(message)


def normalized(text):
    return " ".join(text.split())


def candidate_inputs():
    man = io.read_json(CANDIDATE / "manifest.json")
    for name, digest in man["files"].items():
        require(io.sha_file(CANDIDATE / name) == digest, f"Candidate changed: {name}")
    for path, digest in man["historical_input_sha256"].items():
        require(io.sha_file(WORK.parent / path) == digest, f"History changed: {path}")
    dev.validate_gold()
    require(man["dev_manifest_sha256"] == io.sha_file(dev.GOLD / "manifest.json"), "Development split changed")
    signed = man["signed_review"]
    signature = "核验人及日期　" + signed["reviewer"] + "/" + signed["date"]
    sheet = (CANDIDATE / "32意图人工核验单.md").read_text(encoding="utf-8-sig")
    sections = re.findall(r"^## (T[A-D]\d\d) ·[^\n]+\n([\s\S]*?)(?=^## T|\Z)", sheet, re.M)
    gold = io.read_jsonl(CANDIDATE / "candidate_gold.jsonl")
    evidence = {v["evidence_id"]: v for v in io.read_jsonl(CANDIDATE / "candidate_evidence.jsonl")}
    require(len(sections) == len(gold) == signed["entries"] == 32 and signed["verdict"] == "通过", "Review incomplete")
    require({k for k, _ in sections} == {r["intent_id"] for r in gold}, "Review IDs differ")
    for row in gold:
        key = row["intent_id"]
        body = dict(sections)[key]
        require(body.rstrip().endswith(signature) and "裁决及原因　通过。" in body, f"Unsigned or unapproved: {key}")
        for lang in ("zh", "ko", "en"):
            qa = row["queries"][lang]
            require(qa["question"] in body and qa["reference_answer"] in body, f"Signed text differs: {qa['qa_id']}")
        ids = row["required_evidence"] + row["boundary_evidence"]
        require(len(ids) == 1 and ids[0] in evidence and "> " + evidence[ids[0]]["quote_ko"] in body,
                f"Signed evidence differs: {key}")
    return gold, evidence, signed


def models():
    out = {}
    for name, path in DEV_E1.items():
        m = io.read_json(path / "manifest.json")
        out[name] = m["config"]
    return out


def source_units():
    import csv
    import pymupdf

    with (WORK / "audit/HUFS来源清单.csv").open(encoding="utf-8-sig") as file:
        sources = {r["source_id"]: r for r in csv.DictReader(file)}
    for doc_id in ("01", "02", "20"):
        s = sources[doc_id]
        path = WORK.parent / s["local_path"]
        require(io.sha_file(path) == s["sha256"], f"Source mismatch: {doc_id}")
        meta = dict(doc_id=doc_id, title=s["title"], filename=s["filename"], url=s["official_url"],
                    version=s["version_date"], source_path=s["local_path"], source_sha256=s["sha256"])
        if doc_id == "02":
            start, end = HTML_LINES
            rows = path.read_text(encoding="utf-8").splitlines()
            raw = "\n".join(rows[start - 1:end])
            body = html.unescape(re.sub(r"<[^>]*>", " ", raw))
            yield {**meta, "locator": f"HTML L{start}–{end}", "quote_ko": body.strip()}
        else:
            with pymupdf.open(path) as pdf:
                for page in SCOPE[doc_id]:
                    loc = f"PDF {page}" if doc_id == "20" and page == 4 else f"PDF {page} / 印刷 {page - (4 if doc_id == '01' else 6)}"
                    yield {**meta, "pdf_page": page, "locator": loc, "quote_ko": pdf[page - 1].get_text()}


def length_checker(configs):
    from tokenizers import Tokenizer

    tokenizers = {}
    for name, cfg in configs.items():
        path = (e5.SNAPSHOT if name == "e5" else io.model_path(cfg)) / "tokenizer.json"
        tokenizer = Tokenizer.from_file(str(path))
        tokenizer.no_padding()
        tokenizer.no_truncation()
        tokenizers[name] = tokenizer

    def lengths(text, prefix_key):
        return {name: len(tok.encode(configs[name]["embedding"].get(prefix_key, "") + text).ids)
                for name, tok in tokenizers.items()}

    return lengths


def corpus(lengths):
    """Page-local windows preserve source order and use the same boundaries for both encoders."""
    out = []
    for src in source_units():
        raw = src["quote_ko"]
        words = list(re.finditer(r"\S+", raw))
        part, start = 0, 0

        def text_for(a, b):
            return raw[words[a].start():words[b - 1].end()]

        def size(a, b):
            return max(lengths(text_for(a, b), "passage_prefix").values())

        # Binary search for a bounded, tokenizer-validated window and then retain context in its successor.
        while start < len(words):
            lo, hi = start + 1, len(words)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if size(start, mid) <= MAX_TOKENS:
                    lo = mid
                else:
                    hi = mid - 1
            end = lo
            body = text_for(start, end)
            lengths_by_model = lengths(body, "passage_prefix")
            require(max(lengths_by_model.values()) <= MAX_TOKENS, "Overlong source window")
            part += 1
            location = f"p{src['pdf_page']:03}" if "pdf_page" in src else "html"
            out.append({**src, "quote_ko": body, "chunk_id": f"{src['doc_id']}-{location}-{part:02}",
                        "source_word_span": [start + 1, end], "tokens_by_model": lengths_by_model})
            if end == len(words):
                break
            lo, hi = start + 1, end
            while lo < hi:
                mid = (lo + hi) // 2
                if size(mid, end) <= OVERLAP_BUDGET:
                    hi = mid
                else:
                    lo = mid + 1
            start = lo
    return out


def freeze():
    require(not TEST.exists(), f"Already frozen: {TEST}")
    gold, evidence, signed = candidate_inputs()
    configs = models()
    lengths = length_checker(configs)
    passages = corpus(lengths)
    mappings = {}
    for source_id, e in evidence.items():
        needle = normalized(e["quote_ko"])
        matches = [r["chunk_id"] for r in passages
                   if r["doc_id"] == e["doc_id"] and r["pdf_page"] == e["pdf_page"] and needle in normalized(r["quote_ko"])]
        require(matches, f"No window fully preserves {source_id}")
        mappings[source_id] = matches

    queries, rules = [], []
    for g in gold:
        key = g["intent_id"]
        for lang, q in g["queries"].items():
            require(max(lengths(q["question"], "query_prefix").values()) <= MAX_TOKENS, f"Overlong query: {q['qa_id']}")
            queries.append(dict(qa_id=q["qa_id"], intent_id=key, language=lang, split="test", question=q["question"]))
        actual = [k for label in g["required_evidence"] for k in mappings[label]]
        rules.append(dict(intent_id=key, topic=g["topic"], fact_family=g["fact_family"], expected_action=g["expected_action"],
                          required_evidence=actual[:1], alternative_to_single_required=actual[1:],
                          boundary_context=[k for label in g["boundary_evidence"] for k in mappings[label]],
                          signed_evidence_ids=g["required_evidence"] + g["boundary_evidence"]))
        g["split"] = "test"
        g["human_review_status"] = "signed_approved"
    dev_questions = {normalized(q["question"]) for q in io.read_jsonl(dev.GOLD / "queries.jsonl")}
    require(len({q["qa_id"] for q in queries}) == len(queries) == 96, "Unexpected query count")
    require(len({normalized(q["question"]) for q in queries}) == 96 and not
            dev_questions.intersection(normalized(q["question"]) for q in queries), "Duplicate or overlapping query")
    stage = Path(tempfile.mkdtemp(dir=TEST.parent, prefix="_test_freeze_"))
    for name, rows in (("gold.jsonl", gold), ("queries.jsonl", queries), ("evaluation_map.jsonl", rules),
                       ("corpus.jsonl", passages), ("signed_evidence.jsonl", list(evidence.values()))):
        io.write_jsonl(stage / name, rows)
    for name in ("32意图人工核验单.md", "开发与旧题排除清单.md"):
        shutil.copyfile(CANDIDATE / name, stage / name)
    inputs = {k: io.sha_file(path / "manifest.json") for k, path in DEV_E1.items()}
    io.write_json(stage / "manifest.json", {
        "version": TEST.name, "frozen": True, "split": "test", "frozen_at": io.now(), "signed_review": signed,
        "candidate_manifest_sha256": io.sha_file(CANDIDATE / "manifest.json"),
        "dev_gold_manifest_sha256": io.sha_file(dev.GOLD / "manifest.json"), "dev_embedding_manifests": inputs,
        "scope": {"pdf_pages": SCOPE, "html_lines": HTML_LINES},
        "chunking": {"rule": "source-order page-local shared windows; retain physical line breaks; no QA text",
                     "max_tokens_both_models": MAX_TOKENS, "overlap_token_budget": OVERLAP_BUDGET,
                     "mapping": "matching same page windows fully containing the signed evidence span",
                     "token_count_includes_prefix_and_special_tokens": True},
        "config": configs,
        "retrieval": {"metrics_k": [1, 5], "e3_top_k": 5, "e3_retriever": "e5", "score": "normalized dot product",
                      "mrr": "full rank", "tie_break": "source order"},
        "code_sha256": io.sha_file(Path(__file__)), "actions": dict(Counter(x["expected_action"] for x in rules)),
        "n_queries": len(queries), "n_chunks": len(passages),
        "files": {p.name: io.sha_file(p) for p in stage.iterdir()},
    })
    stage.rename(TEST)
    print(f"Frozen {len(queries)} queries and {len(passages)} corpus windows.", flush=True)

def audit_frozen():
    m = io.read_json(TEST / "manifest.json")
    require(m["frozen"] and m["split"] == "test" and m["code_sha256"] == io.sha_file(Path(__file__)), "Freeze or runner changed")
    for file, digest in m["files"].items():
        require(io.sha_file(TEST / file) == digest, f"Frozen file changed: {file}")
    for name, path in DEV_E1.items():
        require(io.sha_file(path / "manifest.json") == m["dev_embedding_manifests"][name], "Embedding reference changed")
    return m


def retrieve(name):
    import importlib.metadata
    import numpy as np

    m = audit_frozen()
    target = WORK / "runs" / f"e1_{name}_test_001"
    require(not target.exists(), f"Already completed: {target}")
    cfg = m["config"][name]
    enc = cfg["embedding"]
    baseline = io.read_json(DEV_E1[name] / "manifest.json")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    if name == "minilm":
        io.verify_hashes(baseline["model_files"])
        model = io.load_model(cfg)
    else:
        from sentence_transformers import SentenceTransformer

        for fname, digest in baseline["model_files"].items():
            require(io.sha_file(e5.SNAPSHOT / fname) == digest, f"E5 snapshot mismatch: {fname}")
        model = SentenceTransformer(str(e5.SNAPSHOT), device=enc["device"], local_files_only=True, trust_remote_code=False)
    require(model.max_seq_length == MAX_TOKENS, "Unexpected model limit")
    ps = io.read_jsonl(TEST / "corpus.jsonl")
    qs = io.read_jsonl(TEST / "queries.jsonl")
    ds = [enc.get("passage_prefix", "") + r["quote_ko"] for r in ps]
    qtext = [enc.get("query_prefix", "") + q["question"] for q in qs]
    docs, doclens = io.encode_checked(model, ds, cfg)
    queries, qlens = io.encode_checked(model, qtext, cfg)
    rule = {x["intent_id"]: x for x in io.read_jsonl(TEST / "evaluation_map.jsonl")}
    labels = [x["chunk_id"] for x in ps]
    rows = []
    for q, length, scores in zip(qs, qlens, queries @ docs.T, strict=True):
        target_ids = set(rule[q["intent_id"]]["required_evidence"] + rule[q["intent_id"]]["alternative_to_single_required"])
        ranks = [{"chunk_id": labels[i], "score": float(scores[i])} for i in np.argsort(-scores, kind="stable")]
        first = next((j for j, r in enumerate(ranks, 1) if r["chunk_id"] in target_ids), None)
        require(not target_ids or first is not None, "Missing Gold in score matrix")
        rows.append({**q, "tokens": length, "first_gold_rank": first, "ranking": ranks})
    stage = Path(tempfile.mkdtemp(dir=target.parent, prefix=target.name + "_staging_"))
    io.write_jsonl(stage / "rankings.jsonl", rows)
    np.save(stage / "evidence.npy", docs)
    np.save(stage / "queries.npy", queries)
    io.write_json(stage / "manifest.json", {
        "completed_at": io.now(), "split": "test", "config": cfg, "retrieval": m["retrieval"],
        "test_manifest_sha256": io.sha_file(TEST / "manifest.json"), "code_sha256": io.sha_file(Path(__file__)),
        "model_files": baseline["model_files"], "evidence_rows_and_tokens": list(zip(labels, doclens, strict=True)),
        "outputs": {p.name: io.sha_file(p) for p in stage.iterdir()},
        "versions": {k: importlib.metadata.version(k) for k in ("numpy", "torch", "transformers", "sentence-transformers")},
    })
    stage.rename(target)
    print(f"{name}: {len(qs)} queries ranked against {len(ps)} windows.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["freeze", "minilm", "e5"])
    args = parser.parse_args()
    if args.step == "freeze":
        freeze()
    else:
        retrieve(args.step)
