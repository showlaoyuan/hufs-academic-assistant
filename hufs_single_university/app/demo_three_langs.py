"""Ask one fresh question in Chinese, Korean, and English through the live engine."""
from __future__ import annotations

import json

try:
    from .engine import HufsQaEngine
except ImportError:  # direct script launch
    from engine import HufsQaEngine

QUESTIONS = (
    "一般大学院学生如果因为学业成绩被除籍，需要满足什么条件？",
    "서울캠퍼스 학부생이 재수강할 수 있는 학점 상한은 얼마인가요?",
    "For Seoul campus undergraduates, when does the course-drop period allow changing a closed course?",
)


def main() -> None:
    engine = HufsQaEngine()
    for question in QUESTIONS:
        print("=" * 72, flush=True)
        print("Q:", question, flush=True)
        result = engine.answer(question)
        print("language:", result["language"], flush=True)
        print("behavior:", result["behavior"], flush=True)
        print("A:", result["answer"], flush=True)
        print("citations:", len(result["citations"]), flush=True)
        for cite in result["citations"]:
            print(
                f"- {cite.get('source_id')} | {cite.get('filename')} | "
                f"{cite.get('location')} | {cite.get('chunk_id')}",
                flush=True,
            )
            quote = (cite.get("quote_ko") or "").replace("\n", " / ")
            print("  ", quote[:180], flush=True)
        print(
            "top retrieved:",
            [r["chunk_id"] for r in result["retrieved"]],
            flush=True,
        )
        print(json.dumps({"usage": result.get("usage")}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
