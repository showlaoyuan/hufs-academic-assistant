"""Offline regressions for the Web guard; no model calls or formal runs."""
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from integration.frozen_adapter import APIError, research
from integration.serve import ResearchBridge


class WebEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.live = Mock()
        self.live.engine.detect_language = research.HufsQaEngine.detect_language
        self.live.engine.classify_behavior = research.HufsQaEngine.classify_behavior
        self.live.engine.passages = research.common.read_jsonl(research.CORPUS_PATH)
        self.live.passages = {row["chunk_id"]: row for row in self.live.engine.passages}
        self.live.encoder_lock = threading.Lock()
        self.bridge = ResearchBridge(self.live)

    def result(self, *ids, language="zh"):
        return {
            "answer": "生成的答复",
            "citations": [{"chunk_id": chunk_id} for chunk_id in ids],
            "retrieved": [{"chunk_id": "20-p019-01"}],
            "question_language_hint": language,
            "unbound_citations": 0,
        }

    def test_missing_scope_is_per_topic_not_per_major(self):
        for question, language in (
            ("本科计算机专业的毕业需要修多少学分？", "zh"),
            ("本科英语专业的毕业需要修多少学分？", "zh"),
            ("本科生要修多少学分才能毕业？", "zh"),
            ("학부 졸업에 몇 학점이 필요한가요?", "ko"),
            ("How many credits does an undergraduate need to graduate?", "en"),
            ("研究生复学要交哪些材料？", "zh"),
            ("대학원 복학 서류는 무엇인가요?", "ko"),
            ("What documents are required to return from leave?", "en"),
        ):
            with self.subTest(question=question):
                result = self.bridge.ask(question)
                self.assertEqual(result["behavior"], "scope_clarification")
                self.assertEqual(result["question_language_hint"], language)
                self.assertEqual(result["citations"], [])
        self.live.ask.assert_not_called()

    def test_specific_scope_uses_frozen_adapter(self):
        for question in (
            "首尔校区2025级本科毕业需要多少学分？",
            "普通休学后复学要哪些材料？",
        ):
            self.live.ask.return_value = self.result("20-p019-01")
            self.assertEqual(self.bridge.ask(question)["answer"], "生成的答复")

    def test_graduate_and_undergraduate_evidence_are_not_interchangeable(self):
        for question, chunk_id in (
            ("本科生的退选学分下限？", "01-p020-02"),
            ("研究生的综合考试资格是什么？", "20-p019-01"),
            ("本科生的重修规则？", "02-html-01"),
        ):
            with self.subTest(question=question):
                self.live.ask.return_value = self.result(chunk_id)
                result = self.bridge.ask(question)
                self.assertEqual(result["behavior"], "insufficient_evidence")
                self.assertEqual(result["citations"], [])
                self.assertEqual(result["retrieved"], [{"chunk_id": "20-p019-01"}])
                self.assertNotIn("生成的答复", result["answer"])

    def test_verified_and_cross_level_answers_pass_through(self):
        for question, ids in (
            ("研究生外语考试可以用TOPIK吗？", ("02-html-01",)),
            ("请比较本科和研究生的选课规则。", ("20-p019-01", "01-p020-02")),
        ):
            with self.subTest(question=question):
                self.live.ask.return_value = self.result(*ids)
                self.assertEqual(self.bridge.ask(question)["answer"], "生成的答复")

    def test_uncited_claim_is_not_displayed(self):
        self.live.ask.return_value = self.result()
        self.assertEqual(self.bridge.ask("How many courses can I take?")["behavior"], "insufficient_evidence")

    def test_truncation_returns_candidates_for_any_topic(self):
        self.live.ask.side_effect = APIError(502, "output_truncated")
        self.live.engine.retrieve.return_value = [SimpleNamespace(
            source_id="S1", rank=1, chunk_id="20-p019-01",
            filename="官网原件.pdf", location="PDF 19", text_ko="원문",
        )]
        result = self.bridge.ask("研究生外语考试一般什么时候报名？")
        self.assertEqual(result["error"]["code"], "output_truncated")
        self.assertEqual(result["answer"], "")
        self.assertEqual(result["citations"], [])
        self.assertEqual(result["retrieved"][0]["text_ko"], "원문")
        self.live.ask.assert_called_once()


if __name__ == "__main__":
    unittest.main()
