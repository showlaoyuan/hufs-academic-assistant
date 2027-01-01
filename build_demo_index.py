#!/usr/bin/env python3
"""Download the pinned E5 snapshot if needed and build the demo index."""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

from demo.engine import (
    CACHE_DIR,
    CORPUS_PATH,
    INDEX_MANIFEST,
    INDEX_PATH,
    MODEL_DIR,
    MODEL_ID,
    MODEL_REVISION,
    DemoEngine,
    E5Encoder,
    sha256_file,
)


def ensure_model() -> None:
    if (MODEL_DIR / "onnx" / "model.onnx").exists():
        return
    # Some environments put bracketed IPv6 literals in NO_PROXY, which
    # httpx rejects while constructing its proxy map.
    for name in ("NO_PROXY", "no_proxy"):
        if name in os.environ:
            os.environ[name] = ",".join(
                item for item in os.environ[name].split(",") if "[" not in item
            )
    from huggingface_hub import snapshot_download

    MODEL_DIR.parent.mkdir(parents=True, exist_ok=True)
    snapshot_download(
        repo_id=MODEL_ID,
        revision=MODEL_REVISION,
        local_dir=MODEL_DIR,
        allow_patterns=[
            "config.json",
            "onnx/config.json",
            "onnx/model.onnx",
            "onnx/tokenizer.json",
            "onnx/tokenizer_config.json",
            "onnx/special_tokens_map.json",
        ],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-download", action="store_true", help="Use an existing local snapshot or the Hub cache")
    args = parser.parse_args()
    if not args.skip_download:
        ensure_model()
    engine = DemoEngine(E5Encoder())
    matrix = engine.build_matrix()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    np.save(INDEX_PATH, matrix)
    manifest = {
        "mode": "demo",
        "synthetic": True,
        "model": MODEL_ID,
        "revision": MODEL_REVISION,
        "dimension": int(matrix.shape[1]),
        "evidence_blocks": int(matrix.shape[0]),
        "corpus_sha256": sha256_file(CORPUS_PATH),
        "index_sha256": sha256_file(INDEX_PATH),
    }
    INDEX_MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
