# Interview preparation

## Resume bullets

Use the first bullet as written only after completing a real ORFS run. Add numeric claims only from retained tool reports.

- Built a Python-driven RTL-to-GDSII experiment using Yosys, OpenROAD Flow Scripts, OpenSTA and the SKY130HD platform to compare equivalent arithmetic RTL structures.
- Automated extraction of setup/hold WNS and TNS, routed critical paths, standard-cell area and available power metrics into JSON reports and a local dashboard.
- Added an equivalence testbench, low-resource serial flow controls, and evidence-linked timing recommendations; documented that suggested changes are hypotheses pending rerun.
- **Measured result (fill only from your run):** `[baseline -> candidate]`, with tool/PDK revision, SDC, and exact metric values linked to archived reports.

## Questions and answers

### 1. What is the difference between setup and hold?

Setup is a maximum-delay check: data must reach the capture register early enough before its active clock edge. Hold is a minimum-delay check: data must remain stable long enough after the capture edge. Setup fixes often shorten logic or improve drive; hold fixes commonly add delay or adjust clocking, so both need rechecking after physical optimization.

### 2. Define WNS and TNS.

WNS is the worst slack among the analyzed checks. TNS accumulates negative slack across violating endpoints. WNS highlights the single worst endpoint; TNS indicates the broader amount of timing debt. Neither is meaningful without valid clocks, I/O constraints and analyzed corners.

### 3. Why change the adder expression?

The balanced tree is a controlled structural hypothesis: it reduces serial operator dependency at the RTL level while preserving the same one-cycle output. Synthesis may flatten or recanonicalize both forms, so only mapped and routed timing/area reports can establish whether it mattered.

### 4. Why is the result measured after routing?

Placement and routing introduce physical wire parasitics and clock-tree effects that synthesis-only timing cannot fully represent. Post-route timing is more representative for this exercise, although signoff still depends on qualified corners, extraction, constraints, variation and methodology.

### 5. Why check hold after improving setup?

Changes to logic depth, cell sizing and clock distribution alter minimum delay and skew as well as maximum delay. A path can become faster enough to fail hold even while setup improves. Closure requires both checks to pass at the relevant corners.

### 6. What does SKY130 mean here?

SKY130 is an open PDK used for education and open-source ASIC flows. The platform supplies technology and standard-cell views needed by synthesis and physical implementation. This demo does not represent a Qualcomm, Synopsys, Infineon or Power Integrations production process or signoff environment.

### 7. Is the recommendation engine machine learning?

No. It is a transparent rules engine that maps measured slack and path data to investigation steps. The “AI-assisted” title describes a framework intended for evidence-based optimization assistance; this prototype does not claim model training or autonomous RTL transformation.

### 8. How is the EDA flow run without installing tools locally?

GitHub Actions runs the project in a digest-pinned official ORFS Linux container. That environment provides Yosys, OpenROAD/OpenSTA and SKY130HD; the Windows host does not install them. Pushes to the repair branch trigger the workflow automatically; it also supports manual dispatch, serializes the two variants, caps CPU and runtime, and uploads reports with a short retention period.

### 9. What would you improve next?

Add controlled parameter sweeps with immutable run manifests, equivalence checking for each candidate, multiple corners, realistic VCD/SAIF activity, richer path-step classification and a Pareto view of timing versus area and power. Each extension should preserve raw tool reports and avoid changing constraints to manufacture a better result.

### 10. How do you know results are comparable?

Record and hold constant the RTL interface/behavior, SDC, PDK and corner, ORFS/tool versions and flow settings. The runner uses the same design constraints and sequentially runs both variants. A production-quality study should archive hashes of all inputs and the complete tool configuration.

### 11. What is not covered?

This project is not signoff: it does not set up multi-mode/multi-corner analysis, manufacturing variation, IR drop, electromigration, antenna waiver review, DFT, or a calibrated activity model. The Yosys equivalence check covers the included design variants, not arbitrary future candidates. Its results are educational and scoped to the pinned open-source flow.
