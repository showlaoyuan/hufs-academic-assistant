# HUFS Academic Assistant

[English](README.md) · [中文](README.zh-CN.md) · [한국어](README.ko.md)

**Multilingual Evidence Retrieval for Academic Administration at Hankuk University of Foreign Studies**

An undergraduate thesis project for Chinese, Korean, and English academic-administration questions. The research system retrieves Korean official evidence, generates answers with numbered citations, exposes the original passage and page location, and refuses to confirm an answer when evidence is insufficient.

> **HUFS Academic Assistant | Multilingual Evidence-Grounded RAG System**  
> Independently designed a Chinese, Korean, and English academic-administration QA system for international students, with 32 question intents and 496 paired evaluation cases. It implements official-document retrieval, numbered evidence citations, dual PDF/print-page localization, and insufficient-evidence refusal. Completed in December 2026, its core direction—multilingual QA, original-source evidence display, and insufficient-evidence prompts—closely aligned with the university chatbot 2.0 released afterward.

Note: The paragraph above is a portfolio summary. The 496 paired evaluation cases describe the project-wide paired evaluation material; the thesis headline metrics use the held-out set of 32 intents × Chinese, Korean, and English = 96 questions. The experiment tables and recomputation script use those 96 questions, so the two figures are not mixed. “Closely aligned” refers to product and research direction only. It does not imply affiliation with the university system, participation in its development, or that the university referenced or adopted this research.

> The thesis and defense were completed in December 2026. This public repository was organized in January 2027 without backdating commits.

[Watch the 83-second captioned demo](assets/hufs-demo.mp4) · [Read the redacted thesis PDF](docs/HUFS_Thesis_Public_Redacted.pdf) · [Source-code guide](docs/source-code-guide.md)

> The video is a captioned presentation assembled from real defense-period screenshots, architecture material, and results. It is not a live screen recording.

![System architecture](assets/architecture.png)

## Quick Start: public Demo Mode

Demo Mode uses 30 fictional Korean evidence blocks for an imaginary university. It contains no HUFS source documents and is not thesis experiment data. Without an API key, it still performs real local E5 retrieval, evidence display, clarification/refusal decisions, and evaluation. Add your own DashScope key only if you want generated answers.

```bash
git clone <repository-url>
cd hufs-academic-assistant
bash setup.sh
bash start-demo.sh
```

Open `http://127.0.0.1:18869/`.

Run the synthetic evaluation and recompute the formal thesis headline metrics:

```bash
.venv/bin/python evaluate_demo.py
.venv/bin/python reproduce_formal_metrics.py
```

Acceptance on the synthetic set: E5 Success@1 38/45, Success@5 45/45, citation-binding validity 45/45, clarification 9/9, abstention 6/6. See the [public release report](docs/public-release-report.md).

## Two isolated modes

| Capability | Research Mode | Demo Mode |
|---|---|---|
| Purpose | Frozen undergraduate thesis research | Public runnable demonstration |
| Evidence | 70 frozen HUFS evidence blocks, not redistributed | 30 fictional Korean evidence blocks |
| Retrieval | multilingual-E5 Top-5 | Same E5 model/revision and Top-5 logic |
| Prompt and generation | Frozen formal settings | Adapted prompt, same JSON/citation contract |
| Citation binding | Strict frozen-asset checks | Same binding primitives, synthetic coordinates |
| Clarification/refusal | Thesis behavior logic | Reused and tested on synthetic cases |
| Public reproducibility | Source, configs, redacted thesis, sanitized scores | Full setup, index build, UI, tests, evaluation |

Demo data, configuration, model cache, and vector index are separate from Research Mode. Synthetic results must never be reported as thesis results.

## Research design and results

The held-out set contains 32 intents expressed in Chinese, Korean, and English: 96 questions, including 84 answerable, 6 clarification-needed, and 6 abstention-needed cases. The frozen corpus contains 70 evidence blocks.

