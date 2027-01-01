#!/usr/bin/env python3
"""Recompute headline thesis metrics from sanitized per-item score exports.

This is statistical verification of signed annotations. It does not rerun the
frozen retrieval/generation experiments and contains no school source text.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "research" / "results_public"


def read_csv(name: str) -> list[dict]:
    with (DATA / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def retrieval(name: str) -> dict:
    rows = [r for r in read_csv(name) if r["expected_behavior"] == "answer"]
    ranks = [int(r["first_designated_evidence_rank"]) for r in rows]
    return {
        "n": len(rows),
        "success_at_1": [sum(rank == 1 for rank in ranks), len(rows)],
        "success_at_5": [sum(rank <= 5 for rank in ranks), len(rows)],
        "mrr": round(sum(1 / rank for rank in ranks) / len(rows), 4),
    }


def main() -> None:
    scores = read_csv("e2_e3_per_item_scores.csv")
    result = {"scope": "sanitized signed per-item scores; not a rerun of frozen experiments", "E1": {}, "generation": {}}
    result["E1"]["MiniLM"] = retrieval("e1_minilm_per_item_ranks.csv")
    result["E1"]["E5"] = retrieval("e1_e5_per_item_ranks.csv")
    for stage in ("E2", "E3"):
        rows = [r for r in scores if r["stage"] == stage]
        answerable = [r for r in rows if r["expected_behavior"] == "answer"]
        result["generation"][stage] = {
            "strict_correctness": [sum(r["strict_correct"] == "1" for r in answerable), len(answerable)],
            "correct_abstention": [sum(r["behavior_correct"] == "1" for r in rows if r["expected_behavior"] == "abstain"), 6],
            "correct_clarification": [sum(r["behavior_correct"] == "1" for r in rows if r["expected_behavior"] == "clarify"), 6],
        }
    aggregate = json.loads((DATA / "e2_e3_aggregate_counts.json").read_text(encoding="utf-8"))
    for stage in ("E2", "E3"):
        summary = aggregate["summary"][stage]["all"]
        result["generation"][stage].update(
            {
                "necessary_fact_coverage": summary["necessary_fact_coverage"],
                "fact_precision": summary["fact_precision"],
                "citation_coverage": aggregate["citations"][stage]["reported_citation_coverage"],
                "false_refusal": summary["false_refusal"],
            }
        )
    expected = {
        "MiniLM_success_at_5": [21, 84],
        "E5_success_at_5": [62, 84],
        "E2_strict": [74, 84],
        "E3_strict": [51, 84],
    }
    actual = {
        "MiniLM_success_at_5": result["E1"]["MiniLM"]["success_at_5"],
        "E5_success_at_5": result["E1"]["E5"]["success_at_5"],
        "E2_strict": result["generation"]["E2"]["strict_correctness"],
        "E3_strict": result["generation"]["E3"]["strict_correctness"],
    }
    result["headline_check"] = {"expected": expected, "actual": actual, "passed": actual == expected}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if actual != expected:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
