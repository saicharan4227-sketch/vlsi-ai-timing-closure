"""Parse real OpenROAD/OpenSTA outputs and produce conservative diagnostics."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any


METRIC_KEYS = {
    "setup_wns_ns": "finish__timing__setup__ws",
    "setup_tns_ns": "finish__timing__setup__tns",
    "hold_wns_ns": "finish__timing__hold__ws",
    "hold_tns_ns": "finish__timing__hold__tns",
    "power_w": "finish__power__total",
}
AREA_METRIC_KEYS = (
    "finish__design__instance__area__stdcell",
    "finish__design__instance__area",
)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def _paths_in_json(payload: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            if "startpoint" in node and "endpoint" in node and _number(node.get("slack")) is not None:
                found.append(node)
                return
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)

    visit(payload)
    return found


def parse_paths(payload: Any) -> list[dict[str, Any]]:
    """Normalize OpenSTA JSON path records without inventing absent fields."""
    normalized = []
    for path in _paths_in_json(payload):
        source_steps = path.get("source_path", [])
        steps = [
            {
                "pin": step.get("pin") or step.get("instance"),
                "cell": step.get("cell"),
                "net": step.get("net"),
                "arrival_ns": (
                    _number(step.get("arrival")) * 1e9
                    if _number(step.get("arrival")) is not None
                    else None
                ),
            }
            for step in source_steps
            if isinstance(step, dict)
        ] if isinstance(source_steps, list) else []
        slack = _number(path.get("slack"))
        arrival = _number(path.get("data_arrival_time"))
        normalized.append(
            {
                "startpoint": str(path["startpoint"]),
                "endpoint": str(path["endpoint"]),
                "path_type": path.get("path_type"),
                "slack_ns": slack * 1e9 if slack is not None else None,
                "data_arrival_time_ns": arrival * 1e9 if arrival is not None else None,
                "steps": steps,
            }
        )
    return normalized


def parse_final_timing_paths(report: str) -> dict[str, dict[str, Any]]:
    """Extract final setup/hold critical paths from the ORFS finish report."""
    paths = {}
    for path_type, name in (("max", "setup"), ("min", "hold")):
        marker = f"finish report_checks -path_delay {path_type}"
        start = report.find(marker)
        if start < 0:
            raise ValueError(f"Final timing report is missing {marker}.")
        end = report.find("\n==========", start + len(marker))
        section = report[start:end] if end >= 0 else report[start:]

        startpoint = re.search(
            r"^Startpoint:[ \t]*(.+?)(?:[ \t]+\(|[ \t]*$)",
            section,
            re.MULTILINE,
        )
        endpoint = re.search(
            r"^Endpoint:[ \t]*(.+?)(?:[ \t]+\(|[ \t]*$)",
            section,
            re.MULTILINE,
        )
        slack = re.search(
            r"^[ \t]*([+-]?(?:\d+(?:\.\d*)?|\.\d+))[ \t]+slack[ \t]+\((?:MET|VIOLATED)\)",
            section,
            re.MULTILINE,
        )
        arrival = re.search(
            r"^[ \t]*([+-]?(?:\d+(?:\.\d*)?|\.\d+))[ \t]+data arrival time",
            section,
            re.MULTILINE,
        )
        if startpoint is None or endpoint is None or slack is None:
            raise ValueError(f"Could not parse the final {name} timing path.")

        paths[name] = {
            "startpoint": startpoint.group(1),
            "endpoint": endpoint.group(1),
            "path_type": path_type,
            "slack_ns": float(slack.group(1)),
            "data_arrival_time_ns": float(arrival.group(1)) if arrival else None,
            "steps": [],
            "source_report": "6_finish.rpt",
        }
    return paths


def load_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def _metric_value(metrics: dict[str, Any], metric_name: str) -> float | None:
    return _number(metrics.get(metric_name))


def _first_metric(
    metrics: dict[str, Any], metric_names: tuple[str, ...]
) -> tuple[float | None, str | None]:
    for metric_name in metric_names:
        value = _metric_value(metrics, metric_name)
        if value is not None:
            return value, metric_name
    return None, None


def summarize_variant(
    variant: str,
    metrics: dict[str, Any],
    setup_paths: list[dict[str, Any]],
    hold_paths: list[dict[str, Any]],
    setup_violations: list[dict[str, Any]],
    hold_violations: list[dict[str, Any]],
    report_directory: Path,
    final_paths: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    values = {
        key: _metric_value(metrics, metric_name)
        for key, metric_name in METRIC_KEYS.items()
    }
    values["area_um2"], area_metric_source = _first_metric(metrics, AREA_METRIC_KEYS)
    congestion_metrics = {
        key: value
        for key, value in metrics.items()
        if ("congestion" in key.lower() or "overflow" in key.lower())
        and isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    }
    setup_wns = values["setup_wns_ns"]
    hold_wns = values["hold_wns_ns"]
    critical_setup_path = (
        final_paths["setup"]
        if final_paths is not None
        else (setup_paths[0] if setup_paths else None)
    )
    critical_hold_path = (
        final_paths["hold"]
        if final_paths is not None
        else (hold_paths[0] if hold_paths else None)
    )

    return {
        "variant": variant,
        "metrics": values,
        "metric_sources": {"area_um2": area_metric_source},
        "congestion_metrics": congestion_metrics,
        "tool_provenance": {
            "openroad_version": metrics.get("run__flow__openroad_version"),
            "openroad_commit": metrics.get("run__flow__openroad_commit"),
            "orfs_commit": metrics.get("run__flow__scripts_commit"),
            "platform_commit": metrics.get("run__flow__platform_commit"),
            "power_units": metrics.get("finish__power__total__units"),
        },
        "setup_status": _violation_status(setup_wns),
        "hold_status": _violation_status(hold_wns),
        "reported_setup_violation_paths": len(setup_violations),
        "reported_hold_violation_paths": len(hold_violations),
        "critical_setup_path": critical_setup_path,
        "critical_hold_path": critical_hold_path,
        "recommendations": recommendations(
            values, critical_setup_path, critical_hold_path
        ),
        "report_directory": str(report_directory),
    }


def _violation_status(wns: float | None) -> str:
    if wns is None:
        return "unknown"
    return "violation" if wns < 0 else "clean"


def recommendations(
    metrics: dict[str, float | None],
    setup_path: dict[str, Any] | None,
    hold_path: dict[str, Any] | None,
) -> list[dict[str, str]]:
    """Generate evidence-linked investigation prompts, not claimed fixes."""
    items = []
    setup_wns = metrics.get("setup_wns_ns")
    hold_wns = metrics.get("hold_wns_ns")

    if setup_wns is None:
        items.append(
            {
                "category": "setup",
                "severity": "unknown",
                "evidence": "The flow did not provide setup WNS.",
                "action": "Check the final timing report, clock definition, and constrained endpoints before drawing a timing conclusion.",
            }
        )
    elif setup_wns < 0:
        path_text = "No critical setup path JSON was available."
        if setup_path:
            path_text = (
                f"Critical reported path: {setup_path['startpoint']} -> "
                f"{setup_path['endpoint']} ({setup_path['slack_ns']} ns slack)."
            )
        items.append(
            {
                "category": "setup",
                "severity": "high",
                "evidence": f"Setup WNS is {setup_wns} ns. {path_text}",
                "action": "Inspect cell versus net delay and logic depth on this constrained path; test balancing, fanout reduction, or cell sizing one change at a time, then re-run equivalence and routed STA.",
            }
        )
    else:
        items.append(
            {
                "category": "setup",
                "severity": "info",
                "evidence": f"Setup WNS is {setup_wns} ns under the recorded constraints.",
                "action": "Do not infer margin at another target frequency; record the SDC and evaluate a tighter clock only as a separate experiment.",
            }
        )

    if hold_wns is None:
        items.append(
            {
                "category": "hold",
                "severity": "unknown",
                "evidence": "The flow did not provide hold WNS.",
                "action": "Confirm min-delay constraints, clock modeling, and the final hold report.",
            }
        )
    elif hold_wns < 0:
        path_text = "No critical hold path JSON was available."
        if hold_path:
            path_text = (
                f"Critical reported path: {hold_path['startpoint']} -> "
                f"{hold_path['endpoint']} ({hold_path['slack_ns']} ns slack)."
            )
        items.append(
            {
                "category": "hold",
                "severity": "high",
                "evidence": f"Hold WNS is {hold_wns} ns. {path_text}",
                "action": "Inspect min-delay paths and clock skew; let the physical flow repair hold, then recheck setup impact and routed reports.",
            }
        )
    else:
        items.append(
            {
                "category": "hold",
                "severity": "info",
                "evidence": f"Hold WNS is {hold_wns} ns under the recorded constraints.",
                "action": "Retain the min-delay report as part of the closure evidence.",
            }
        )

    if metrics.get("power_w") is None:
        items.append(
            {
                "category": "power",
                "severity": "unknown",
                "evidence": "No total-power metric was present in the generated metadata.",
                "action": "Check whether power analysis ran and provide representative switching activity before comparing power.",
            }
        )
    return items


def compare_variants(
    baseline: dict[str, Any], balanced: dict[str, Any]
) -> dict[str, Any]:
    delta: dict[str, float | None] = {}
    for key in ("setup_wns_ns", "hold_wns_ns", "setup_tns_ns", "hold_tns_ns"):
        before = baseline["metrics"].get(key)
        after = balanced["metrics"].get(key)
        delta[f"{key}_delta"] = after - before if before is not None and after is not None else None

    for key in ("area_um2", "power_w"):
        before = baseline["metrics"].get(key)
        after = balanced["metrics"].get(key)
        delta[f"{key}_change_percent"] = (
            ((after - before) / before * 100.0)
            if before is not None and after is not None and before != 0
            else None
        )
    return {
        "baseline": baseline,
        "balanced": balanced,
        "delta_balanced_minus_baseline": delta,
    }