- **E1:** MiniLM versus multilingual-E5 retrieval.
- **E2:** Generation with verified designated evidence.
- **E3:** End-to-end generation with E5 Top-5 retrieved evidence.

![Experiment results](assets/experiment-results.png)

| Metric | Result |
|---|---:|
| MiniLM designated-evidence Success@5 | 21/84 (25.0%) |
| E5 designated-evidence Success@5 | **62/84 (73.8%)** |
| E5 MRR | **0.5478** |
| E2 strict correctness | **74/84 (88.1%)** |
| E3 strict correctness | 51/84 (60.7%) |
| Correct abstention | 6/6 in E2 and E3 |
| Correct clarification | 0/6 in E2 and E3 |

The E5 Success@5 advantage is 48.8 percentage points. E3 strict correctness is 27.4 percentage points below E2, showing that retrieval completeness and correct application of conditions remain major bottlenecks.

## Interface

### Chinese QA with numbered evidence

![Chinese QA](assets/zh-capture.png)

### Korean QA

![Korean QA](assets/ko-capture.png)

### English QA

![English QA](assets/en-capture.png)

### Insufficient-evidence refusal

![Refusal](assets/refusal-capture.png)

## Architecture

```text
Chinese / Korean / English question
        ↓
Applicability and clarification checks
        ↓
multilingual-E5 Top-5 Korean evidence retrieval
        ↓
Qwen JSON answer + proposed citations
        ↓
Programmatic citation binding against retrieved evidence
        ↓
Answer + numbered evidence / candidates / refusal
```

Key choices:

- `intfloat/multilingual-e5-base`, pinned revision, 768 dimensions, normalized vectors.
- Fixed Qwen model version, temperature 0, 800-token limit, JSON output.
- Korean excerpts must appear verbatim in the retrieved block.
- Filename and location always come from the retrieved record, never from model invention.
- Uncited factual answers are not displayed as verified.

## Repository layout

```text
demo/                            Synthetic data, Demo engine/server, tests
hufs_thesis_web/public/          Original trilingual frontend
integration/                     Research Mode local service and frozen adapter
hufs_single_university/app/      Research retrieval/generation engine
hufs_single_university/scripts/  E1/E2/E3 scripts and formal Prompt
research/results_public/         Sanitized per-item ranks and signed scores
configs/                         Formal experiment configuration
tests/                           Public evidence-logic tests
docs/                            Thesis, architecture, evaluation, reproducibility
assets/                          Screenshots, architecture, results, demo video
```

## Reproducibility boundary

The public repository does **not** redistribute the complete HUFS source corpus, raw Gold data, frozen E5 weights/index, or any API key. Therefore, third parties cannot rerun the original E1/E2/E3 model experiments from this repository alone.

They can:

1. Run the complete synthetic Demo Mode.
2. Run public tests and GitHub Actions checks.
3. Recompute headline thesis metrics from sanitized per-item ranks and signed scores.
4. Inspect the formal source, Prompt, configuration, redacted thesis, and failure analysis.

See [Reproducibility](docs/reproducibility.md), [Dataset](docs/dataset.md), [Evaluation](docs/evaluation.md), and [Troubleshooting](docs/troubleshooting.md).

## Limitations and future work

- One university, four academic topics, and a saved document snapshot.
- 96 questions derived from 32 intents do not cover all real student phrasing.
- Formal scoring used one evaluator; inter-rater agreement was not reported.
- Clarification remains weak: correct clarification was 0/6 in both generation conditions.
- Future work includes hybrid retrieval, reranking, condition-slot clarification, citation-sufficiency checks, multi-evaluator annotation, and document-version change detection.

## Citation and license

See [Citation information](docs/citation.md). Original project source and configuration are licensed under AGPL-3.0; see [LICENSE](LICENSE), [NOTICE](NOTICE), and [third-party notices](docs/THIRD_PARTY_NOTICES.md). University documents, model weights, hosted model services, and third-party dependencies retain their own terms.
