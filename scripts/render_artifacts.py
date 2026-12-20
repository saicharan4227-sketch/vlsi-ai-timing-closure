#!/usr/bin/env python3
"""Build a downloadable report, SVG plots, layout views, and static dashboard."""

from __future__ import annotations

import argparse
import html
import json
import math
import re
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ("baseline", "balanced")


def _read_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _lef_cell_sizes(path: Path) -> dict[str, tuple[float, float]]:
    sizes: dict[str, tuple[float, float]] = {}
    current: str | None = None
    size: tuple[float, float] | None = None
    macro = re.compile(r"^\s*MACRO\s+(\S+)\s*$", re.IGNORECASE)
    dimensions = re.compile(
        r"^\s*SIZE\s+([0-9.eE+-]+)\s+BY\s+([0-9.eE+-]+)\s*;",
        re.IGNORECASE,
    )
    end = re.compile(r"^\s*END\s+(\S+)\s*$", re.IGNORECASE)
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if current is None:
                match = macro.match(line)
                if match:
                    current = match.group(1)
                    size = None
                continue
            if size is None:
                match = dimensions.match(line)
                if match:
                    size = (float(match.group(1)), float(match.group(2)))
            match = end.match(line)
            if match and match.group(1) == current:
                if size is not None:
                    sizes[current] = size
                current = None
                size = None
    return sizes


def parse_def_placements(
    def_path: Path, lef_path: Path
) -> tuple[int, tuple[int, int, int, int], list[dict[str, Any]], int]:
    text = def_path.read_text(encoding="utf-8", errors="replace")
    units = re.search(r"\bUNITS\s+DISTANCE\s+MICRONS\s+(\d+)\s*;", text, re.IGNORECASE)
    die = re.search(
        r"\bDIEAREA\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*"
        r"\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*;",
        text,
        re.IGNORECASE,
    )
    components = re.search(
        r"^\s*COMPONENTS\s+\d+\s*;(.*?)^\s*END\s+COMPONENTS\b",
        text,
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    if units is None or die is None or components is None:
        raise ValueError(f"{def_path} is missing DEF units, DIEAREA, or COMPONENTS")

    dbu = int(units.group(1))
    bounds = tuple(int(die.group(i)) for i in range(1, 5))
    sizes = _lef_cell_sizes(lef_path)
    placements = []
    unplaced = 0
    entry_pattern = re.compile(r"^\s*-\s+(\S+)\s+(\S+)(.*?);", re.MULTILINE | re.DOTALL)
    placement_pattern = re.compile(
        r"\+\s+(PLACED|FIXED|COVER)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\S+)",
        re.IGNORECASE,
    )
    for entry in entry_pattern.finditer(components.group(1)):
        instance, master, attributes = entry.groups()
        placed = placement_pattern.search(attributes)
        if placed is None:
            unplaced += 1
            continue
        if master not in sizes:
            raise ValueError(f"LEF cell dimensions were not found for placed master {master!r}")
        width_um, height_um = sizes[master]
        orientation = placed.group(4).upper()
        if orientation in {"E", "W", "FE", "FW"}:
            width_um, height_um = height_um, width_um
        placements.append(
            {
                "instance": instance,
                "master": master,
                "x": int(placed.group(2)),
                "y": int(placed.group(3)),
                "width": width_um * dbu,
                "height": height_um * dbu,
            }
        )
    if not placements:
        raise ValueError(f"No placed standard-cell instances were parsed from {def_path}")
    return dbu, bounds, placements, unplaced


def render_layout_svg(def_path: Path, lef_path: Path, output: Path, variant: str) -> None:
    dbu, (x_min, y_min, x_max, y_max), cells, unplaced = parse_def_placements(
        def_path, lef_path
    )
    die_width = x_max - x_min
    die_height = y_max - y_min
    if die_width <= 0 or die_height <= 0:
        raise ValueError(f"DEF die area is invalid in {def_path}")

    canvas_width, canvas_height = 1280, 820
    left, top, right, bottom = 54.0, 76.0, 34.0, 52.0
    scale = min(
        (canvas_width - left - right) / die_width,
        (canvas_height - top - bottom) / die_height,
    )
    rendered_width, rendered_height = die_width * scale, die_height * scale
    offset_x = left + ((canvas_width - left - right) - rendered_width) / 2
    offset_y = top + ((canvas_height - top - bottom) - rendered_height) / 2

    def svg_x(x: float) -> float:
        return offset_x + (x - x_min) * scale

    def svg_y(y: float) -> float:
        return offset_y + rendered_height - (y - y_min) * scale

    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {canvas_width} {canvas_height}" role="img">',
        "<title>OpenROAD placed standard-cell layout: "
        + html.escape(variant)
        + "</title>",
        "<desc>Cell locations and sizes from the final DEF, scaled using the SKY130HD LEF. "
        "This view does not depict routed metal or replace the GDSII.</desc>",
        '<rect width="100%" height="100%" fill="#0b1220"/>',
        '<text x="54" y="34" fill="#e8eef8" font-family="sans-serif" font-size="21">'
        + html.escape(variant.title())
        + " — placed standard cells</text>",
        f'<text x="54" y="54" fill="#91a1bb" font-family="sans-serif" font-size="12">'
        f"Source: {html.escape(def_path.name)} · {len(cells)} placed cells · "
        f"{die_width / dbu:.3f} × {die_height / dbu:.3f} µm · "
        f"{unplaced} unplaced components</text>",
        f'<rect x="{offset_x:.3f}" y="{offset_y:.3f}" width="{rendered_width:.3f}" '
        f'height="{rendered_height:.3f}" fill="#101b2c" stroke="#71839e" stroke-width="1"/>',
    ]

    for cell in cells:
        x = svg_x(cell["x"])
        y = svg_y(cell["y"] + cell["height"])
        width = max(cell["width"] * scale, 0.35)
        height = max(cell["height"] * scale, 0.35)
        master = cell["master"]
        if re.search(r"fill|tap|decap", master, re.IGNORECASE):
            color = "#7b8494"
        elif re.search(r"__(?:d|sd)f", master, re.IGNORECASE):
            color = "#ffc96b"
        else:
            color = "#42d4c8"
        title = (
            f'{html.escape(cell["instance"])} · {html.escape(master)} · '
            f'{cell["x"] / dbu:.3f}, {cell["y"] / dbu:.3f} µm'
        )
        elements.append(
            f'<rect x="{x:.3f}" y="{y:.3f}" width="{width:.3f}" height="{height:.3f}" '
            f'fill="{color}" fill-opacity="0.88"><title>{title}</title></rect>'
        )

    elements.extend(
        [
            f'<rect x="{left}" y="{canvas_height - 34}" width="10" height="10" fill="#42d4c8"/>',
            f'<text x="{left + 16}" y="{canvas_height - 25}" fill="#c5d0e0" font-family="sans-serif" font-size="11">Combinational / other cells</text>',
            f'<rect x="{left + 205}" y="{canvas_height - 34}" width="10" height="10" fill="#ffc96b"/>',
            f'<text x="{left + 221}" y="{canvas_height - 25}" fill="#c5d0e0" font-family="sans-serif" font-size="11">Sequential cells</text>',
            f'<rect x="{left + 350}" y="{canvas_height - 34}" width="10" height="10" fill="#7b8494"/>',
            f'<text x="{left + 366}" y="{canvas_height - 25}" fill="#c5d0e0" font-family="sans-serif" font-size="11">Fill / tap / decap</text>',
            "</svg>",
        ]
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(elements), encoding="utf-8")


