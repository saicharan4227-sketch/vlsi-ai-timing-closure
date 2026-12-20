# AI-Assisted Timing Closure and PPA Optimization Framework for VLSI Physical Design

A compact, reproducible RTL-to-GDSII learning project for exploring timing closure with open-source EDA. It compares two functionally equivalent RTL implementations, runs OpenROAD Flow Scripts (ORFS) on a GitHub-hosted Linux runner inside a pinned official ORFS container, captures OpenSTA timing paths and ORFS metrics, and packages a self-contained dashboard and design artifacts for download.

> **Measurement policy:** This repository does not ship sample timing or PPA results. Reports are generated only by the EDA tools. If tools are missing or a flow fails, the project reports that fact; it never substitutes illustrative numbers for tool output.

## Status and roadmap

| Milestone | Scope | Status |
|---|---|---|
| 1. Working prototype | Equivalent 16-bit arithmetic RTL variants, SDC constraints, OpenROAD report hook, metrics parser, recommendation rules, dashboard, Python and RTL tests | Implemented; Python tests run locally |
| 2. Cloud RTL-to-GDSII | GitHub Actions runner with pinned ORFS/OpenROAD/Yosys/OpenSTA/SKY130HD container | Workflow implemented; requires a GitHub repository and authorized workflow run |
| 3. Timing closure analysis | Setup/hold WNS and TNS, reported violating paths, critical paths, area/power, design-to-design comparison | Automated from actual run artifacts |
| 4. Iteration and validation | Review timing/area trade-offs, change RTL or flow settings, re-run, archive exact tool versions and source | Cloud workflow packages artifacts; no improvement is assumed in advance |

This is a small educational block, not a production signoff flow. The balanced expression is a hypothesis to test, not a guaranteed PPA win: synthesis may canonicalize both versions to the same implementation.

## Architecture

```mermaid
flowchart LR
  SRC[Project RTL and constraints] --> GH[GitHub Actions]
  GH --> IMG[Pinned official ORFS Linux container]
  IMG --> Y[Yosys synthesis]
  PDK[Bundled SKY130HD platform] --> O[OpenROAD physical design]
  Y --> O
  O --> G[GDSII and routed DEF]
  O --> S[Integrated OpenSTA]
  S --> J[Setup / hold paths and congestion]
  O --> M[ORFS timing, area and power metrics]
  J --> A[Python analysis and recommendations]
  M --> A
  A --> R[Measured JSON, Markdown and SVG]
  R --> D[Downloadable self-contained dashboard]
```

The cloud job uses OpenSTA through OpenROAD's integrated timing engine after detailed routing. `scripts/sta_reports.tcl` captures worst setup/hold paths, negative-slack paths, area and power reports, and explicitly runs `report_congestion` to create the raw congestion report. `metadata-generate` collects flow metrics without calling the upstream optional online QoR-check target. `scripts/render_artifacts.py` creates visualizations and a static dashboard using the actual run outputs.

## Prototype design

Both modules compute `a + b + c + d` into an 18-bit register on the same rising edge, with the same active-low synchronous reset:

- `rtl/baseline.v`: left-associated expression.
- `rtl/balanced.v`: two pairwise additions followed by a final addition.

The SDC sets a 10 ns clock plus input/output delays and output load. These are **demo constraints**, not a claim about a real product. A more aggressive clock target or realistic I/O environment should be introduced as a separate experiment and recorded with the results.

## Cloud execution (no laptop installs)

No WSL, Ubuntu, Docker, virtual machine, EDA tool or Python package is installed on the Windows host. The project workflow runs the open-source EDA toolchain exclusively inside the official, pinned Linux ORFS container on a GitHub-hosted runner:

- Image: `openroad/orfs@sha256:2e177cf6c7f093469247381bef02e71e34ee0943314cc555cc07ee835fd9dc46` (Linux/amd64, ORFS `26Q4-803-g11b9bde20`, 1.63 GB compressed; verified from Docker Hub on 2026-12-19).
- Tools/platform: Yosys, OpenROAD with integrated OpenSTA, the ORFS flow, and the bundled SKY130HD platform.
- Resource cap: one serial job, at most two CPU cores, and a 90-minute job timeout.
- Trigger: pushes to `repair/**` and `upload/**` branches and manual `workflow_dispatch`; no scheduled runs are enabled.
- Artifact retention: 7 days to limit storage use. No package cache or self-hosted runner is configured.

