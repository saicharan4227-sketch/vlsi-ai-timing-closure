#!/usr/bin/env python3
"""Run the small ORFS experiment, analyze real outputs, or serve its dashboard."""

from __future__ import annotations

import argparse
import hashlib
import http.server
import json
import os
import platform
import shutil
import socketserver
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any

if __package__:
    from .analysis import compare_variants, load_json, parse_paths, summarize_variant
else:
    from analysis import compare_variants, load_json, parse_paths, summarize_variant


ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ("baseline", "balanced")
NICKNAMES = {
    "baseline": "timing_demo_baseline",
    "balanced": "timing_demo_balanced",
}
CONFIG_FILES = {
    "baseline": "flow/configs/baseline.mk",
    "balanced": "flow/configs/balanced.mk",
}


def _flow_home(value: str | None) -> Path:
    candidate = value or os.environ.get("OPENROAD_FLOW_HOME")
    if not candidate:
        raise ValueError("Provide --orfs-dir or set OPENROAD_FLOW_HOME.")
    flow_home = Path(candidate).expanduser().resolve()
    if not (flow_home / "flow" / "Makefile").is_file():
        raise FileNotFoundError(f"ORFS flow/Makefile not found under {flow_home}")
    return flow_home


def _check_tools() -> list[str]:
    missing = []
    if platform.system() != "Linux":
        missing.append("Linux host (use WSL2 Ubuntu on Windows)")
    for command in ("make", "yosys", "openroad"):
        if shutil.which(command) is None:
            missing.append(command)
    return missing


def command_doctor(args: argparse.Namespace) -> int:
    print(f"Host: {platform.platform()}")
    print(f"Python: {sys.version.split()[0]}")
    missing = _check_tools()
    if args.orfs_dir:
        try:
            home = _flow_home(args.orfs_dir)
            print(f"ORFS checkout: {home}")
        except (ValueError, FileNotFoundError) as error:
            print(f"ORFS: {error}")
            missing.append("valid ORFS checkout")
    elif os.environ.get("OPENROAD_FLOW_HOME"):
        try:
            home = _flow_home(None)
            print(f"ORFS checkout: {home}")
        except (ValueError, FileNotFoundError) as error:
            print(f"ORFS: {error}")
            missing.append("valid ORFS checkout")
    else:
        print("ORFS checkout: not configured")
        missing.append("ORFS checkout (set OPENROAD_FLOW_HOME or pass --orfs-dir)")

    for command in ("make", "yosys", "openroad", "sta", "iverilog", "vvp"):
        location = shutil.which(command)
        print(f"{command}: {location or ('not installed' if command in ('sta', 'iverilog', 'vvp') else 'MISSING')}")
    print("Note: standalone sta is optional; the routed report hook uses OpenROAD's integrated OpenSTA engine.")
    if missing:
        print("Flow unavailable: " + ", ".join(missing))
        return 1
    print("EDA runner prerequisites found. SKY130HD files are checked by ORFS during the run.")
    return 0


def _run_make(flow_home: Path, config: Path, cores: int, target: str) -> None:
    env = os.environ.copy()
    env["PROJECT_ROOT"] = str(ROOT)
    env["NUM_CORES"] = str(cores)
    command = [
        "make",
        "-C",
        str(flow_home / "flow"),
        f"DESIGN_CONFIG={config}",
        f"NUM_CORES={cores}",
        target,
    ]
    print("+ " + " ".join(command), flush=True)
    subprocess.run(command, env=env, check=True)


def _report_directory(flow_home: Path, nickname: str) -> Path:
    expected = flow_home / "flow" / "reports" / "sky130hd" / nickname / "base"
    if not expected.is_dir():
        raise FileNotFoundError(f"Expected ORFS report directory was not produced: {expected}")
    return expected


def _gds_file(flow_home: Path, nickname: str) -> Path:
    gds = flow_home / "flow" / "results" / "sky130hd" / nickname / "base" / "6_final.gds"
    if not gds.is_file():
        raise FileNotFoundError(f"Final GDSII was not produced by ORFS: {gds}")
    return gds


def _input_hashes(variant: str) -> dict[str, str]:
    config = ROOT / CONFIG_FILES[variant]
    rtl = ROOT / "rtl" / f"{variant}.v"
    shared = [
        ROOT / "flow" / "constraints" / "timing_demo.sdc",
        ROOT / "scripts" / "sta_reports.tcl",
        config,
        rtl,
    ]
    hashes = {}
    for path in shared:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        hashes[str(path.relative_to(ROOT)).replace("\\", "/")] = digest.hexdigest()
    return hashes


