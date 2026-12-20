#!/usr/bin/env python3
"""Validate uploaded RTL and the supported safe SDC subset."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


IDENTIFIER = r"[A-Za-z_][A-Za-z0-9_]*"
NUMBER = r"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?"
PORT = (
    r"(?:\{" + IDENTIFIER + r"(?:\[(?:[0-9]+|\*|[0-9]+:[0-9]+)\])?\}"
    r"|" + IDENTIFIER + r")"
)
PORT_COLLECTION = r"\[get_ports\s+" + PORT + r"\]"
CLOCK_COLLECTION = r"\[get_clocks\s+" + IDENTIFIER + r"\]"
SDC_PATTERNS = (
    re.compile(
        r"create_clock\s+-name\s+(" + IDENTIFIER + r")\s+-period\s+("
        + NUMBER
        + r")\s+"
        + PORT_COLLECTION
        + r"\Z"
    ),
    re.compile(
        r"set_input_delay\s+("
        + NUMBER
        + r")\s+-clock\s+("
        + IDENTIFIER
        + r")\s+"
        + PORT_COLLECTION
        + r"\Z"
    ),
    re.compile(
        r"set_output_delay\s+("
        + NUMBER
        + r")\s+-clock\s+("
        + IDENTIFIER
        + r")\s+"
        + PORT_COLLECTION
        + r"\Z"
    ),
    re.compile(
        r"set_clock_uncertainty\s+("
        + NUMBER
        + r")\s+"
        + CLOCK_COLLECTION
        + r"\Z"
    ),
    re.compile(r"set_load\s+(" + NUMBER + r")\s+" + PORT_COLLECTION + r"\Z"),
    re.compile(
        r"set_input_transition\s+("
        + NUMBER
        + r")\s+"
        + PORT_COLLECTION
        + r"\Z"
    ),
)
MODULE_PATTERN = re.compile(
    r"(?m)^\s*module\s+(?:automatic\s+)?(" + IDENTIFIER + r")\b"
)
DESIGN_PATTERN = re.compile(IDENTIFIER + r"\Z")
DESIGN_CONFIG_PATTERN = re.compile(
    r"(?m)^export\s+DESIGN_NAME\s*=\s*(" + IDENTIFIER + r")\s*$"
)


def validate_submission(top_module: str, rtl: str, sdc: str) -> None:
    if not DESIGN_PATTERN.fullmatch(top_module) or len(top_module) > 64:
        raise ValueError("Top module must be a Verilog identifier of at most 64 characters.")
    if not rtl.strip():
        raise ValueError("The RTL file is empty.")
    if len(rtl.encode("utf-8")) > 128 * 1024:
        raise ValueError("RTL exceeds the 128 KiB upload limit.")
    if "\x00" in rtl or re.search(r"(?m)^\s*`include\b", rtl):
        raise ValueError("RTL must not contain NUL bytes or external `include files.")
    modules = MODULE_PATTERN.findall(rtl)
    if top_module not in modules:
        raise ValueError(f"Top module {top_module!r} is not declared in the RTL file.")
    validate_sdc(sdc)


def validate_sdc(sdc: str) -> None:
    if not sdc.strip():
        raise ValueError("The SDC file is empty.")
    if len(sdc.encode("utf-8")) > 32 * 1024:
        raise ValueError("SDC exceeds the 32 KiB upload limit.")

    clocks: set[str] = set()
    referenced_clocks: set[str] = set()
    command_count = 0
    for line_number, raw_line in enumerate(sdc.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        command_count += 1
        match = None
        for pattern in SDC_PATTERNS:
            match = pattern.fullmatch(line)
            if match:
                break
        if match is None:
            raise ValueError(
                f"Unsupported SDC syntax on line {line_number}. Allowed commands: "
                "create_clock, set_input_delay, set_output_delay, "
                "set_clock_uncertainty, set_load, and set_input_transition."
            )
        command = line.split(None, 1)[0]
        if command == "create_clock":
            clock_name, period = match.group(1), float(match.group(2))
            if not (float("-inf") < period < float("inf")) or period <= 0:
                raise ValueError(f"Clock period must be positive on SDC line {line_number}.")
            if clock_name in clocks:
                raise ValueError(f"Duplicate clock name {clock_name!r} on SDC line {line_number}.")
            clocks.add(clock_name)
        elif command in {"set_input_delay", "set_output_delay"}:
            delay, clock_name = float(match.group(1)), match.group(2)
            if not (float("-inf") < delay < float("inf")):
                raise ValueError(f"Delay must be finite on SDC line {line_number}.")
            referenced_clocks.add(clock_name)
        else:
            value = float(match.group(1))
            if not (float("-inf") < value < float("inf")):
                raise ValueError(f"Constraint value must be finite on SDC line {line_number}.")
            if command == "set_load" and value < 0:
                raise ValueError(f"Load must not be negative on SDC line {line_number}.")
    if command_count == 0:
        raise ValueError("The SDC file must contain at least one supported constraint.")
    if not clocks:
        raise ValueError("The SDC must define at least one clock with create_clock.")
    undefined = referenced_clocks - clocks
    if undefined:
        raise ValueError("SDC references undefined clock(s): " + ", ".join(sorted(undefined)))


def write_uploaded_design(root: Path, top_module: str, rtl: str, sdc: str) -> None:
    validate_submission(top_module, rtl, sdc)
    (root / "rtl").mkdir(parents=True, exist_ok=True)
    (root / "flow" / "constraints").mkdir(parents=True, exist_ok=True)
    (root / "flow" / "configs").mkdir(parents=True, exist_ok=True)
    (root / "rtl" / "uploaded.v").write_text(rtl, encoding="utf-8", newline="\n")
    (root / "flow" / "constraints" / "uploaded.sdc").write_text(
        sdc, encoding="utf-8", newline="\n"
    )
    config = f"""PROJECT_ROOT ?= $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)

