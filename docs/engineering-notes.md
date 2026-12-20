# Engineering notes

## What this experiment is designed to teach

The design keeps the interface, cycle latency, reset behavior and arithmetic function constant while changing only the expression structure. The baseline uses a left-associated chain of additions; the candidate forms two pair sums and then combines them. A balanced operator tree can reduce dependent arithmetic depth in some synthesis/mapping flows. It can also map identically, increase area, or move the critical path elsewhere. The routed reports, not the source-code appearance, decide whether it helped.

## Timing analysis

- **Setup / max-delay:** data launched by a clock edge must reach the capture point before its required setup time. Negative setup slack indicates a timing failure for that constrained path.
- **Hold / min-delay:** data must not arrive too soon after the capture edge. Negative hold slack indicates a min-delay failure. A setup improvement can make hold harder; both checks are retained.
- **WNS:** the worst slack across the checks reported by the flow. It describes the worst constrained endpoint, not the number of failures.
- **TNS:** the sum of negative slack over violating endpoints as calculated by the flow. It is not interchangeable with WNS.
- **Critical path:** the most negative (or least positive) path reported by OpenSTA for the requested path type. The runner also records the startpoint and endpoint for review.
- **Reported violating paths:** paths OpenSTA emitted under the configured report cap. This count is intentionally named “reported”; it should not be called a complete violation count if the cap was reached.
- **JSON time units:** OpenSTA's machine-readable path report expresses timing values in seconds. The parser converts path slack, arrival time and per-step arrival values to ns; ORFS summary metrics are retained in the flow's reported ns units.

## Physical design and reproducibility

Yosys synthesizes RTL to a mapped netlist. ORFS performs floorplanning, placement, clock-tree synthesis, routing, extraction/timing analysis and GDS generation for its selected platform. The custom post-detail-route hook captures detailed OpenSTA paths and area/power reports; final WNS/TNS and critical-path endpoints/slack come from ORFS `6_finish.rpt` and metadata after final extraction. The summary checks the report's rounded slack against full-precision metadata. Compare variants only with the same ORFS revision, PDK/corner, constraints, flow settings and host resource limits.

The checked-in GitHub Actions workflow runs the tools in the official ORFS container pinned by its Linux/amd64 image digest. The container contains ORFS, Yosys, OpenROAD/OpenSTA and the SKY130HD platform views, so no EDA packages are installed on the Windows host. It runs one design after the other with `NUM_CORES=2`, caps a job at 90 minutes, and retains artifacts for seven days. Pushes to `repair/**` branches run automatically; manual dispatch is also available.

The runner archives final GDSII/DEF/SPEF, stage reports and logs alongside metadata, tool provenance and SHA-256 hashes of the RTL/configuration/constraints/report hook. The post-detail-route Tcl hook produces detailed path JSON plus area, power and explicit `report_congestion` outputs; the runner rejects empty required reports and layout files. Final critical-path summary values are reconciled to `6_finish.rpt` and final metadata. If a variant fails, the runner copies any partial ORFS logs, reports and results into the downloadable diagnostics artifact before propagating the error. The comparison graph uses metadata values; the layout SVG uses final DEF locations and macro dimensions from the SKY130HD merged LEF. The SVG is a placement visualization, not a GDS renderer or routed-metal view.

Preserve the downloaded artifact and workflow run URL with any result you plan to discuss. Pinning the container improves repeatability but does not make results interchangeable across different SDCs, flow settings, PDK contents or host resources.

## Constraints and limitations

The 10 ns clock and I/O delays are deliberately simple exercise constraints. They are not derived from an external interface specification. Review unconstrained paths and check the ORFS setup log before trusting the WNS/TNS values. A clean number under incomplete constraints is not evidence of timing closure.

The flow requests `report_power`, but meaningful dynamic power requires realistic activity annotation and suitable libraries/corners. No VCD-based activity annotation is configured by default. Reported power must be identified as the tool's estimate under its actual activity assumptions; do not make product-level power claims from this default demo.

Global-route congestion is presented only when an actual numeric congestion/overflow metric exists in ORFS metadata. The raw report is verified and archived from the ORFS global-route stage. The generated plots do not turn a missing metric into zero and do not infer congestion from cell density.

The recommendations are deterministic rules driven by measured WNS and path endpoints. They do not train a model, rewrite RTL, or promise improvement. This is deliberately safer for a student project than an opaque “AI optimizer” that changes timing constraints or claims gains without a fresh EDA run.

## Adding a new candidate

1. Preserve the top-level interface and cycle-level behavior.
2. Add a dedicated source/config variant and equivalence test.
3. Run the same SDC, platform, flow version and serial core limit.
4. Review the worst setup and hold paths plus TNS, area, power assumptions and DRC/route status.
5. Keep the candidate only if the measured trade-off is acceptable and the functional test passes.
