"""Draw the formal test panels from the checked result JSON files."""

import json
from pathlib import Path
import shutil
import subprocess

from reportlab.graphics import renderPDF, renderSVG
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib.colors import HexColor


RESULTS = Path(__file__).resolve().parents[1] / "results"
INK = HexColor("#203146")
GRID = HexColor("#D9E2EB")
COLORS = (HexColor("#195B84"), HexColor("#AE4A25"))


def pair_chart(drawing, x, title, series, rows):
    y_top = 210
    width = 148
    axis_x = x + 113
    drawing.add(String(x, 259, title, fontName="Helvetica-Bold", fontSize=12, fillColor=INK))
    for i, name in enumerate(series):
        legend_x = x + 75 * i
        drawing.add(Rect(legend_x, 236, 8, 8, fillColor=COLORS[i], strokeColor=None))
        drawing.add(String(legend_x + 12, 236, name, fontSize=9, fillColor=INK))
    for tick in (0, 25, 50, 75, 100):
        at = axis_x + width * tick / 100
        drawing.add(Line(at, 30, at, 220, strokeColor=GRID, strokeWidth=0.5))
        drawing.add(String(at, 17, f"{tick}%", textAnchor="middle", fontSize=8, fillColor=INK))
    for i, (label, pair) in enumerate(rows):
        y = y_top - 37 * i
        drawing.add(String(x, y - 3, label, fontSize=9, fillColor=INK))
        for j, (count, total) in enumerate(pair):
            length = width * count / total
            offset = y - 12 * j
            drawing.add(Rect(axis_x, offset, length, 8, fillColor=COLORS[j], strokeColor=None))
            drawing.add(String(axis_x + length + 4, offset, f"{count}/{total}", fontSize=8, fillColor=INK))


def main():
    retrieval = RESULTS / "e1_test_paired_001" / "E1汇总.json"
    generation = RESULTS / "formal_e2_e3_test_001" / "正式E2E3配对统计.json"
    rank = json.loads(retrieval.read_text(encoding="utf-8"))["metrics"]["overall"]["all"]
    scores = json.loads(generation.read_text(encoding="utf-8"))
    if scores["annotation_status"] != ["研究者已签认"]:
        raise ValueError("Expected signed generation scores")
    rows = [
        (name, [(rank[m][metric], rank[m]["n"]) for m in ("minilm", "e5")])
        for metric, name in (("at1", "Success@1"), ("at5", "Success@5"))
    ]
    stages = [scores["summary"][phase]["all"] for phase in ("E2", "E3")]
    outcomes = [
        (name, [stage[metric] for stage in stages])
        for metric, name in (
            ("strict_correctness", "Strict correctness"),
            ("fact_precision", "Fact precision"),
            ("necessary_fact_coverage", "Required-fact coverage"),
        )
    ]
    outcomes.append((
        "Citation precision",
        [scores["citations"][phase]["citation_precision"] for phase in ("E2", "E3")],
    ))
    outcomes.append((
        "Citation coverage",
        [scores["citations"][phase]["reported_citation_coverage"] for phase in ("E2", "E3")],
    ))
    drawing = Drawing(653, 277)
    pair_chart(drawing, 12, "A. Designated evidence retrieval", ("MiniLM", "E5"), rows)
    pair_chart(drawing, 326, "B. Answer and citation evaluation", ("E2", "E3"), outcomes)
    output = generation.parent / "HUFS正式论文结果图"
    renderPDF.drawToFile(drawing, str(output.with_suffix(".pdf")))
    renderSVG.drawToFile(drawing, str(output.with_suffix(".svg")))
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        subprocess.run(
            [pdftoppm, "-r", "240", "-png", "-singlefile", str(output.with_suffix(".pdf")), str(output)],
            check=True,
        )


if __name__ == "__main__":
    main()
