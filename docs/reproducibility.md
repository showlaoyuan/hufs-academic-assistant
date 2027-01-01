# Reproducibility

## Fully reproducible from the public repository

- Synthetic Demo Mode setup and startup
- Pinned E5 snapshot download and demo index construction
- Local retrieval without an API key
- Synthetic evaluation
- Public unit/API/data-isolation tests
- Formal headline-metric arithmetic from sanitized signed exports

```bash
bash setup.sh
bash start-demo.sh
.venv/bin/python evaluate_demo.py
.venv/bin/python reproduce_formal_metrics.py
```

## Not reproducible from the public repository alone

The original E1/E2/E3 model experiments require frozen university evidence, raw Gold annotations, sealed model/index assets, and a generation API key. Those assets are not redistributed. Research Mode therefore fails closed when they are absent instead of silently substituting demo data.

## Isolation rules

- Demo corpus: `demo/data/`
- Demo model/index cache: `.cache/`
- Research corpus/Gold/runs/results: author-retained frozen directories
- Demo metrics and thesis metrics are reported separately
- No API key is required for retrieval, tests, demo evaluation, or metric recomputation
