"""Prepare and run the HUFS E2 development pilot using a sealed request set."""
import argparse
import csv
import json
import os
from pathlib import Path
import sys
import tempfile

WORK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORK.parent / "scripts"))
import undergraduate_formal_common as io

GOLD = WORK / "data/gold/dev10_frozen_v2"
GOLD_HASH = "3de3a46d3cb950a7b90d02c66946d5f31fb5ee2cf495b5111035b98108325527"
RUN = WORK / "runs/e2_qwen37_dev_001"
ENDPOINT = "https://dashscope.aliyuncs.com/compatible-mode/v1"
MODEL = "qwen3.7-plus-2026-05-26"
SMOKE = ["D01-zh", "D02-ko", "D06-en", "D09-zh", "D10-en"]
SYSTEM = """You answer HUFS student academic-administration questions. Write the answer in the language of the question. Use only the supplied official material. Preserve the applicable population, conditions, exceptions, dates, numbers and negation. If essential details about the student or situation are missing, ask a targeted follow-up in that language. If the material cannot establish the answer, explain the evidence limit in that language. Cite the material for each verifiable claim, including any statement about the scope of a source. Copy short Korean evidence excerpts verbatim. A citation must give the supplied filename and location. Do not invent citations. Return a JSON object with answer (string) and citations (array). Each citation has source_id, quote_ko, filename and location (strings). Use an empty array when no source supports a claim."""


def validate_gold():
    if io.sha_file(GOLD / "manifest.json") != GOLD_HASH:
        raise ValueError("Unexpected Gold version")
    for name, digest in io.read_json(GOLD / "manifest.json")["files"].items():
        if io.sha_file(GOLD / name) != digest:
            raise ValueError(f"Gold input changed: {name}")


def prepare():
    if RUN.exists():
        raise FileExistsError(RUN)
    validate_gold()
    registry = WORK / "audit/HUFS来源清单.csv"
    with registry.open(encoding="utf-8-sig") as src:
        sources = {r["source_id"]: r for r in csv.DictReader(src)}
    evidence = {r["chunk_id"]: r for r in io.read_jsonl(GOLD / "evidence.jsonl")}
    rules = {r["intent_id"]: r for r in io.read_jsonl(GOLD / "evaluation_map.jsonl")}
    queries = io.read_jsonl(GOLD / "queries.jsonl")
    requests = []
    for q in queries:
        rule = rules[q["intent_id"]]
        chunk_ids = rule["required_evidence"] or rule["boundary_context"]
        blocks = []
        for index, chunk_id in enumerate(chunk_ids, 1):
            e = evidence[chunk_id]
            src = sources[e["doc_id"]]
            if src["sha256"] != e["source_sha256"] or io.sha_file(WORK.parent / e["source_path"]) != src["sha256"]:
                raise ValueError("Source mismatch")
            # Only document coordinates go to the provider, not annotator notes after PDF page numbers.
            locator = e["locator"]
            if locator.startswith("PDF"):
                locator = locator.split("，", 1)[0]
            blocks.append({"source_id": f"S{index}", "title": src["title"], "filename": e["filename"],
                           "location": locator, "text_ko": e["quote_ko"]})
        message = json.dumps({"question": q["question"], "sources": blocks}, ensure_ascii=False)
        body = {"model": MODEL, "temperature": 0, "max_tokens": 800, "enable_thinking": False,
                "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": message}],
                "response_format": {"type": "json_object"}}
        requests.append({"qa_id": q["qa_id"], "intent_id": q["intent_id"], "language": q["language"],
                         "evidence_ids": chunk_ids, "split": q["split"], "body": body})
    expected = {f"D{i:02}-{language}" for i in range(1,11) for language in ("zh","ko","en")}
    if len(requests) != 30 or {r["qa_id"] for r in requests} != expected or any(r["split"] != "dev" for r in requests):
        raise ValueError("Unexpected development split")
    stage = Path(tempfile.mkdtemp(dir=RUN.parent, prefix="prep_e2_"))
    io.write_jsonl(stage / "requests.jsonl", requests)
    io.write_json(stage / "manifest.json", {"prepared_at": io.now(), "phase": "E2", "split": "dev",
        "gold_manifest_sha256": GOLD_HASH, "requests_sha256": io.sha_file(stage / "requests.jsonl"),
        "sources_sha256": io.sha_file(registry), "prompt_sha256": io.sha_text(SYSTEM),
        "code_sha256": io.sha_file(Path(__file__)), "endpoint": ENDPOINT, "model": MODEL,
        "model_source": "https://help.aliyun.com/zh/model-studio/qwen3-7-plus",
        "temperature": 0, "max_tokens": 800, "thinking": False, "automatic_retries": 0,
        "seed": None, "cache": "no client response cache", "smoke": SMOKE, "query_count": 30})
    (stage / "responses").mkdir()
    stage.rename(RUN)


def run(batch):
    import httpx
    from dotenv import dotenv_values
    validate_gold()
    manifest = io.read_json(RUN / "manifest.json")
    if manifest["requests_sha256"] != io.sha_file(RUN / "requests.jsonl") or manifest["code_sha256"] != io.sha_file(Path(__file__)):
        raise ValueError("Prepared run changed")
    items = {r["qa_id"]: r for r in io.read_jsonl(RUN / "requests.jsonl")}
    dest = RUN / "responses"
    if batch == "remaining":
        for idx in SMOKE:
            if not io.read_json(dest / (idx + ".json"))["transport_ok"]:
                raise ValueError("Smoke batch incomplete")
    ids = SMOKE if batch == "smoke" else [idx for idx in items if idx not in SMOKE]
    key = os.getenv("DASHSCOPE_API_KEY") or dotenv_values(WORK.parent / ".env").get("DASHSCOPE_API_KEY")
    if not key:
        raise ValueError("DashScope credential missing")
    with httpx.Client(timeout=90, follow_redirects=False) as client:
        for idx in ids:
            final = dest / (idx + ".json")
            if final.exists():
                if io.read_json(final)["transport_ok"]:
                    continue
                raise RuntimeError(f"Previously failed: {idx}. Inspect saved result.")
            # Exclusive per-query marker prevents ambiguous duplicate calls after interruption.
            marker = dest / (idx + ".started")
            with marker.open("x", encoding="utf-8") as out:
                out.write(io.now())
            result = {"qa_id": idx, "started_at": marker.read_text("utf-8"), "transport_ok": False}
            try:
                resp = client.post(ENDPOINT + "/chat/completions", headers={"Authorization": "Bearer " + key},
                                   json=items[idx]["body"])
                result.update(status_code=resp.status_code, raw_response=resp.text)
                resp.raise_for_status()
                raw = resp.json()
                content = raw["choices"][0]["message"]["content"]
                result["transport_ok"] = raw.get("model") == MODEL and isinstance(content, str) and bool(content.strip())
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
                result["error_type"] = type(exc).__name__
            result["ended_at"] = io.now()
            io.write_json(final, result)
            print(idx, result["transport_ok"], result.get("status_code"), flush=True)
            if not result["transport_ok"]:
                raise RuntimeError(f"Stopped at {idx}; inspect saved result.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["prepare", "smoke", "remaining"])
    step = parser.parse_args().step
    if step == "prepare":
        prepare()
    else:
        run(step)
