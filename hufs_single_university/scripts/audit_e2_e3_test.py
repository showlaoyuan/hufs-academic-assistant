"""Validate formal generation outputs and prepare the paired researcher scoring sheet."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re

import run_e2_e3_test as job

IO = job.io
TEST = job.test.TEST
RESULTS = job.WORK / "results/formal_e2_e3_test_001"


def markdown_quote(value):
    return "\n".join("> " + s for s in value.splitlines())


def text_key(value):
    return re.sub(r"\s+", "", value)


def quote_checks(quote, sources):
    s = sources.get(quote["source_id"], {})
    excerpt = quote["quote_ko"].strip()
    literal = bool(s) and excerpt in s["text_ko"]
    return {"source_id_match": bool(s), "filename_match": quote["filename"] == s.get("filename"),
            "location_match": quote["location"] == s.get("location"), "literal_match": literal,
            "whitespace_match": bool(s) and text_key(excerpt) in text_key(s["text_ko"])}


def inspect(req, phase, manifest):
    key = req["qa_id"]
    path = job.RUN / phase / "responses" / (key + ".json")
    row = IO.read_json(path)
    job.test.require(row["qa_id"] == key and row["transport_ok"] and row["status_code"] == 200, f"{phase}: {key}")
    raw = json.loads(row["raw_response"])
    job.test.require(raw["model"] == manifest["model"], "Unexpected response model")
    reply = raw["choices"][0]
    content = reply["message"]["content"]
    try:
        body = json.loads(content)
    except json.JSONDecodeError:
        body = {}
    citations = body.get("citations") if isinstance(body, dict) else None
    answer = body.get("answer") if isinstance(body, dict) else None
    schema_ok = isinstance(answer, str) and bool(answer.strip()) and isinstance(citations, list) and all(
        isinstance(c, dict) and all(isinstance(c.get(k), str) and c[k].strip() for k in ("quote_ko", "filename", "location", "source_id"))
        for c in citations)
    context = json.loads(req["body"]["messages"][1]["content"])
    sources = {s["source_id"]: s for s in context["sources"]}
    finish = reply.get("finish_reason")
    cutoff = finish == "length"
    final_ok = schema_ok and finish == "stop"
    if not isinstance(answer, str):
        start = re.match(r'\s*\{\s*"answer"\s*:\s*', content)
        if start:
            try:
                visible = json.JSONDecoder().raw_decode(content, start.end())[0]
                answer = visible if isinstance(visible, str) else None
            except json.JSONDecodeError:
                pass
    notes = []
    if isinstance(citations, list) and not schema_ok:
        notes.append("引用数组不符合预设结构。")
    if cutoff:
        notes.append("输出达到长度上限。")
    if not final_ok:
        notes.append("引用指标须按原始返回核验完整性；无完整分母时填 NA。")
    citations = citations if schema_ok else []
    return {"qa_id": key, "phase": phase, "language": req["language"], "intent_id": req["intent_id"],
            "request_id": raw["id"], "response_sha256": IO.sha_file(path), "finish_reason": finish,
            "schema_ok": schema_ok, "complete": final_ok, "cutoff": cutoff, "usage": raw.get("usage", {}),
            "answer": answer or content, "citations": citations, "citation_checks": [quote_checks(c, sources) for c in citations],
            "notes": notes}


def collect():
    manifest = IO.read_json(job.RUN / "manifest.json")
    job.test.require(IO.sha_file(TEST / "manifest.json") == manifest["test_manifest_sha256"], "Frozen test mismatch")
    result = {}
    for phase in job.PHASES:
        r = job.RUN / phase / "requests.jsonl"
        job.test.require(IO.sha_file(r) == manifest["requests_sha256"][phase], "Request changed")
        reqs = IO.read_jsonl(r)
        result[phase] = {item["qa_id"]: (item, inspect(item, phase, manifest)) for item in reqs}
        job.test.require(len(result[phase]) == len(reqs) == 96, "Incomplete result set")
        responses = job.RUN / phase / "responses"
        job.test.require(len(list(responses.glob("*.json"))) == len(list(responses.glob("*.started"))) == 96,
                         "Unexpected response or attempt file")
    ids = [row["request_id"] for phase in result.values() for _, row in phase.values()]
    job.test.require(len(set(ids)) == len(ids) == 192, "Non-unique response IDs")
    job.test.require(result["e2"].keys() == result["e3"].keys(), "Unpaired responses")
    return manifest, result


def stats(items):
    rows = list(items)
    checks = [check for r in rows for check in r["citation_checks"]]
    counts = Counter()
    for r in rows:
        for k in ("prompt_tokens","completion_tokens","total_tokens"):
            counts[k] += r["usage"].get(k, 0)
    return dict(responses=len(rows), complete=sum(r["complete"] for r in rows), length_cutoff=sum(r["cutoff"] for r in rows),
                citations=len(checks), metadata_matches=sum(c["source_id_match"] and c["filename_match"] and c["location_match"] for c in checks),
                exact_quotes=sum(c["literal_match"] for c in checks), **counts)


def form_report(result):
    gold = {r["intent_id"]: r for r in IO.read_jsonl(TEST / "gold.jsonl")}
    e2_e3 = [x for x in csv.DictReader((job.WORK / "results/e1_test_paired_001/逐题配对.csv").open(encoding="utf-8-sig"))]
    e1 = {r["qa_id"]: r for r in e2_e3}
    contexts = {}
    form = ["# HUFS 正式 E2/E3 配对评分单",
            "逐题核对同语参考答案、模型回答与实际韩文证据。一个事实只有在对应条件和适用对象满足时才计为正确。引文同时核对原句、文件、位置和对陈述的支持。按行填写事实分子分母、1 / 0 / NA 与理由。输出截断仍保留；可核对正文时照常评事实和实际行为。引用分母不可确定时记 NA。每个语言版本末尾留出签字。"]
    for intent, g in gold.items():
        action = g["expected_action"]
        form += [f"## {intent} · {g['topic']} · {action}",
                 "必要要点或边界行为\n\n" + "\n".join("- " + x for x in g["answer_points"])]
        for lang, q in g["queries"].items():
            key = q["qa_id"]
            form += [f"### {key}", "提问　" + q["question"], "参考回答　" + q["reference_answer"],
                     "E3 正向证据首个完整匹配排名　" + (e1[key]["e5_rank"] or "NA（边界题）")]
            for phase in job.PHASES:
                req, response = result[phase][key]
                payload = json.loads(req["body"]["messages"][1]["content"])
                ids = req["evidence_ids"]
                blocks = payload["sources"]
                for eid, ctx in zip(ids, blocks, strict=True):
                    contexts.setdefault(eid, ctx)
                form += [f"**{phase.upper()}**　输出结束原因 {response['finish_reason']}　结构{'完整' if response['complete'] else '不完整'}",
                         "实际证据　" + "　".join(f"S{i}=[{eid}](#source-{eid.lower()})" for i, eid in enumerate(ids, 1)),
                         markdown_quote(response["answer"])]
                for n, (cite, check) in enumerate(zip(response["citations"], response["citation_checks"], strict=True), 1):
                    matched = check["source_id_match"] and check["filename_match"] and check["location_match"]
                    form += [f"引文 {n}　{cite['source_id']}　{cite['filename']}　{cite['location']}　定位{'匹配' if matched else '需核对'} · 韩文{'连续匹配' if check['literal_match'] else '未连续匹配'}",
                             markdown_quote(cite["quote_ko"]), "引文支持的陈述及裁决　____"]
                for note in response["notes"]:form.append(note)
                form += [f"[原始 API 返回](../../runs/{job.RUN.name}/{phase}/responses/{key}.json)",
                         "正确且有依据的事实数 / 所答事实数　____ / ____",
                         "必要事实覆盖　____ / " + (str(len(g["answer_points"])) if action == "answer" else "NA（边界行为单列）"),
                         "整题严格正确　____　适用对象　____　资格条件　____　例外　____　回答语言　____",
                         "支持且定位正确的引用数 / 给出的引用数　____ / ____　　正确引用覆盖的必要陈述　____ / ____",
                         "实际行为　____　行为是否正确　____　应答题是否误拒　____",
                         "错误来源、依据及 NA 原因　____"]
            form.append("核验人及日期")
    form.append("## 实际提供的韩文证据")
    for eid, block in sorted(contexts.items()):
        form += [f'<a id="source-{eid.lower()}"></a>\n\n### {eid}',
                 block["title"] + "　" + block["filename"] + "　" + block["location"], markdown_quote(block["text_ko"])]
    return "\n\n".join(form)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-only", action="store_true")
    args = parser.parse_args()
    if args.smoke_only:
        manifest = IO.read_json(job.RUN / "manifest.json")
        for phase in job.PHASES:
            for q in IO.read_jsonl(job.RUN / phase / "requests.jsonl"):
                if q["qa_id"] in manifest["smoke"]:
                    response = inspect(q, phase, manifest)
                    print(phase, q["qa_id"], response["finish_reason"], response["schema_ok"])
        return
    manifest, result = collect()
    summary = {phase: {key: stats(row for _, row in items.values() if key == "all" or row["language"] == key)
                       for key in ("all", "zh", "ko", "en")}
               for phase, items in result.items()}
    RESULTS.mkdir(exist_ok=False)
    IO.write_json(RESULTS / "技术核查汇总.json", summary)
    IO.write_jsonl(RESULTS / "逐题技术核查.jsonl", [
        {k: v for k, v in row.items() if k not in ("answer", "citations")}
        for items in result.values() for _, row in items.values()])
    with (RESULTS / "96条正式配对评分单.md").open("x", encoding="utf-8", newline="\n") as f:
        f.write(form_report(result) + "\n")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
