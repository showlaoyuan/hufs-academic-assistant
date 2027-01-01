# Evaluation Protocol

## Formal thesis evaluation

- **E1 retrieval:** designated-evidence Success@1, Success@5, and MRR on 84 answerable questions.
- **E2 verified-evidence generation:** strict correctness, necessary-fact coverage, fact precision, citation coverage, clarification, abstention, and false refusal.
- **E3 end-to-end generation:** the same generation metrics using E5 Top-5 retrieved evidence.

Recompute headline values from sanitized signed exports:

```bash
python reproduce_formal_metrics.py
```

This verifies arithmetic from signed per-item records. It does not rerun embedding or generation models.

## Synthetic demo evaluation

```bash
.venv/bin/python evaluate_demo.py
```

The demo evaluator reports retrieval Success@1/@5, citation-binding validity, and clarification/abstention/answer behavior on 60 synthetic questions. It does not call a paid API. `--encoder hashing` exists only as a lightweight CI smoke test and must not be reported as an E5 result.