The workflow is [.github/workflows/ppa.yml](.github/workflows/ppa.yml). After the project is in an authorized GitHub repository, open **Actions → Cloud RTL-to-GDSII PPA → Run workflow**. The job checks Python tests and RTL equivalence, runs both full RTL-to-GDSII variants serially, validates their final GDSII/DEF, generates reports, and uploads a `sky130hd-ppa-<run>` artifact. Extract the artifact to get `results/dashboard.html`, SVG graphs/layout views, GDSII/DEF, metadata, logs, and reports.

GitHub usage allowances depend on repository visibility and the signed-in account plan. This workflow does not query private billing/quota data and cannot guarantee remaining minutes; check the account's Actions usage before dispatching. Manual-only triggering, bounded runtime, and short artifact retention are intended to avoid unnecessary resource use. No paid runner, paid container registry, or paid service is used.

The workflow does not publish to GitHub Pages. The downloaded `results/dashboard.html` contains the measured report and opens directly in a browser. The source dashboard also has an upload form; to submit a design, run its local Python-standard-library bridge as described below.

## Upload a new design from the dashboard

From a clean checkout of the authorized repository on the `repair/ci-hardening` branch, start the loopback-only dashboard and authenticated upload bridge:

```powershell
python scripts/upload_server.py --open
```

In the dashboard's **Run a new RTL design** panel, enter the top-level module, choose one `.v` Verilog file and one `.sdc` file, then confirm the publication notice and select **Submit to cloud EDA**. The bridge uses the existing Git and authenticated `gh` CLI; it does not put a GitHub token in browser JavaScript or install packages. It validates the files, creates a dedicated `upload/<module>-<id>` branch, and pushes it. The `upload/**` workflow trigger then runs the full ORFS `finish` flow in the pinned cloud container and packages the actual GDSII, DEF, SPEF, timing/area/power/congestion reports, logs, placement SVG, and single-design dashboard. The page links to the Actions run; download its artifact to inspect the measured outputs.

**Public-repository warning:** uploaded RTL, SDC, and generated artifacts are pushed to this public repository and processed by GitHub Actions. Do not upload proprietary, confidential, credential-bearing, or otherwise restricted designs. The UI requires explicit publication consent. The upload SDC validator accepts only single-line `create_clock`, `set_input_delay`, `set_output_delay`, `set_clock_uncertainty`, `set_load`, and `set_input_transition` constraints using static port/clock collections; arbitrary Tcl and external RTL includes are rejected.

The uploaded-design run performs synthesis and physical optimization through ORFS and reports evidence-based recommendations. It does **not** invent a before/after RTL comparison or claim an RTL transformation; for a measured optimization comparison, make and formally verify a separate candidate RTL revision, then run the baseline/balanced comparison flow.

## Windows installer

The project provides a small Windows self-extracting installer at [dist/VLSI-AI-Timing-Closure-Setup.exe](dist/VLSI-AI-Timing-Closure-Setup.exe). It installs a clean checkout of the public `repair/ci-hardening` branch into `%LOCALAPPDATA%\Programs\VLSI-AI-Timing-Closure` and adds a Start menu shortcut. It does not require administrator privileges. If that folder already contains a clean checkout on the expected branch, the installer performs a fast-forward-only update; it refuses to overwrite a non-Git folder, a different branch, or uncommitted changes.

The installer downloads the project from GitHub, so an internet connection and Git for Windows are required during installation. Launching the dashboard/upload bridge requires Python 3. Submitting RTL additionally requires the GitHub CLI (`gh`) to be authenticated for this repository. Open **VLSI AI Timing Closure** from the Start menu; the dashboard upload panel explains the accepted files and publication consent. The repository is public, so submitted RTL/SDC and cloud artifacts are public.

EDA tools are **not** installed on Windows. The installer only places the project source and launcher locally; synthesis, timing analysis, and physical design still run in GitHub Actions using the pinned ORFS/SKY130HD container. The installer does not install Git, Python, the GitHub CLI, or EDA dependencies.

