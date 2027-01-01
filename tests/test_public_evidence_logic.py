"""Public synthetic tests for citation binding and refusal classification.

These tests intentionally use invented fixture text. They do not require the
private HUFS corpus, Gold data, model weights, or an API key.
"""

import unittest

from hufs_single_university.app.engine import HufsQaEngine, RetrievedBlock


class PublicEvidenceLogicTest(unittest.TestCase):
    def setUp(self):
        self.block = RetrievedBlock(
            rank=1,
            score=0.91,
            source_id="S1",
            chunk_id="synthetic-001",
            title="Synthetic fixture",
            filename="synthetic.pdf",
            location="PDF 3 / printed 2",
            text_ko="신청자는 정해진 기간 안에 서류를 제출해야 한다.",
        )

    def test_valid_citation_uses_frozen_coordinates(self):
        bound = HufsQaEngine.bind_citations(
            [
                {
                    "source_id": "S1",
                    "quote_ko": "정해진 기간 안에 서류를 제출해야 한다",
                    "filename": "invented.pdf",
                    "location": "PDF 999",
                }
            ],
            [self.block],
        )
        self.assertEqual(len(bound), 1)
        self.assertEqual(bound[0]["filename"], "synthetic.pdf")
        self.assertEqual(bound[0]["location"], "PDF 3 / printed 2")

    def test_invented_quote_is_rejected(self):
        bound = HufsQaEngine.bind_citations(
            [{"source_id": "S1", "quote_ko": "원문에 없는 문장이다."}],
            [self.block],
        )
        self.assertEqual(bound, [])

    def test_unknown_source_is_rejected(self):
        bound = HufsQaEngine.bind_citations(
            [{"source_id": "S9", "quote_ko": "서류를 제출해야 한다"}],
            [self.block],
        )
        self.assertEqual(bound, [])

    def test_insufficient_evidence_classification(self):
        behavior = HufsQaEngine.classify_behavior(
            "现有官方证据不足，无法确认。", [], "zh"
        )
        self.assertEqual(behavior, "insufficient_evidence")

    def test_uncited_answer_is_not_treated_as_verified(self):
        behavior = HufsQaEngine.classify_behavior("可以直接申请。", [], "zh")
        self.assertEqual(behavior, "answer_without_citation")


if __name__ == "__main__":
    unittest.main()
