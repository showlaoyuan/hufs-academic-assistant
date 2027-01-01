# Dataset Documentation

## Formal research data

The thesis used 70 frozen Korean evidence blocks and 96 held-out questions from 32 intents in Chinese, Korean, and English. The complete university source corpus and raw Gold annotations are not redistributed.

Sanitized public exports under `research/results_public/` contain only IDs, language, expected behavior, ranks, signed scores, aggregate counts, and source-record hashes. They contain no questions, answers, evidence text, annotator notes, or private contact information.

## Synthetic demo data

`demo/data/corpus.jsonl` contains 30 fictional Korean evidence blocks: five each for graduation, leave/return, major change, language requirements, scholarships, and courses/credits.

`demo/data/evaluation.jsonl` contains 20 intents × 3 languages = 60 questions:

- 15 answerable intents
- 3 clarification-needed intents
- 2 abstention-needed intents

All demo records are marked `synthetic: true`. They were created for public software demonstration in January 2027 and were not used in thesis experiments.
