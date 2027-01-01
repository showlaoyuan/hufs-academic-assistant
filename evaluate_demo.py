#!/usr/bin/env python3
"""Evaluate synthetic Demo Mode retrieval and behavior without a paid API."""
from __future__ import annotations

import argparse
import json
from collections import Counter

from demo.engine import EVALUATION_PATH, DemoEngine, E5Encoder, HashingEncoder, read_jsonl
from hufs_single_university.app.engine import HufsQaEngine


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--encoder", choices=("e5", "hashing"), default="e5", help="hashing is a CI smoke test, not an E5 metric")
    parser.add_argument("--threshold", type=float, default=None)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    encoder = E5Encoder() if args.encoder == "e5" else HashingEncoder()
    engine = DemoEngine(encoder)
    if args.threshold is not None:
        engine.threshold = args.threshold
    elif args.encoder == "hashing":
        engine.threshold = 0.08
    engine.build_matrix()
    rows = read_jsonl(EVALUATION_PATH)
    answerable = [r for r in rows if r["expected_behavior"] == "answer"]
    success1 = success5 = citation_valid = 0
    behavior_counts = Counter()
    behavior_correct = Counter()
    details = []
    for row in rows:
        blocks = engine.retrieve(row["question"])
        predicted = engine.decide_behavior(row["question"], blocks)
        expected = row["expected_behavior"]
        behavior_counts[expected] += 1
        behavior_correct[expected] += int(predicted == expected or (expected == "abstain" and predicted == "insufficient_evidence"))
        gold = set(row["gold_chunk_ids"])
        rank = next((b.rank for b in blocks if b.chunk_id in gold), None)
        if expected == "answer":
            success1 += int(rank == 1)
            success5 += int(rank is not None)
            if rank is not None:
                block = blocks[rank - 1]
                bound = HufsQaEngine.bind_citations(
                    [{"source_id": block.source_id, "quote_ko": block.text_ko.split(".")[0] + ".", "filename": "invented.pdf", "location": "invented"}],
                    blocks,
                )
                citation_valid += int(len(bound) == 1 and bound[0]["filename"] == block.filename)
        details.append({"qa_id": row["qa_id"], "expected": expected, "predicted": predicted, "gold_rank": rank, "top_score": round(blocks[0].score, 6)})
    result = {
        "mode": "demo",
        "synthetic": True,
        "encoder": engine.encoder_name,
        "threshold": engine.threshold,
        "questions": len(rows),
        "answerable": len(answerable),
        "retrieval_success_at_1": [success1, len(answerable)],
        "retrieval_success_at_5": [success5, len(answerable)],
        "citation_binding_valid": [citation_valid, len(answerable)],
        "behavior_accuracy": {k: [behavior_correct[k], behavior_counts[k]] for k in sorted(behavior_counts)},
        "details": details,
    }
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
