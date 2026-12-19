PROJECT_ROOT ?= $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)

export DESIGN_NAME = timing_demo_balanced
export DESIGN_NICKNAME = timing_demo_balanced
export PLATFORM = sky130hd
export VERILOG_FILES = $(PROJECT_ROOT)/rtl/balanced.v
export SDC_FILE = $(PROJECT_ROOT)/flow/constraints/timing_demo.sdc
export POST_DETAIL_ROUTE_TCL = $(PROJECT_ROOT)/scripts/sta_reports.tcl
export DIE_AREA = 0 0 120 120
export CORE_AREA = 10 10 110 110
export PLACE_DENSITY = 0.35
