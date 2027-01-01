# System Architecture

## Research Mode

```text
Question → applicability checks → frozen E5 Top-5 retrieval
         → fixed Qwen Prompt → citation binding → answer/evidence/refusal
```

Research Mode verifies frozen corpus/index hashes, evidence count, model revision, Prompt hash, and formal configuration before serving. Those checks are intentionally strict and are not bypassed for public use.

## Demo Mode

```text
Question → clarification checks → synthetic E5 Top-5 retrieval
         → optional Qwen generation → same citation-binding primitives
         → retrieval-only / answer / clarification / refusal
```

Demo Mode reads only `demo/data/corpus.jsonl`, writes its model and index under `.cache/`, and displays a synthetic-data banner. It does not import or mutate frozen corpus, Gold, run, result, or manuscript directories.

## Citation contract

A displayed citation must satisfy all of the following:

1. Its `source_id` belongs to the current Top-5 retrieval set.
2. Its Korean quote appears verbatim in that evidence block, allowing whitespace-only differences.
3. Filename and location are copied from the retrieved record.
4. Duplicate citations are removed.
5. An answer with no bound citation is not presented as verified.
