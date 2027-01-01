# Troubleshooting

## `FileNotFoundError: data/gold/test_frozen_v1/corpus.jsonl`

You started Research Mode without the author-retained frozen assets. This is expected in a public clone. Use Demo Mode instead:

```bash
bash setup.sh
bash start-demo.sh
```

## Model download is slow or interrupted

Run `bash setup.sh` again. The pinned snapshot is cached under `.cache/demo-model/`; the index manifest records the corpus and index hashes.

## No generated answer

Demo Mode intentionally returns `retrieval_only` when `DASHSCOPE_API_KEY` is absent. Copy `.env.example` to `.env` and add your own key only if you want Qwen-generated synthetic-demo answers. Never commit `.env`.

## Port already in use

```bash
bash start-demo.sh --port 18870
```

## Tests without downloading E5

```bash
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
python -m unittest discover -s demo/tests -v
python evaluate_demo.py --encoder hashing
```

The hashing encoder is only a CI pipeline smoke test, not a retrieval-quality result.