To rebuild the self-extracting installer on Windows with the built-in IExpress utility:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\windows\build-installer.ps1
```

The executable is unsigned; Windows SmartScreen may show its standard warning. Verify its origin by downloading it from this repository and checking its published commit.

For code-only tests with Python already available, the parser and renderer tests use only the Python standard library:

```powershell
python -m unittest discover -s tests -v
```

This optional check does not install dependencies or run EDA.

## What the cloud job runs

1. Runs the Python parser/renderer unit tests inside the pinned ORFS container.
2. Uses Yosys `equiv_make`/`equiv_simple` to prove the baseline and balanced implementations equivalent over two time steps.
3. Runs ORFS `finish` and `metadata-generate` for each variant, sequentially, with two OpenROAD cores.
4. Captures post-detail-route setup/hold and negative-slack path JSON plus area and power reports; checks final critical paths against ORFS WNS, verifies global-route congestion, and preserves metadata, logs, final GDSII, DEF and extracted SPEF.
5. Generates an evidence-linked Markdown report, PPA graph, DEF/LEF placement SVGs, and a self-contained browser dashboard.
6. Uploads the outputs as a seven-day GitHub Actions artifact, even if a run fails after producing partial files.

## Reports and interpretation

The ORFS metadata provides routed setup/hold WNS, TNS, standard-cell area and total power when those metrics are available. The final critical-path summary comes from ORFS `6_finish.rpt` and is checked against the full-precision WNS; detailed path JSON from the post-detail-route hook is also retained. Numeric congestion/overflow fields are retained from metadata and the raw OpenROAD congestion report is preserved. Missing metrics remain `null`; tool provenance and source paths are included. ORFS timing metrics use the design's time units (the included SDC uses ns); OpenSTA JSON path times are exported in seconds and converted to ns by the parser. This demo has no representative SAIF/VCD activity annotation, so vectorless power is an estimate, not signoff power.

OpenSTA captures:

- Detailed setup and hold path JSON from the post-detail-route hook; final critical-path endpoints and slack are read from `6_finish.rpt` and reconciled with final WNS.
- Negative-slack setup and hold path JSON (reported paths are not presented as a count of every violating endpoint if a tool limit is reached).
- Human-readable `report_power`, `report_design_area` and `report_congestion` outputs from the post-detail-route hook.

The layout SVGs are generated from each final DEF and the matching SKY130HD merged LEF cell sizes. They visualize placed standard cells, not routed metal or the GDSII mask geometry. The final GDSII and extracted SPEF are included separately in the downloadable artifact.

Recommendation rules explain the triggering evidence and propose investigation steps. They are heuristics, not an AI model and not proof that a suggested edit will improve PPA. Check functional equivalence and run the tools again after each change.

## Repository map

```text
rtl/                 Equivalent baseline and balanced RTL
flow/configs/        ORFS SKY130HD configuration for each variant
flow/constraints/    Demonstration timing constraints
scripts/             ORFS runner, parser, recommendations, upload bridge, report/layout artifact generators
dashboard/           Dependency-free browser dashboard
tests/               Python parser/layout tests and RTL equivalence testbench
docs/                Engineering notes and interview preparation
results/             Generated tool outputs (not committed)
.github/workflows/   Manual GitHub Actions workflow using the pinned ORFS container
```

## Learning and interview preparation

See [engineering notes](docs/engineering-notes.md) for the design decisions and caveats, and [interview questions and answers](docs/interview.md) for discussion prompts. Resume bullets are included there; only claim measured improvements after running and retaining actual reports.

## Open-source references

- [OpenROAD Flow Scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts) and [flow variables](https://openroad-flow-scripts.readthedocs.io/en/latest/user/FlowVariables.html)
- [OpenSTA commands](https://opensta.readthedocs.io/en/latest/Commands/)
- [Yosys documentation](https://yosyshq.readthedocs.io/projects/yosys/en/latest/)
- [SKY130 open-source PDK](https://github.com/google/skywater-pdk)
- [OpenROAD Docker/ORFS guide](https://openroad-flow-scripts.readthedocs.io/en/latest/user/BuildWithDocker.html)
- [GitHub Actions job containers](https://docs.github.com/actions/how-tos/write-workflows/choose-where-workflows-run/run-jobs-in-a-container)
- [GitHub Actions billing and allowances](https://docs.github.com/en/billing/concepts/product-billing/github-actions)

## License

MIT for this project code and documentation. SKY130 PDK and EDA tool licenses remain their respective upstream licenses; installing or using those tools is subject to their own terms.
