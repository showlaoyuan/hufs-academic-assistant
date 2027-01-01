"""Verify the portable frozen release locally without making a model request."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import threading
from http.server import ThreadingHTTPServer

import httpx

from integration.serve import Handler, LiveRag, ResearchBridge


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def verify():
    live = LiveRag()
    live.warm_encoder()
    gold = Path("hufs_single_university/data/gold/test_frozen_v1")
    manifest = json.loads((gold / "manifest.json").read_bytes())
    for filename, sha256 in manifest["files"].items():
        if digest(gold / filename) != sha256:
            raise ValueError(f"Frozen Gold checksum mismatch: {filename}")

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.rag = ResearchBridge(live)
        server.slots = threading.BoundedSemaphore(1)
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False) as client:
                for route in ("/", "/workspace", "/recording/app.js", "/recording/style.css",
                              "/recording/answer-preview/result.js", "/recording/answer-preview/result.css",
                              "/research-api.js", "/locales.js", "/app.js", "/style.css",
                              "/components.js", "/preview.js", "/api/research"):
                    client.get(route).raise_for_status()
                metadata = client.get("/api/research").json()
                assert len(metadata["documents"]) == 3
                assert sum(row["block_count"] for row in metadata["documents"]) == 70
                assert client.get("/.env").status_code == 404
                reply = client.post("/api/ask", json={"question": "本科毕业需要修多少学分？"})
                assert reply.json()["behavior"] == "scope_clarification"
        finally:
            server.shutdown()
            worker.join()

    expected = {
        "zh": "韩国外国语大学研究生院硕士课程的外籍学生可以用TOPIK替代外语考试吗？",
        "ko": "한국외국어대학교 대학원 석사과정 외국인 학생은 외국어시험을 TOPIK으로 대체할 수 있나요?",
        "en": "Can foreign master’s students at the HUFS Graduate School take TOPIK instead of the foreign language examination?",
    }
    for language, question in expected.items():
        hits = live.engine.retrieve(question)
        assert len(hits) == 5 and any(hit.chunk_id == "02-html-01" for hit in hits)
        print(f"{language} local E5 retrieval: 5 candidates, official exam source present")
    print(f"Web assets and API, 3 documents / 70 passages, {len(manifest['files'])} Gold files verified.")


if __name__ == "__main__":
    verify()
