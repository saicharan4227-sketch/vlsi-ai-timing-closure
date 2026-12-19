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
import tempfile
import time
import webbrowser
from pathlib import Path
from typing import Any

if __package__:
    from .analysis import (
        compare_variants,
        load_json,
        parse_final_timing_paths,
        parse_paths,
        summarize_variant,
    )
else:
    from analysis import (
        compare_variants,
        load_json,
        parse_final_timing_paths,
        parse_paths,
        summarize_variant,
    )


ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ("baseline", "balanced")
NICKNAMES = {
    "baseline": "timing_demo_baseline",
    "balanced": "timing_demo_balanced",
    "uploaded": "uploaded_design",
}
CONFIG_FILES = {
    "baseline": "flow/configs/baseline.mk",
    "balanced": "flow/configs/balanced.mk",
    "uploaded": "flow/configs/uploaded.mk",
}
RTL_FILES = {
    "baseline": "rtl/baseline.v",
    "balanced": "rtl/balanced.v",
    "uploaded": "rtl/uploaded.v",
}
SDC_FILES = {
    "baseline": "flow/constraints/timing_demo.sdc",
    "balanced": "flow/constraints/timing_demo.sdc",
    "uploaded": "flow/constraints/uploaded.sdc",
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
    home: Path | None = None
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

    for env_name in ("PROJECT_WORKSPACE", "PROJECT_ROOT"):
        value = os.environ.get(env_name)
        if value and Path(value).expanduser().resolve() != ROOT:
            print(f"{env_name}={value!r} does not match project root {ROOT}")
            missing.append(f"{env_name} path mismatch")

    required_inputs = [
        ROOT / "rtl" / "baseline.v",
        ROOT / "rtl" / "balanced.v",
        ROOT / "flow" / "configs" / "baseline.mk",
        ROOT / "flow" / "configs" / "balanced.mk",
        ROOT / "flow" / "constraints" / "timing_demo.sdc",
        ROOT / "scripts" / "sta_reports.tcl",
    ]
    if (ROOT / CONFIG_FILES["uploaded"]).exists():
        required_inputs.extend(
            (
                ROOT / RTL_FILES["uploaded"],
                ROOT / SDC_FILES["uploaded"],
                ROOT / CONFIG_FILES["uploaded"],
                ROOT / "scripts" / "upload_inputs.py",
            )
        )
    for path in required_inputs:
        if not path.is_file():
            print(f"Project input missing: {path}")
            missing.append(f"project input {path.relative_to(ROOT)}")

    if home is not None:
        required_platform_files = (
            home / "flow" / "platforms" / "sky130hd" / "config.mk",
            home / "flow" / "platforms" / "sky130hd" / "lef" / "sky130_fd_sc_hd_merged.lef",
        )
        for path in required_platform_files:
            if not path.is_file():
                print(f"SKY130HD platform file missing: {path}")
                missing.append(f"SKY130HD platform file {path}")
        for command in ("yosys", "openroad"):
            location = shutil.which(command)
            if location is None:
                continue
            tool_path = Path(location).resolve()
            try:
                tool_path.relative_to(home)
            except ValueError:
                print(f"{command} resolves outside the selected ORFS checkout: {tool_path}")
                missing.append(f"{command} path outside ORFS checkout")

    results_dir = ROOT / "results"
    if not results_dir.is_dir():
        print(f"Project results directory missing: {results_dir}")
        missing.append("project results directory")
    else:
        try:
            with tempfile.TemporaryFile(dir=results_dir):
                pass
        except OSError as error:
            print(f"Project results directory is not writable: {error}")
            missing.append("writable project results directory")

    for command in ("make", "yosys", "openroad", "sta", "iverilog", "vvp"):
        location = shutil.which(command)
        print(f"{command}: {location or ('not installed' if command in ('sta', 'iverilog', 'vvp') else 'MISSING')}")
    print("Note: standalone sta is optional; the routed report hook uses OpenROAD's integrated OpenSTA engine.")
    for command, argument in (("yosys", "-V"), ("openroad", "-version")):
        if shutil.which(command) is None:
            continue
        try:
            print(f"{command} version: {_tool_version(command, argument)}")
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            print(f"{command} version probe failed: {error}")
            missing.append(f"{command} version probe")
    if missing:
        print("Flow unavailable: " + ", ".join(missing))
        return 1
    print("EDA runner, project paths, writable results directory, and SKY130HD files are available.")
    return 0


def _run_make(flow_dir: Path, config: Path, cores: int, target: str) -> None:
    env = os.environ.copy()
    env["PROJECT_ROOT"] = str(ROOT)
    env["NUM_CORES"] = str(cores)
    command = [
        "make",
        "-C",
        str(flow_dir),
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
    rtl = ROOT / RTL_FILES[variant]
    shared = [
        ROOT / SDC_FILES[variant],
        ROOT / "scripts" / "sta_reports.tcl",
        config,
        rtl,
    ]
    if variant == "uploaded":
        shared.append(ROOT / "scripts" / "upload_inputs.py")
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
    lines = result.stdout.strip().splitlines()
    if not lines:
        raise ValueError(f"{command} {argument} produced no version output")
    return lines[0]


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
        "final timing report": reports / "6_finish.rpt",
    }
    missing = []
    for label, path in required.items():
        if not path.is_file():
            missing.append(f"{label} is missing: {path}")
        elif path.stat().st_size == 0:
            missing.append(f"{label} is empty: {path}")
    if missing:
        raise FileNotFoundError("Required flow outputs are missing:\n" + "\n".join(missing))
    metrics = load_json(required["metadata"])
    final_paths = parse_final_timing_paths(
        required["final timing report"].read_text(encoding="utf-8")
    )
    for path_name, metric_name in (
        ("setup", "finish__timing__setup__ws"),
        ("hold", "finish__timing__hold__ws"),
    ):
        metric = metrics.get(metric_name)
        if isinstance(metric, (int, float)) and not isinstance(metric, bool):
            report_slack = final_paths[path_name]["slack_ns"]
            if abs(report_slack - float(metric)) > 0.0051:
                raise ValueError(
                    f"Final {path_name} path slack {report_slack} ns does not match "
                    f"ORFS WNS {metric} ns."
                )
            final_paths[path_name]["slack_ns"] = float(metric)
    summary = summarize_variant(
        variant,
        metrics,
        parse_paths(load_json(required["setup critical path"])),
        parse_paths(load_json(required["hold critical path"])),
        parse_paths(load_json(required["setup violations"])),
        parse_paths(load_json(required["hold violations"])),
        reports,
        final_paths=final_paths,
    )
    if variant == "uploaded":
        for line in (ROOT / CONFIG_FILES[variant]).read_text(encoding="utf-8").splitlines():
            if line.startswith("export DESIGN_NAME = "):
                summary["design_name"] = line.partition("=")[2].strip()
                break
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
    for filename in ("6_final.gds", "6_final.def", "6_final.spef"):
        source = flow_results / filename
        if not source.is_file() or source.stat().st_size == 0:
            raise FileNotFoundError(f"ORFS final layout file is missing or empty: {source}")
        shutil.copy2(source, output_results / filename)

    summary["report_directory"] = f"results/variants/{variant}/reports"
    summary["logs_directory"] = f"results/variants/{variant}/logs"
    summary["gds_file"] = f"results/variants/{variant}/results/6_final.gds"
    summary["def_file"] = f"results/variants/{variant}/results/6_final.def"
    summary["spef_file"] = f"results/variants/{variant}/results/6_final.spef"


def _archive_diagnostics(flow_home: Path, variant: str, error: Exception) -> None:
    nickname = NICKNAMES[variant]
    diagnostic_root = ROOT / "results" / "diagnostics" / variant
    diagnostic_root.mkdir(parents=True, exist_ok=True)
    (diagnostic_root / "failure.txt").write_text(
        f"{type(error).__name__}: {error}\n",
        encoding="utf-8",
    )

    sources = {
        "logs": flow_home / "flow" / "logs" / "sky130hd" / nickname / "base",
        "reports": flow_home / "flow" / "reports" / "sky130hd" / nickname / "base",
        "results": flow_home / "flow" / "results" / "sky130hd" / nickname / "base",
    }
    for label, source in sources.items():
        if source.is_dir():
            shutil.copytree(source, diagnostic_root / label, dirs_exist_ok=True)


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
        try:
            _run_make(flow, config, args.cores, "finish")
            _run_make(flow, config, args.cores, "metadata-generate")
            measured[variant] = _load_variant(home, variant)
            measured[variant]["input_sha256"] = _input_hashes(variant)
            _archive_variant(home, variant, measured[variant])
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            _archive_diagnostics(home, variant, error)
            raise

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
    selection.add_argument(
        "--variant",
        choices=tuple(CONFIG_FILES),
        help="Run one design (including an uploaded design when its config is present)",
    )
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
