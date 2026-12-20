#!/usr/bin/env python3
"""Generate the dashboard and report for one uploaded, tool-measured design."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

if __package__:
    from .render_artifacts import build_dashboard, render_layout_svg
else:
    from render_artifacts import build_dashboard, render_layout_svg


ROOT = Path(__file__).resolve().parents[1]


def _read_report(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        report = json.load(handle)
    if not isinstance(report, dict) or not isinstance(report.get("design"), dict):
        raise ValueError(f"Expected a single-design measurement report in {path}")
    if report.get("run", {}).get("results_are_tool_generated") is not True:
        raise ValueError("Refusing to render metrics not marked as tool-generated.")
    if report["design"].get("variant") != "uploaded":
        raise ValueError("The single-design report is not for the uploaded variant.")
    return report


def _fmt(value: Any, precision: int = 4) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "n/a"
    if not math.isfinite(float(value)):
        return "n/a"
    return f"{value:.{precision}f}"


def build_artifacts(orfs_dir: Path) -> None:
    results = ROOT / "results"
    report = _read_report(results / "uploaded.json")
    design = report["design"]
    def_path = ROOT / design["def_file"]
    lef = orfs_dir / "flow" / "platforms" / "sky130hd" / "lef" / "sky130_fd_sc_hd_merged.lef"
    if not def_path.is_file():
        raise FileNotFoundError(f"Final DEF is missing: {def_path}")
    if not lef.is_file():
        raise FileNotFoundError(f"SKY130HD merged LEF not found: {lef}")

    images = results / "images"
    render_layout_svg(def_path, lef, images / "layout-uploaded.svg", "uploaded")
    build_dashboard(report, results / "dashboard.html")

    metrics = design["metrics"]
    provenance = design.get("tool_provenance", {})
    lines = [
        "# Measured uploaded-design RTL-to-GDSII report",
        "",
        "> Values below are collected from the actual OpenROAD flow. No baseline is synthesized or implied for this single-design run.",
        "",
        f"- **Run ID:** `{report['run']['run_id']}`",
        f"- **Platform:** `{report['run']['platform']}`",
        f"- **OpenROAD cores:** `{report['run']['core_limit']}`",
        f"- **Top module:** `{design.get('design_name', 'uploaded design')}`",
        f"- **Yosys:** `{report['run']['tool_versions']['yosys']}`",
        f"- **OpenROAD:** `{report['run']['tool_versions']['openroad']}`",
        "",
        "| Metric | Measured result |",
        "|---|---:|",
        f"| Setup WNS (ns) | {_fmt(metrics.get('setup_wns_ns'))} |",
        f"| Setup TNS (ns) | {_fmt(metrics.get('setup_tns_ns'))} |",
        f"| Hold WNS (ns) | {_fmt(metrics.get('hold_wns_ns'))} |",
        f"| Hold TNS (ns) | {_fmt(metrics.get('hold_tns_ns'))} |",
        f"| Cell area (um2) | {_fmt(metrics.get('area_um2'), 2)} |",
        f"| Total power ({provenance.get('power_units') or 'unit unavailable'}) | {_fmt(metrics.get('power_w'), 8)} |",
        "",
        "## Timing status",
        "",
        f"- Setup: `{design.get('setup_status', 'unknown')}`; "
        f"{design.get('reported_setup_violation_paths', 0)} reported violating paths.",
        f"- Hold: `{design.get('hold_status', 'unknown')}`; "
        f"{design.get('reported_hold_violation_paths', 0)} reported violating paths.",
        "",
        "## Deliverables",
        "",
        "- `dashboard.html`: interactive single-design metrics, critical paths, and evidence-linked recommendations.",
        "- `images/layout-uploaded.svg`: standard-cell placement view derived from final DEF and SKY130HD LEF; it is not a routed-metal or mask rendering.",
        "- `variants/uploaded/results/6_final.gds`, `6_final.def`, and `6_final.spef`: final ORFS outputs.",
        "- `variants/uploaded/reports/` and `logs/`: raw OpenROAD reports and stage logs.",
        "",
        "The standard ORFS flow performs synthesis and physical-design optimization. The recommendations are heuristic investigation prompts; this one-design run does not claim an RTL before/after improvement. Vectorless power is an estimate unless realistic activity data is supplied.",
        "",
        "## Input SHA-256",
        "",
    ]
    for path, digest in sorted(design.get("input_sha256", {}).items()):
        lines.append(f"- `{path}`: `{digest}`")
    (results / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orfs-dir", required=True, help="ORFS checkout used by the measured flow")
    args = parser.parse_args()
    try:
        build_artifacts(Path(args.orfs_dir).expanduser().resolve())
    except (OSError, ValueError, KeyError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("Generated the uploaded-design report, DEF placement view, and measured dashboard.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