def _fmt(value: Any, precision: int = 3) -> str:
    parsed = _number(value)
    return f"{parsed:.{precision}f}" if parsed is not None else "n/a"


def render_comparison_svg(report: dict[str, Any], output: Path) -> None:
    baseline = report["baseline"]["metrics"]
    balanced = report["balanced"]["metrics"]
    power_unit = (
        report["balanced"].get("tool_provenance", {}).get("power_units")
        or report["baseline"].get("tool_provenance", {}).get("power_units")
        or "tool unit unavailable"
    )
    metrics = [
        ("Setup WNS", "setup_wns_ns", "ns", 3),
        ("Hold WNS", "hold_wns_ns", "ns", 3),
        ("Standard-cell area", "area_um2", "um²", 1),
        ("Total power", "power_w", power_unit, 6),
    ]
    width, height = 1100, 470
    row_y = 92
    chart_left, chart_width = 250, 590
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img">',
        "<title>Measured baseline and balanced PPA comparison</title>",
        '<rect width="100%" height="100%" fill="#0b1220"/>',
        '<text x="36" y="42" fill="#e8eef8" font-family="sans-serif" font-size="22">Measured PPA comparison</text>',
        '<text x="36" y="64" fill="#91a1bb" font-family="sans-serif" font-size="12">Values are read from this run’s ORFS metadata; missing values are shown as n/a.</text>',
        '<rect x="880" y="28" width="12" height="12" fill="#7898ff"/><text x="900" y="39" fill="#c5d0e0" font-family="sans-serif" font-size="12">Baseline</text>',
        '<rect x="980" y="28" width="12" height="12" fill="#42d4c8"/><text x="1000" y="39" fill="#c5d0e0" font-family="sans-serif" font-size="12">Balanced</text>',
    ]
    for index, (label, key, unit, precision) in enumerate(metrics):
        y = row_y + index * 88
        left_value, right_value = _number(baseline.get(key)), _number(balanced.get(key))
        finite = [value for value in (left_value, right_value) if value is not None]
        magnitude = max((abs(value) for value in finite), default=0.0) or 1.0
        zero_x = chart_left + chart_width * (0.5 if any(v < 0 for v in finite) else 0.0)
        available = chart_width * (0.5 if any(v < 0 for v in finite) else 1.0)
        svg.append(
            f'<text x="36" y="{y + 23}" fill="#e8eef8" font-family="sans-serif" font-size="14">{html.escape(label)}</text>'
        )
        svg.append(
            f'<text x="36" y="{y + 44}" fill="#91a1bb" font-family="sans-serif" font-size="11">{html.escape(unit)}</text>'
        )
        svg.append(
            f'<line x1="{zero_x:.2f}" x2="{zero_x:.2f}" y1="{y + 2}" y2="{y + 58}" stroke="#34435a"/>'
        )
        for bar_index, value in enumerate((left_value, right_value)):
            bar_y = y + 9 + bar_index * 26
            color = "#7898ff" if bar_index == 0 else "#42d4c8"
            if value is None:
                svg.append(
                    f'<text x="{zero_x + 8:.2f}" y="{bar_y + 13}" fill="#91a1bb" font-family="sans-serif" font-size="11">n/a</text>'
                )
                continue
            bar_length = max(2.0, abs(value) / magnitude * available)
            x = zero_x - bar_length if value < 0 else zero_x
            svg.append(
                f'<rect x="{x:.2f}" y="{bar_y}" width="{bar_length:.2f}" height="15" rx="3" fill="{color}">'
                f'<title>{_fmt(value, precision)} {html.escape(unit)}</title></rect>'
            )
            text_x = x - 8 if value < 0 else x + bar_length + 8
            anchor = "end" if value < 0 else "start"
            svg.append(
                f'<text x="{text_x:.2f}" y="{bar_y + 12}" text-anchor="{anchor}" fill="#dbe4f2" font-family="sans-serif" font-size="10">'
                f"{_fmt(value, precision)}</text>"
            )
    svg.append("</svg>")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(svg), encoding="utf-8")


