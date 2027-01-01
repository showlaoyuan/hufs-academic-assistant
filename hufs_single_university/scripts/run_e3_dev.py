"""Prepare or run the paired HUFS E3 development pilot."""
import argparse
import csv
import json
import os
from pathlib import Path
import tempfile

import run_e2_dev as e2

io = e2.io
RUN = e2.WORK / "runs/e3_e5_top5_qwen37_dev_001"
E1 = e2.WORK / "runs/e5_base_dev_001"
K = 5


def prepare():
    if RUN.exists():
        raise FileExistsError(RUN)
    e2.validate_gold()
    previous = io.read_json(e2.RUN / "manifest.json")
    ranking_manifest = io.read_json(E1 / "manifest.json")
    ranking_file = E1 / "rankings.jsonl"
    registry = e2.WORK / "audit/HUFS来源清单.csv"
    inputs = e2.RUN / "requests.jsonl"
    if (io.sha_file(inputs) != previous["requests_sha256"]
            or io.sha_file(ranking_file) != ranking_manifest["outputs"]["rankings.jsonl"]
            or io.sha_file(registry) != previous["sources_sha256"]
            or previous["gold_manifest_sha256"] != e2.GOLD_HASH
            or ranking_manifest["gold_manifest_sha256"] != e2.GOLD_HASH):
        raise ValueError("Unexpected upstream input")
    evidence = {x["chunk_id"]: x for x in io.read_jsonl(e2.GOLD / "evidence.jsonl")}
    with registry.open(encoding="utf-8-sig") as src:
        titles = {s["source_id"]: s["title"] for s in csv.DictReader(src)}
    requests = []
    for q, rank in zip(io.read_jsonl(inputs), io.read_jsonl(ranking_file), strict=True):
        if any(q[key] != rank[key] for key in ("qa_id", "intent_id", "split", "language")) or q["split"] != "dev":
            raise ValueError("Mismatched development query")
        body = q["body"]
        prompt = json.loads(body["messages"][1]["content"])
        if prompt["question"] != rank["question"]:
            raise ValueError("Mismatched question text")
        ids = [x["chunk_id"] for x in rank["ranking"][:K]]
        if len(set(ids)) != K:
            raise ValueError("Incomplete top-k")
        blocks = []
        for n, key in enumerate(ids, 1):
            e = evidence[key]
            loc = e["locator"].split("，", 1)[0] if e["locator"].startswith("PDF") else e["locator"]
            blocks.append({"source_id": f"S{n}", "title": titles[e["doc_id"]], "filename": e["filename"],
                           "location": loc, "text_ko": e["quote_ko"]})
        prompt["sources"] = blocks
        body["messages"][1]["content"] = json.dumps(prompt, ensure_ascii=False)
        q["evidence_ids"] = ids
        requests.append(q)
    if len(requests) != 30 or len({x["qa_id"] for x in requests}) != 30:
        raise ValueError("Unexpected query count")
    stage = Path(tempfile.mkdtemp(dir=RUN.parent, prefix="prep_e3_"))
    io.write_jsonl(stage / "requests.jsonl", requests)
    io.write_json(stage / "manifest.json", {
        **previous, "prepared_at": io.now(), "phase": "E3", "code_sha256": io.sha_file(Path(__file__)),
        "e2_code_sha256": io.sha_file(Path(e2.__file__)),
        "requests_sha256": io.sha_file(stage / "requests.jsonl"),
        "e2_requests_sha256": previous["requests_sha256"], "e1_run": E1.name,
        "rankings_sha256": io.sha_file(ranking_file), "top_k": K,
        "selection": "E5 has higher dev MRR at tied Success@1/5. Top-5 covers 24/24 positive queries, top-1 covers 12/24.",
    })
    (stage / "responses").mkdir()
    stage.rename(RUN)


def run(batch):
    import httpx
    from dotenv import dotenv_values
    manifest = io.read_json(RUN / "manifest.json")
    if (io.sha_file(RUN / "requests.jsonl") != manifest["requests_sha256"]
            or io.sha_file(Path(__file__)) != manifest["code_sha256"]
            or io.sha_file(Path(e2.__file__)) != manifest["e2_code_sha256"]):
        raise ValueError("Sealed run changed")
    dest = RUN / "responses"
    smoke = set(manifest["smoke"])
    if batch == "remaining" and not all(io.read_json(dest / (k + ".json"))["transport_ok"] for k in smoke):
        raise ValueError("Smoke incomplete")
    key = os.getenv("DASHSCOPE_API_KEY") or dotenv_values(e2.WORK.parent / ".env").get("DASHSCOPE_API_KEY")
    if not key:
        raise ValueError("DashScope credential missing")
    with httpx.Client(timeout=90, follow_redirects=False) as client:
        for q in io.read_jsonl(RUN / "requests.jsonl"):
            idx = q["qa_id"]
            if (idx in smoke) != (batch == "smoke"):
                continue
            target = dest / (idx + ".json")
            if target.exists():
                if io.read_json(target)["transport_ok"]:
                    continue
                raise ValueError(f"Inspect prior failure: {idx}")
            started = io.now()
            with (dest / (idx + ".started")).open("x") as fp:
                fp.write(started)
            result = {"qa_id": idx, "started_at": started, "transport_ok": False}
            try:
                resp = client.post(e2.ENDPOINT + "/chat/completions", headers={"Authorization": "Bearer " + key},
                                   json=q["body"])
                result.update(status_code=resp.status_code, raw_response=resp.text)
                resp.raise_for_status()
                raw = resp.json()
                content = raw["choices"][0]["message"]["content"]
                result["transport_ok"] = raw.get("model") == e2.MODEL and isinstance(content, str) and bool(content.strip())
            except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
                result["error_type"] = type(exc).__name__
            result["ended_at"] = io.now()
            io.write_json(target, result)
            print(idx, result["transport_ok"], flush=True)
            if not result["transport_ok"]:
                raise RuntimeError(f"Stopped at {idx}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["prepare", "smoke", "remaining"])
    step = parser.parse_args().step
    if step == "prepare":
        prepare()
    else:
        run(step)
