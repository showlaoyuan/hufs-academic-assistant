# Public Release and Reproducibility Report

Prepared in January 2027. This report describes the public packaging upgrade; it does not alter the December 2026 thesis, frozen assets, or formal experiment results.

## Added

- Isolated Demo Mode with 30 fictional Korean evidence blocks and 60 Chinese/Korean/English evaluation questions.
- `setup.sh`, `start-demo.sh`, `build_demo_index.py`, and `evaluate_demo.py`.
- Pinned `intfloat/multilingual-e5-base` revision downloaded as the official ONNX export; mean pooling, normalization, query/passage prefixes, and the 512-token limit match the research configuration.
- No-key local retrieval, evidence display, clarification, abstention, and evaluation.
- Optional user-supplied DashScope key for generated synthetic-demo answers.
- Sanitized formal per-item ranks/scores and `reproduce_formal_metrics.py`.
- English, Chinese, and Korean READMEs plus architecture, dataset, evaluation, reproducibility, troubleshooting, and citation documents.
- GitHub Actions for Python 3.11/3.12, public tests, Demo tests, formal metric recomputation, evaluation-pipeline smoke test, and JavaScript syntax checks.

## Removed from the public candidate

- Resume draft
- Internal upload checklist
- Private materials map and evidence timeline
- School-chatbot comparison material

The original archive remains separate. Research frontend, frozen adapter, research engine, experiment scripts, formal Prompt, configuration, screenshots, redacted thesis, and captioned demo video were reused without modification in this upgrade.

## Clean-environment acceptance

A fresh copy without `.venv`, model cache, index, private corpus, or API key was tested with:

```bash
bash setup.sh
.venv/bin/python evaluate_demo.py
bash start-demo.sh --port 18869
```

Observed results:

- Setup downloaded the pinned E5 ONNX snapshot and built a 30 × 768 demo index.
- Public evidence tests: 5 passed.
- Demo Mode tests: 8 passed.
- Synthetic E5 evaluation: Success@1 38/45, Success@5 45/45, citation-binding validity 45/45.
- Synthetic behavior: answer 45/45, clarification 9/9, abstention 6/6.
- Health API reported `mode: demo`, `synthetic: true`, and no configured credential.
- A Chinese graduation-credit question returned `retrieval_only`, five synthetic candidates, and the expected graduation evidence first.
- Formal metric recomputation passed: MiniLM Success@5 21/84, E5 Success@5 62/84, E2 strict correctness 74/84, E3 strict correctness 51/84.

These synthetic demo metrics are software acceptance results, not thesis findings.

## Privacy and integrity checks

- No API key, private email, phone number, student ID, local user path, resume draft, internal checklist, or school-chatbot comparison was found in the public candidate text scan.
- The redacted thesis PDF and captioned demo video were retained from the previously checked archive.
- Formal public exports contain IDs, ranks, signed scores, aggregate counts, and hashes only; they contain no questions, answers, evidence text, or annotator notes.
- Demo records are explicitly marked synthetic and displayed with a fictional-data banner.
- Research Mode still fails closed when frozen assets are absent; demo data is never substituted for thesis data.

## Known limitations

- Third parties cannot rerun the original E1/E2/E3 model experiments without the author-retained frozen corpus, raw Gold data, sealed assets, and generation credentials.
- Generated Demo answers were not tested with a paid API in this acceptance run.
- The captioned video is not a live screen recording.
- GitHub upload has not yet been performed.