def render_markdown_report(report: dict[str, Any], output: Path) -> None:
    lines = [
        "# Measured RTL-to-GDSII PPA comparison",
        "",
        "> This report is generated from the current OpenROAD run. Missing metrics are not estimated or substituted.",
        "",
        f"- **Run ID:** `{report['run']['run_id']}`",
        f"- **Platform:** `{report['run']['platform']}`",
        f"- **OpenROAD cores:** `{report['run']['core_limit']}`",
        f"- **Tool versions:** Yosys `{report['run']['tool_versions']['yosys']}`; OpenROAD `{report['run']['tool_versions']['openroad']}`",
        "",
        "| Metric | Baseline | Balanced | Balanced − baseline |",
        "|---|---:|---:|---:|",
    ]
    metric_rows = [
        ("Setup WNS (ns)", "setup_wns_ns", "setup_wns_ns_delta", 4, " ns"),
        ("Setup TNS (ns)", "setup_tns_ns", "setup_tns_ns_delta", 4, " ns"),
        ("Hold WNS (ns)", "hold_wns_ns", "hold_wns_ns_delta", 4, " ns"),
        ("Hold TNS (ns)", "hold_tns_ns", "hold_tns_ns_delta", 4, " ns"),
        ("Cell area (µm²)", "area_um2", "area_um2_change_percent", 2, "%"),
        ("Total power (W)", "power_w", "power_w_change_percent", 8, "%"),
    ]
    delta = report["delta_balanced_minus_baseline"]
    for label, key, delta_key, precision, suffix in metric_rows:
        left = report["baseline"]["metrics"].get(key)
        right = report["balanced"]["metrics"].get(key)
        change = delta.get(delta_key)
        change_text = f"{_fmt(change, precision)}{suffix}" if _number(change) is not None else "n/a"
        lines.append(f"| {label} | {_fmt(left, precision)} | {_fmt(right, precision)} | {change_text} |")

    lines.extend(["", "## Timing status", ""])
    for variant in VARIANTS:
        design = report[variant]
        lines.append(
            f"- **{variant.title()}:** setup `{design['setup_status']}`, hold `{design['hold_status']}`; "
            f"{design['reported_setup_violation_paths']} setup and "
            f"{design['reported_hold_violation_paths']} hold violating paths were reported."
        )
    lines.extend(["", "## Congestion data", ""])
    for variant in VARIANTS:
        congestion = report[variant].get("congestion_metrics", {})
        if congestion:
            lines.append(f"### {variant.title()}")
            lines.append("")
            lines.extend(f"- `{key}`: `{value}`" for key, value in sorted(congestion.items()))
        else:
            lines.append(f"- **{variant.title()}:** no congestion/overflow metric was present in ORFS metadata.")
    lines.extend(
        [
            "",
            "The raw OpenROAD congestion report is `variants/<variant>/reports/congestion.rpt`. ",
            "Global-route demand/overflow reflects this flow's routing estimator; it is not signoff DRC.",
            "",
            "## Critical paths",
            "",
        ]
    )
    for variant in VARIANTS:
        for kind in ("setup", "hold"):
            path = report[variant].get(f"critical_{kind}_path")
            if path:
                lines.append(
                    f"- **{variant.title()} {kind}:** `{path['startpoint']}` → "
                    f"`{path['endpoint']}`, slack `{_fmt(path['slack_ns'], 4)} ns`."
                )
            else:
                lines.append(f"- **{variant.title()} {kind}:** no OpenSTA path record was produced.")
    lines.extend(
        [
            "",
            "## Deliverables",
            "",
            "- `dashboard.html` is a self-contained browser dashboard.",
            "- `images/ppa-comparison.svg` and `images/layout-*.svg` are generated visualizations.",
            "- `variants/<variant>/results/6_final.gds`, `6_final.def`, and `6_final.spef` are copied from the completed ORFS flow.",
            "- `variants/<variant>/reports/` and `logs/` contain raw tool outputs.",
            "",
            "The layout SVG shows standard-cell placements from the final DEF using SKY130HD LEF cell sizes. It is not a rendered GDSII mask view. Power uses the flow's actual default/vectorless activity assumptions unless an activity file is explicitly configured.",
            "",
            "## Input SHA-256",
            "",
        ]
    )
    for variant in VARIANTS:
        lines.append(f"### {variant.title()}")
        lines.append("")
        for path, digest in sorted(report[variant].get("input_sha256", {}).items()):
            lines.append(f"- `{path}`: `{digest}`")
        lines.append("")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def build_dashboard(report: dict[str, Any], output: Path) -> None:
    dashboard = ROOT / "dashboard"
    page = (dashboard / "index.html").read_text(encoding="utf-8")
    styles = (dashboard / "style.css").read_text(encoding="utf-8")
    script = (dashboard / "app.js").read_text(encoding="utf-8")
    page = page.replace(
        '<link rel="stylesheet" href="style.css">',
        f"<style>\n{styles}\n</style>",
    )
    encoded_report = json.dumps(report, ensure_ascii=True, allow_nan=False)
    encoded_report = encoded_report.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    page = page.replace(
        '<script src="app.js"></script>',
        f"<script>window.PPA_REPORT = {encoded_report};</script>\n<script>\n{script}\n</script>",
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(page, encoding="utf-8")


def build_artifacts(orfs_dir: Path) -> None:
    results = ROOT / "results"
    report = _read_json(results / "summary.json")
    lef = orfs_dir / "flow" / "platforms" / "sky130hd" / "lef" / "sky130_fd_sc_hd_merged.lef"
    if not lef.is_file():
        raise FileNotFoundError(f"SKY130HD merged LEF not found: {lef}")

    images = results / "images"
    for variant in VARIANTS:
        def_path = results / "variants" / variant / "results" / "6_final.def"
        render_layout_svg(def_path, lef, images / f"layout-{variant}.svg", variant)
    render_comparison_svg(report, images / "ppa-comparison.svg")
    render_markdown_report(report, results / "report.md")
    build_dashboard(report, results / "dashboard.html")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orfs-dir", required=True, help="ORFS checkout used for the measured flow")
    args = parser.parse_args()
    try:
        build_artifacts(Path(args.orfs_dir).expanduser().resolve())
    except (OSError, ValueError, KeyError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("Generated measured comparison, DEF layout SVGs, PPA graph, and self-contained dashboard.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
