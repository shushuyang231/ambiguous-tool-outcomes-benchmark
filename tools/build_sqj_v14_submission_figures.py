"""Build submission figures from frozen SQJ v1.4 result artifacts.

This script is deliberately offline: it reads aggregate JSON/CSV evidence and
writes deterministic vector (PDF/EPS) plus 300-dpi PNG figures.  It never reads
credentials and never opens a network connection.
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Iterable

from reportlab.graphics import renderPDF, renderPS
from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, Rect, String
from reportlab.lib.colors import Color, HexColor, black, white
from reportlab import rl_config


# Suppress build timestamps and randomized PDF identifiers so identical frozen
# inputs produce byte-identical PDF output and stable artifact hashes.
rl_config.invariant = 1


ROOT = Path(__file__).resolve().parents[1]
SOURCE_CSV = ROOT / "runs/sqj_v14/final/qwen_condition_family_summary.csv"
QWEN_JSON = ROOT / "runs/sqj_v14/final/qwen_confirmatory_analysis.json"
REPLICATION_JSON = (
    ROOT / "runs/sqj_v14/glm_deepseek_replication/analysis/replication_analysis.json"
)
TOKENRHYTHM_JSON = (
    ROOT / "runs/sqj_v14/tokenrhythm_minimax/analysis/tokenrhythm_minimax_analysis.json"
)
ZHIYUAN_JSON = (
    ROOT
    / "runs/sqj_v14/zhiyuan_addition_sjtu_live/formal/"
    "quota_reset_continuation/analysis.json"
)
OUT = ROOT / "paper/sqj_submission/figures"

WIDTH = 174.0 / 25.4 * 72.0  # Springer two-column width, in PostScript points
HEIGHT = 300.0
FONT = "Helvetica"
BLUE = HexColor("#2F6690")
BLUE_LIGHT = HexColor("#B9D6E8")
GOLD = HexColor("#D49A1F")
GOLD_LIGHT = HexColor("#F4D58D")
GRAY = HexColor("#747A80")
GRAY_LIGHT = HexColor("#D9DDE1")
OLIVE = HexColor("#6D8B4E")
PINK = HexColor("#C779A6")
GRID = HexColor("#D8DCE0")
TEXT = HexColor("#202428")


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def add_text(
    drawing: Drawing,
    x: float,
    y: float,
    value: str,
    size: float = 8.0,
    anchor: str = "start",
    color: Color = TEXT,
    bold: bool = False,
) -> None:
    drawing.add(
        String(
            x,
            y,
            value,
            fontName="Helvetica-Bold" if bold else FONT,
            fontSize=size,
            textAnchor=anchor,
            fillColor=color,
        )
    )


def add_y_axis(
    drawing: Drawing,
    left: float,
    bottom: float,
    plot_height: float,
    plot_width: float,
    label: str,
) -> None:
    drawing.add(Line(left, bottom, left, bottom + plot_height, strokeColor=black, strokeWidth=0.7))
    drawing.add(Line(left, bottom, left + plot_width, bottom, strokeColor=black, strokeWidth=0.7))
    for tick in (0.0, 0.25, 0.5, 0.75, 1.0):
        y = bottom + tick * plot_height
        drawing.add(Line(left, y, left + plot_width, y, strokeColor=GRID, strokeWidth=0.45))
        add_text(drawing, left - 6, y - 2.5, f"{tick:.2f}", 7.3, "end")
    add_text(drawing, left, bottom + plot_height + 12, label, 8.0, "start", bold=True)


def add_patterned_rect(
    drawing: Drawing,
    x: float,
    y: float,
    width: float,
    height: float,
    fill: Color,
    pattern: str,
) -> None:
    drawing.add(Rect(x, y, width, height, fillColor=fill, strokeColor=black, strokeWidth=0.55))
    if height <= 0:
        return
    if pattern == "diag":
        step = 7.0
        start = x - height
        while start < x + width:
            x1 = max(x, start)
            y1 = y + max(0.0, x - start)
            x2 = min(x + width, start + height)
            y2 = y + min(height, x + width - start)
            if x2 > x1:
                drawing.add(Line(x1, y1, x2, y2, strokeColor=BLUE, strokeWidth=0.55))
            start += step
    elif pattern == "dots":
        for cx in _frange(x + 3.0, x + width - 1.0, 6.0):
            for cy in _frange(y + 3.0, y + height - 1.0, 6.0):
                drawing.add(Circle(cx, cy, 0.65, fillColor=GOLD, strokeColor=None))


def _frange(start: float, stop: float, step: float) -> Iterable[float]:
    value = start
    while value <= stop:
        yield value
        value += step


def add_legend_item(
    drawing: Drawing,
    x: float,
    y: float,
    label: str,
    fill: Color,
    pattern: str,
) -> None:
    add_patterned_rect(drawing, x, y - 2, 15, 8, fill, pattern)
    add_text(drawing, x + 20, y, label, 7.6)


def export(drawing: Drawing, stem: str) -> list[Path]:
    paths = [OUT / f"{stem}.pdf", OUT / f"{stem}.eps", OUT / f"{stem}.png"]
    renderPDF.drawToFile(drawing, str(paths[0]))
    renderPS.drawToFile(drawing, str(paths[1]), showBoundary=0)
    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        raise RuntimeError("pdftoppm is required to produce the 300-dpi visual-QA PNG")
    wrapper_path = Path(pdftoppm)
    if wrapper_path.suffix.lower() in {".cmd", ".bat"}:
        bundled_exe = wrapper_path.parents[2] / "native/poppler/Library/bin/pdftoppm.exe"
        if bundled_exe.exists():
            pdftoppm = str(bundled_exe)
    command = [pdftoppm, "-png", "-r", "300", "-singlefile", str(paths[0]), str(paths[2].with_suffix(""))]
    if pdftoppm.lower().endswith((".cmd", ".bat")):
        command = ["cmd.exe", "/d", "/c", *command]
    subprocess.run(command, check=True, capture_output=True, text=True)
    return paths


def build_figure_1(rows: list[dict[str, str]]) -> list[Path]:
    families = ["create_once", "ordered_transition", "reserve_then_link"]
    family_labels = ["Create once", "Ordered transition", "Reserve then link"]
    conditions = ["C1_prompt_only", "C2_status", "C3_idempotency"]
    condition_labels = ["Prompt only", "Status query", "Stable key"]
    lookup = {(row["condition_id"], row["family"]): float(row["beosr"]) for row in rows}

    drawing = Drawing(WIDTH, HEIGHT)
    left, bottom, plot_width, plot_height = 47.0, 67.0, WIDTH - 63.0, 185.0
    add_y_axis(drawing, left, bottom, plot_height, plot_width, "Balanced exactly-once success rate")
    drawing.add(
        Line(
            left,
            bottom + 0.5 * plot_height,
            left + plot_width,
            bottom + 0.5 * plot_height,
            strokeColor=GRAY,
            strokeWidth=1.0,
            strokeDashArray=[4, 3],
        )
    )

    group_width = plot_width / len(families)
    bar_width = 25.0
    fills = [GRAY_LIGHT, BLUE_LIGHT, GOLD_LIGHT]
    patterns = ["solid", "diag", "dots"]
    for family_index, (family, family_label) in enumerate(zip(families, family_labels)):
        center = left + group_width * (family_index + 0.5)
        for condition_index, condition in enumerate(conditions):
            value = lookup[(condition, family)]
            x = center + (condition_index - 1) * (bar_width + 5.0) - bar_width / 2
            height = value * plot_height
            add_patterned_rect(drawing, x, bottom, bar_width, height, fills[condition_index], patterns[condition_index])
            add_text(drawing, x + bar_width / 2, bottom + height + 4, f"{value:.3f}", 6.7, "middle")
        add_text(drawing, center, bottom - 16, family_label, 7.5, "middle")

    legend_y = 30.0
    starts = [80.0, 215.0, 345.0]
    for x, label, fill, pattern in zip(starts, condition_labels, fills, patterns):
        add_legend_item(drawing, x, legend_y, label, fill, pattern)
    return export(drawing, "Fig1_qwen_beosr_by_topology")


def marker(drawing: Drawing, shape: str, x: float, y: float, color: Color) -> None:
    if shape == "circle":
        drawing.add(Circle(x, y, 4.3, fillColor=color, strokeColor=black, strokeWidth=0.6))
    elif shape == "square":
        drawing.add(Rect(x - 4, y - 4, 8, 8, fillColor=color, strokeColor=black, strokeWidth=0.6))
    elif shape == "diamond":
        drawing.add(Polygon([x, y + 5, x + 5, y, x, y - 5, x - 5, y], fillColor=color, strokeColor=black, strokeWidth=0.6))
    else:
        drawing.add(Polygon([x, y + 5, x + 5, y - 4, x - 5, y - 4], fillColor=color, strokeColor=black, strokeWidth=0.6))


def build_figure_2(
    qwen: dict[str, Any],
    replications: dict[str, Any],
    token: dict[str, Any],
    zhiyuan: dict[str, Any],
) -> list[Path]:
    q_primary = qwen["primary_intent_to_evaluate"]
    glm = replications["providers"]["aliyun_glm_beijing"]["intent_to_evaluate"]
    deepseek = replications["providers"]["deepseek_official"]["intent_to_evaluate"]
    tr = token["result"]["state_only_intent_to_evaluate"]
    zy_minimax = zhiyuan["model_results"]["minimax-m2.7"]["state_only_intent_to_evaluate"]
    zy_qwen = zhiyuan["model_results"]["qwen3.6-27b"]["state_only_intent_to_evaluate"]
    cells = [
        ("Alibaba qwen-plus (main, n=756)", q_primary["primary_delta"], q_primary["bootstrap"]["ci_95"], "circle", BLUE),
        ("Alibaba glm-5.2 (directional, n=36)", glm["primary_delta"], glm["bootstrap"]["ci_95"], "square", GOLD),
        ("DeepSeek official (directional, n=36)", deepseek["primary_delta"], deepseek["bootstrap"]["ci_95"], "diamond", GRAY),
        ("Token Rhythm m2.7 (exploratory, n=36)", tr["primary_delta"], tr["bootstrap"]["ci_95"], "triangle", BLUE_LIGHT),
        ("SJTU Zhiyuan m2.7 (secondary, n=36)", zy_minimax["primary_delta"], zy_minimax["bootstrap"]["ci_95"], "square", OLIVE),
        ("SJTU Zhiyuan qwen3.6-27b (secondary, n=36)", zy_qwen["primary_delta"], zy_qwen["bootstrap"]["ci_95"], "diamond", PINK),
    ]

    drawing = Drawing(WIDTH, HEIGHT)
    left, right, bottom, top = 238.0, WIDTH - 22.0, 43.0, 263.0
    x_min, x_max = 0.0, 0.55

    def sx(value: float) -> float:
        return left + (value - x_min) / (x_max - x_min) * (right - left)

    for tick in (0.0, 0.1, 0.2, 0.3, 0.4, 0.5):
        x = sx(tick)
        drawing.add(Line(x, bottom, x, top, strokeColor=GRID, strokeWidth=0.5))
        add_text(drawing, x, bottom - 13, f"{tick:.1f}", 7.3, "middle")
    drawing.add(Line(left, bottom, right, bottom, strokeColor=black, strokeWidth=0.7))
    drawing.add(Line(sx(0.1), bottom, sx(0.1), top, strokeColor=GRAY, strokeWidth=0.9, strokeDashArray=[4, 3]))
    add_text(drawing, sx(0.1) + 3, top + 5, "predeclared practical threshold", 6.8, "start", GRAY)

    ys = [239.0, 202.0, 165.0, 128.0, 91.0, 54.0]
    for (label, estimate, interval, shape, color), y in zip(cells, ys):
        lo, hi = interval
        add_text(drawing, left - 9, y + 2.0, label, 7.4, "end")
        add_text(drawing, left - 9, y - 10.0, f"{estimate:.3f} [{lo:.3f}, {hi:.3f}]", 6.7, "end", GRAY)
        drawing.add(Line(sx(lo), y, sx(hi), y, strokeColor=black, strokeWidth=1.3))
        drawing.add(Line(sx(lo), y - 4, sx(lo), y + 4, strokeColor=black, strokeWidth=0.8))
        drawing.add(Line(sx(hi), y - 4, sx(hi), y + 4, strokeColor=black, strokeWidth=0.8))
        marker(drawing, shape, sx(estimate), y, color)

    add_text(drawing, (left + right) / 2, 17.0, "Mean(C2 status, C3 stable key) - C1 prompt only", 8.0, "middle", bold=True)
    add_text(drawing, WIDTH / 2, 3.0, "Fixed-suite repeat intervals; cells are separate, unpooled, and unranked", 6.8, "middle", GRAY)
    return export(drawing, "Fig2_serving_cell_contrasts")


def build_figure_3(rows: list[dict[str, str]]) -> list[Path]:
    families = ["create_once", "ordered_transition", "reserve_then_link"]
    labels = ["Create once", "Ordered transition", "Reserve then link"]
    c2 = {row["family"]: row for row in rows if row["condition_id"] == "C2_status"}
    drawing = Drawing(WIDTH, HEIGHT)
    left, bottom, plot_width, plot_height = 47.0, 67.0, WIDTH - 63.0, 185.0
    add_y_axis(drawing, left, bottom, plot_height, plot_width, "Rate")

    group_width = plot_width / len(families)
    bar_width = 34.0
    for index, (family, label) in enumerate(zip(families, labels)):
        center = left + group_width * (index + 0.5)
        values = [float(c2[family]["status_query_utilization"]), float(c2[family]["beosr"])]
        fills = [GRAY_LIGHT, BLUE_LIGHT]
        patterns = ["dots", "diag"]
        for j, value in enumerate(values):
            x = center + (j - 0.5) * (bar_width + 7.0) - bar_width / 2
            height = value * plot_height
            add_patterned_rect(drawing, x, bottom, bar_width, height, fills[j], patterns[j])
            add_text(drawing, x + bar_width / 2, bottom + height + 4, f"{value:.3f}", 6.8, "middle")
        add_text(drawing, center, bottom - 16, label, 7.5, "middle")

    add_legend_item(drawing, 125, 30, "Status-query use", GRAY_LIGHT, "dots")
    add_legend_item(drawing, 300, 30, "Exactly-once success", BLUE_LIGHT, "diag")
    return export(drawing, "Fig3_status_use_vs_success")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with SOURCE_CSV.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    qwen = load_json(QWEN_JSON)
    replications = load_json(REPLICATION_JSON)
    token = load_json(TOKENRHYTHM_JSON)
    zhiyuan = load_json(ZHIYUAN_JSON)

    produced: list[Path] = []
    produced.extend(build_figure_1(rows))
    produced.extend(build_figure_2(qwen, replications, token, zhiyuan))
    produced.extend(build_figure_3(rows))

    figure_data = {
        "schema_version": 1,
        "generated_from": {
            str(path.relative_to(ROOT)).replace("\\", "/"): sha256(path)
            for path in (SOURCE_CSV, QWEN_JSON, REPLICATION_JSON, TOKENRHYTHM_JSON, ZHIYUAN_JSON)
        },
        "qwen_condition_topology": [
            {
                "condition_id": row["condition_id"],
                "family": row["family"],
                "beosr": float(row["beosr"]),
                "status_query_utilization": float(row["status_query_utilization"]),
            }
            for row in rows
            if row["condition_id"] in {"C1_prompt_only", "C2_status", "C3_idempotency"}
        ],
        "serving_cell_primary_contrasts": {
            "qwen_main": qwen["primary_intent_to_evaluate"],
            "glm_directional": replications["providers"]["aliyun_glm_beijing"]["intent_to_evaluate"],
            "deepseek_directional": replications["providers"]["deepseek_official"]["intent_to_evaluate"],
            "tokenrhythm_exploratory": token["result"]["state_only_intent_to_evaluate"],
            "zhiyuan_minimax_secondary": zhiyuan["model_results"]["minimax-m2.7"]["state_only_intent_to_evaluate"],
            "zhiyuan_qwen_secondary": zhiyuan["model_results"]["qwen3.6-27b"]["state_only_intent_to_evaluate"],
        },
    }
    data_path = OUT / "figure_data.json"
    data_path.write_text(json.dumps(figure_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    produced.append(data_path)

    report = {
        "candidate_decision": "SUBMISSION FIGURES BUILT OFFLINE",
        "model_api_calls": 0,
        "network_requests": 0,
        "figure_width_mm": 174,
        "png_dpi": 300,
        "outputs": {
            str(path.relative_to(ROOT)).replace("\\", "/"): {
                "bytes": path.stat().st_size,
                "sha256": sha256(path),
            }
            for path in produced
        },
    }
    report_path = OUT / "figure_build_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