export DESIGN_NAME = {top_module}
export DESIGN_NICKNAME = uploaded_design
export PLATFORM = sky130hd
export VERILOG_FILES = $(PROJECT_ROOT)/rtl/uploaded.v
export SDC_FILE = $(PROJECT_ROOT)/flow/constraints/uploaded.sdc
export POST_DETAIL_ROUTE_TCL = $(PROJECT_ROOT)/scripts/sta_reports.tcl
export DIE_AREA = 0 0 120 120
export CORE_AREA = 10 10 110 110
export PLACE_DENSITY = 0.35
"""
    (root / "flow" / "configs" / "uploaded.mk").write_text(
        config, encoding="utf-8", newline="\n"
    )


def validate_files(rtl_path: Path, sdc_path: Path, config_path: Path) -> None:
    rtl = rtl_path.read_text(encoding="utf-8")
    sdc = sdc_path.read_text(encoding="utf-8")
    config = config_path.read_text(encoding="utf-8")
    match = DESIGN_CONFIG_PATTERN.search(config)
    if match is None:
        raise ValueError(f"DESIGN_NAME is missing or invalid in {config_path}.")
    validate_submission(match.group(1), rtl, sdc)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate", action="store_true", help="Validate the upload files and config")
    parser.add_argument("--rtl", type=Path, help="Uploaded Verilog file")
    parser.add_argument("--sdc", type=Path, help="Uploaded SDC file")
    parser.add_argument("--config", type=Path, help="Uploaded ORFS config")
    args = parser.parse_args()
    if not args.validate or not args.rtl or not args.sdc or not args.config:
        parser.error("--validate, --rtl, --sdc, and --config are required.")
    try:
        validate_files(args.rtl, args.sdc, args.config)
    except (OSError, UnicodeError, ValueError) as error:
        print(f"Upload validation failed: {error}", file=sys.stderr)
        return 1
    print("Uploaded RTL, ORFS top module, and safe SDC constraints validated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
