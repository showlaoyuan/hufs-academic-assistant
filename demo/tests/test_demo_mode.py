import json
import os
import subprocess
import sys
import threading
import unittest
import urllib.request
from collections import Counter
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from demo.engine import CORPUS_PATH, EVALUATION_PATH, DemoEngine, HashingEncoder, read_jsonl
from demo.server import Handler
from hufs_single_university.app.engine import HufsQaEngine

ROOT = Path(__file__).resolve().parents[2]


class DemoDataTest(unittest.TestCase):
    def test_dataset_shape_and_labels(self):
        corpus = read_jsonl(CORPUS_PATH)
        evaluation = read_jsonl(EVALUATION_PATH)
        self.assertEqual(len(corpus), 30)
        self.assertEqual(Counter(r["topic"] for r in corpus), Counter({k: 5 for k in {r["topic"] for r in corpus}}))
        self.assertTrue(all(r["synthetic"] is True for r in corpus))
        self.assertEqual(len(evaluation), 60)
        self.assertEqual(Counter(r["language"] for r in evaluation), Counter({"zh": 20, "ko": 20, "en": 20}))
        self.assertEqual(
            Counter(r["expected_behavior"] for r in evaluation),
            Counter({"answer": 45, "clarify": 9, "abstain": 6}),
        )
        corpus_ids = {r["chunk_id"] for r in corpus}
        for row in evaluation:
            self.assertTrue(set(row["gold_chunk_ids"]) <= corpus_ids)

    def test_demo_and_research_data_are_isolated(self):
        self.assertIn("demo/data", CORPUS_PATH.as_posix())
        self.assertNotIn("test_frozen_v1", CORPUS_PATH.as_posix())
        self.assertTrue(all("DEMO-" in r["chunk_id"] for r in read_jsonl(CORPUS_PATH)))


class DemoEngineTest(unittest.TestCase):
    def setUp(self):
        self.engine = DemoEngine(HashingEncoder(), threshold=0.08)
        self.engine.build_matrix()

    def test_hashing_retrieval_pipeline(self):
        blocks = self.engine.retrieve("졸업하려면 총 몇 학점이 필요하고 전공과 교양은 각각 몇 학점인가요?")
        self.assertEqual(len(blocks), 5)
        self.assertIn("DEMO-GRADUATION-01", [b.chunk_id for b in blocks])

    def test_clarification_and_abstention(self):
        for question in ("我可以休学吗？", "전과할 수 있나요?", "Can I receive a scholarship?"):
            self.assertEqual(self.engine.decide_behavior(question, self.engine.retrieve(question)), "clarify")
        strict = DemoEngine(HashingEncoder(), threshold=0.99)
        strict.build_matrix()
        question = "What is the deadline for a dormitory refund?"
        self.assertEqual(strict.decide_behavior(question, strict.retrieve(question)), "insufficient_evidence")

    def test_no_key_returns_retrieval_only(self):
        with patch.object(DemoEngine, "api_key", return_value=None):
            result = self.engine.ask("졸업하려면 총 몇 학점이 필요한가요?")
        self.assertEqual(result["behavior"], "retrieval_only")
        self.assertEqual(result["citations"], [])
        self.assertEqual(len(result["retrieved"]), 5)
        self.assertTrue(result["synthetic"])

    def test_fabricated_citation_is_rejected(self):
        blocks = self.engine.retrieve("졸업 총 학점")
        bound = HufsQaEngine.bind_citations(
            [{"source_id": blocks[0].source_id, "quote_ko": "원문에 없는 문장이다."}], blocks
        )
        self.assertEqual(bound, [])


class DemoApiTest(unittest.TestCase):
    def test_health_and_ask_api(self):
        engine = DemoEngine(HashingEncoder(), threshold=0.08)
        engine.build_matrix()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.engine = engine
        server.slots = threading.BoundedSemaphore(2)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}"
            with urllib.request.urlopen(base + "/api/health", timeout=5) as response:
                health = json.loads(response.read())
            self.assertTrue(health["ok"])
            self.assertEqual(health["mode"], "demo")
            request = urllib.request.Request(
                base + "/api/ask",
                data=json.dumps({"question": "我可以休学吗？"}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=5) as response:
                result = json.loads(response.read())
            self.assertEqual(result["behavior"], "scope_clarification")
            self.assertTrue(result["synthetic"])
        finally:
            server.shutdown()
            server.server_close()


class FormalMetricsTest(unittest.TestCase):
    def test_headline_metrics_recompute(self):
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        completed = subprocess.run(
            [sys.executable, "reproduce_formal_metrics.py"],
            cwd=ROOT,
            env=env,
            text=True,
            capture_output=True,
            check=True,
        )
        result = json.loads(completed.stdout)
        self.assertTrue(result["headline_check"]["passed"])


if __name__ == "__main__":
    unittest.main()
