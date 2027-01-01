"""Prepare and execute the formal HUFS E2/E3 paired requests."""
import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import tempfile

import run_e1_test as test

io = test.io
WORK = test.WORK
RUN = WORK / "runs/formal_e2_e3_test_001"
E1_RUN = WORK / "runs/e1_e5_test_001"
SMOKE = ("TA01-zh", "TB01-ko", "TD21-en", "TB08-zh", "TD28-en")
PHASES = ("e2", "e3")
CONFIG_FIELDS = ("model", "endpoint", "temperature", "max_tokens", "thinking", "automatic_retries", "prompt_sha256")


def prepare():
    test.require(not RUN.exists(), f"Run already exists: {RUN}")
    frozen = test.audit_frozen()
    gold_hash = io.sha_file(test.TEST / "manifest.json")
    require = test.require
    require(frozen["retrieval"]["e3_retriever"] == "e5" and frozen["retrieval"]["e3_top_k"] == 5,
            "Unexpected frozen retriever")
    rank_path = E1_RUN / "rankings.jsonl"
    rank_manifest = io.read_json(E1_RUN / "manifest.json")
    require(rank_manifest["test_manifest_sha256"] == gold_hash
            and rank_manifest["outputs"]["rankings.jsonl"] == io.sha_file(rank_path),
            "E1 rankings do not belong to the frozen test")
    dev = test.dev
    dev_man = io.read_json(dev.RUN / "manifest.json")
    dev_requests = dev.RUN / "requests.jsonl"
    dev_e3 = WORK / "runs/e3_e5_top5_qwen37_dev_001"
    dev_e3_man = io.read_json(dev_e3 / "manifest.json")
    require(all(dev_man[k] == dev_e3_man[k] for k in CONFIG_FIELDS), "E2/E3 development settings differ")
    require(io.sha_file(dev_requests) == dev_man["requests_sha256"]
            and io.sha_file(dev_e3 / "requests.jsonl") == dev_e3_man["requests_sha256"],
            "Development request file changed")
    template = io.read_jsonl(dev_requests)[0]["body"]
    config = {k: v for k, v in template.items() if k != "messages"}
    require(config["model"] == dev.MODEL and dev_man["endpoint"] == dev.ENDPOINT
            and io.sha_text(template["messages"][0]["content"]) == dev_man["prompt_sha256"],
            "Unexpected generation model, endpoint, or prompt")
    system = template["messages"][0]
    corpus = {r["chunk_id"]: r for r in io.read_jsonl(test.TEST / "corpus.jsonl")}
    signed = {r["evidence_id"]: r for r in io.read_jsonl(test.TEST / "signed_evidence.jsonl")}
    rules = {r["intent_id"]: r for r in io.read_jsonl(test.TEST / "evaluation_map.jsonl")}
    queries = io.read_jsonl(test.TEST / "queries.jsonl")
    ranks = {r["qa_id"]: r for r in io.read_jsonl(rank_path)}
    require(len(queries) == len(ranks) == 96 and set(SMOKE) <= ranks.keys(), "Unexpected test queries")
    inputs = {phase: [] for phase in PHASES}
    for q in queries:
        key = q["qa_id"]
        ranked = ranks[key]
        require(q["split"] == "test" and all(ranked[k] == v for k, v in q.items()), f"E1 query mismatch: {key}")
        oracle_ids = rules[q["intent_id"]]["signed_evidence_ids"]
        retrieved_ids = [r["chunk_id"] for r in ranked["ranking"][:5]]
        require(len(oracle_ids) == 1 and len(set(retrieved_ids)) == 5, f"Unexpected evidence count: {key}")
        for phase, ids, lookup in (("e2", oracle_ids, signed), ("e3", retrieved_ids, corpus)):
            blocks = [display_block(i, lookup[eid]) for i, eid in enumerate(ids, 1)]
            payload = {"question": q["question"], "sources": blocks}
            body = {**config, "messages": [system, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]}
            inputs[phase].append({**q, "evidence_ids": ids, "body": body})

    stage = Path(tempfile.mkdtemp(dir=RUN.parent, prefix="prep_formal_pair_"))
    for phase in PHASES:
        directory = stage / phase
        directory.mkdir()
        (directory / "responses").mkdir()
        io.write_jsonl(directory / "requests.jsonl", inputs[phase])
    io.write_json(stage / "manifest.json", {
        "prepared_at": io.now(), "split": "test", "test_manifest_sha256": gold_hash,
        "e1_rankings_sha256": io.sha_file(rank_path),
        **{k: dev_man[k] for k in CONFIG_FIELDS}, "decode_payload": config,
        "no_search_tools": True, "seed": dev_man["seed"], "cache": dev_man["cache"],
        "software": {k: importlib.metadata.version(k) for k in ("httpx", "python-dotenv")},
        "smoke": SMOKE, "per_phase_queries": 96, "total_queries": 192,
        "e2_context": "signed source excerpts, including designated boundary evidence",
        "e3_context": "five saved E5 corpus windows in rank order",
        "requests_sha256": {phase: io.sha_file(stage / phase / "requests.jsonl") for phase in PHASES},
        "code_sha256": io.sha_file(Path(__file__)),
    })
    stage.rename(RUN)
    print(f"Prepared two phases with {len(queries)} independently sealed requests per phase.", flush=True)