def _tool_version(command: str, argument: str) -> str:
    result = subprocess.run(
        [command, argument],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return result.stdout.strip().splitlines()[0]


def _load_variant(flow_home: Path, variant: str) -> dict[str, Any]:
    reports = _report_directory(flow_home, NICKNAMES[variant])
    gds = _gds_file(flow_home, NICKNAMES[variant])
    required = {
        "metadata": reports / "metadata.json",
        "setup critical path": reports / "setup_critical.json",
        "hold critical path": reports / "hold_critical.json",
        "setup violations": reports / "setup_violations.json",
        "hold violations": reports / "hold_violations.json",
        "congestion report": reports / "congestion.rpt",
    }
    missing = [f"{label}: {path}" for label, path in required.items() if not path.is_file()]
    if missing:
        raise FileNotFoundError("Required flow outputs are missing:\n" + "\n".join(missing))
    metrics = load_json(required["metadata"])
    summary = summarize_variant(
        variant,
        metrics,
        parse_paths(load_json(required["setup critical path"])),
        parse_paths(load_json(required["hold critical path"])),
        parse_paths(load_json(required["setup violations"])),
        parse_paths(load_json(required["hold violations"])),
        reports,
    )
    summary["gds_file"] = str(gds)
    return summary


def _archive_variant(flow_home: Path, variant: str, summary: dict[str, Any]) -> None:
    nickname = NICKNAMES[variant]
    archive = ROOT / "results" / "variants" / variant
    sources = {
        "reports": _report_directory(flow_home, nickname),
        "logs": flow_home / "flow" / "logs" / "sky130hd" / nickname / "base",
    }
    for label, source in sources.items():
        if not source.is_dir():
            raise FileNotFoundError(f"ORFS did not produce the {label} directory: {source}")
        shutil.copytree(source, archive / label, dirs_exist_ok=True)

    flow_results = flow_home / "flow" / "results" / "sky130hd" / nickname / "base"
    output_results = archive / "results"
    output_results.mkdir(parents=True, exist_ok=True)
    for filename in ("6_final.gds", "6_final.def"):
        source = flow_results / filename
        if not source.is_file():
            raise FileNotFoundError(f"ORFS final layout file is missing: {source}")
        shutil.copy2(source, output_results / filename)

    summary["report_directory"] = f"results/variants/{variant}/reports"
    summary["logs_directory"] = f"results/variants/{variant}/logs"
    summary["gds_file"] = f"results/variants/{variant}/results/6_final.gds"
    summary["def_file"] = f"results/variants/{variant}/results/6_final.def"


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, allow_nan=False)
        handle.write("\n")


def command_run(args: argparse.Namespace) -> int:
    if platform.system() != "Linux":
        print("ORFS execution requires Linux; run this command inside WSL2 Ubuntu.")
        return 2
    missing = _check_tools()
    if missing:
        print("Missing prerequisites: " + ", ".join(missing))
        return 2
    home = _flow_home(args.orfs_dir)
    flow = home / "flow"
    platform_config = flow / "platforms" / "sky130hd" / "config.mk"
    if not platform_config.is_file():
        raise FileNotFoundError(f"ORFS SKY130HD platform config not found: {platform_config}")

    selected = list(VARIANTS) if args.all else [args.variant]
    measured = {}
    for variant in selected:
        config = (ROOT / CONFIG_FILES[variant]).resolve()
        if not config.is_file():
            raise FileNotFoundError(f"Project flow configuration not found: {config}")
        print(f"\n=== Running {variant} (serial, {args.cores} core(s)) ===", flush=True)
        _run_make(flow, config, args.cores, "finish")
        _run_make(flow, config, args.cores, "metadata-generate")
        measured[variant] = _load_variant(home, variant)
        measured[variant]["input_sha256"] = _input_hashes(variant)
        _archive_variant(home, variant, measured[variant])

    run_info = {
        "run_id": time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()),
        "platform": "sky130hd",
        "core_limit": args.cores,
        "tool_versions": {
            "yosys": _tool_version("yosys", "-V"),
            "openroad": _tool_version("openroad", "-version"),
        },
        "results_are_tool_generated": True,
    }
    if args.all:
        report = compare_variants(measured["baseline"], measured["balanced"])
        report["run"] = run_info
        output = ROOT / "results" / "summary.json"
        _write_json(output, report)
        print(f"\nMeasured comparison written to {output}")
    else:
        output = ROOT / "results" / f"{args.variant}.json"
        _write_json(output, {"run": run_info, "design": measured[args.variant]})
        print(f"\nMeasured single-design report written to {output}")
    return 0


class _QuietTCPServer(socketserver.TCPServer):
    allow_reuse_address = True


def command_serve(args: argparse.Namespace) -> int:
    handler = lambda *handler_args, **handler_kwargs: http.server.SimpleHTTPRequestHandler(
        *handler_args, directory=str(ROOT), **handler_kwargs
    )
    try:
        server = _QuietTCPServer((args.host, args.port), handler)
    except OSError as error:
        print(f"Could not start dashboard server: {error}")
        return 2
    url = f"http://{args.host}:{args.port}/dashboard/"
    print(f"Dashboard: {url} (Ctrl+C to stop)", flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard server stopped.")
    finally:
        server.server_close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    doctor = commands.add_parser("doctor", help="Inspect host and EDA prerequisites")
    doctor.add_argument("--orfs-dir", help="OpenROAD-flow-scripts checkout")
    doctor.set_defaults(func=command_doctor)

    run = commands.add_parser("run", help="Run one or both ORFS design variants")
    selection = run.add_mutually_exclusive_group(required=True)
    selection.add_argument("--all", action="store_true", help="Run baseline and balanced sequentially")
    selection.add_argument("--variant", choices=VARIANTS, help="Run a single design")
    run.add_argument("--orfs-dir", help="OpenROAD-flow-scripts checkout (or set OPENROAD_FLOW_HOME)")
    run.add_argument("--cores", type=int, default=2, choices=range(1, 3), help="OpenROAD core limit (default: 2)")
    run.set_defaults(func=command_run)

    serve = commands.add_parser("serve", help="Serve the local dashboard")
    serve.add_argument("--host", default="127.0.0.1", help="Bind address (default: loopback only)")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--open", action="store_true", help="Open the dashboard in a browser")
    serve.set_defaults(func=command_serve)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return args.func(args)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