def display_block(index, e):
    location = e.get("locator")
    if location is None:
        location = f"PDF {e['pdf_page']} / 印刷 {e['printed_page']}"
    filename = e.get("filename") or Path(e["source_path"]).name
    return {"source_id": f"S{index}", "title": e["title"], "filename": filename,
            "location": location, "text_ko": e["quote_ko"]}


def request_batch(phase, batch):
    from concurrent.futures import ThreadPoolExecutor
    import httpx
    from dotenv import dotenv_values

    require = test.require
    m = io.read_json(RUN / "manifest.json")
    require(io.sha_file(Path(__file__)) == m["code_sha256"] and m["endpoint"] == test.dev.ENDPOINT
            and m["model"] == test.dev.MODEL, "Sealed runner or endpoint changed")
    for part in PHASES:
        require(io.sha_file(RUN / part / "requests.jsonl") == m["requests_sha256"][part], "Request digest changed")
    require(io.sha_file(test.TEST / "manifest.json") == m["test_manifest_sha256"], "Test freeze changed")
    directory = RUN / phase
    response_dir = directory / "responses"
    smoke = set(m["smoke"])
    if batch == "remaining":
        require(all(io.read_json(response_dir / (k + ".json"))["transport_ok"] for k in smoke), "Smoke incomplete")
    key = (os.getenv("DASHSCOPE_API_KEY") or dotenv_values(WORK.parent / ".env").get("DASHSCOPE_API_KEY"))
    require(bool(key), "DashScope credential unavailable")
    requests = [row for row in io.read_jsonl(directory / "requests.jsonl")
                if (row["qa_id"] in smoke) == (batch == "smoke")]

    def submit_one(row):
        qa = row["qa_id"]
        dst = response_dir / (qa + ".json")
        if dst.exists():
            require(io.read_json(dst)["transport_ok"], f"Inspect prior transport failure: {qa}")
            return
        started_at = io.now()
        with (response_dir / (qa + ".started")).open("x", encoding="utf8") as mark:
            mark.write(started_at + "\n")
        record = dict(qa_id=qa, started_at=started_at, transport_ok=False)
        try:
            response = client.post(m["endpoint"] + "/chat/completions",
                                   headers={"Authorization": f"Bearer {key}"}, json=row["body"])
            record.update(status_code=response.status_code, raw_response=response.text)
            response.raise_for_status()
            raw = response.json()
            content = raw["choices"][0]["message"]["content"]
            record["transport_ok"] = raw.get("model") == m["model"] and bool(isinstance(content, str) and content.strip())
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            record["error_type"] = type(exc).__name__
        record["ended_at"] = io.now()
        io.write_json(dst, record)
        print(phase, qa, record["transport_ok"], flush=True)
        require(record["transport_ok"], f"Stopped at {phase}/{qa}; inspect original response")

    workers = 1 if batch == "smoke" else m["remaining_workers_per_phase"]
    with httpx.Client(timeout=90, follow_redirects=False) as client:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for offset in range(0, len(requests), workers):
                # Stop after the current group if a transport or service error occurs.
                list(pool.map(submit_one, requests[offset:offset + workers]))



if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="step", required=True)
    subs.add_parser("prepare")
    sub = subs.add_parser("run")
    sub.add_argument("phase", choices=PHASES)
    sub.add_argument("batch", choices=("smoke", "remaining"))
    args = parser.parse_args()
    if args.step == "prepare":
        prepare()
    else:
        request_batch(args.phase, args.batch)
