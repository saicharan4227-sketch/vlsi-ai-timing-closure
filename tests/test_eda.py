import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from scripts.eda import (
    _archive_diagnostics,
    _archive_variant,
    _load_variant,
    _run_make,
    command_doctor,
)


class EdaRunnerTests(unittest.TestCase):
    def test_doctor_rejects_workspace_path_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            orfs = root / "orfs"
            results = project / "results"
            results.mkdir(parents=True)
            (project / "rtl").mkdir()
            (project / "flow" / "configs").mkdir(parents=True)
            (project / "flow" / "constraints").mkdir(parents=True)
            (project / "scripts").mkdir()
            for path in (
                project / "rtl" / "baseline.v",
                project / "rtl" / "balanced.v",
                project / "flow" / "configs" / "baseline.mk",
                project / "flow" / "configs" / "balanced.mk",
                project / "flow" / "constraints" / "timing_demo.sdc",
                project / "scripts" / "sta_reports.tcl",
            ):
                path.write_text("", encoding="utf-8")
            sky130hd = orfs / "flow" / "platforms" / "sky130hd"
            (orfs / "flow").mkdir(parents=True)
            (orfs / "flow" / "Makefile").write_text("", encoding="utf-8")
            (sky130hd / "lef").mkdir(parents=True)
            (sky130hd / "config.mk").write_text("", encoding="utf-8")
            (sky130hd / "lef" / "sky130_fd_sc_hd_merged.lef").write_text("", encoding="utf-8")
            output = StringIO()

            with (
                patch("scripts.eda.ROOT", project),
                patch("scripts.eda._check_tools", return_value=[]),
                patch("scripts.eda.shutil.which", side_effect=lambda command: f"{orfs}/tools/{command}" if command in ("yosys", "openroad") else None),
                patch("scripts.eda._tool_version", return_value="tool version"),
                patch.dict(
                    "os.environ",
                    {"PROJECT_WORKSPACE": str(root / "wrong"), "PROJECT_ROOT": str(project)},
                ),
                redirect_stdout(output),
            ):
                result = command_doctor(SimpleNamespace(orfs_dir=str(orfs)))

            self.assertEqual(result, 1)
            self.assertIn("PROJECT_WORKSPACE path mismatch", output.getvalue())

    def test_make_runs_from_orfs_flow_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            flow_dir = Path(directory) / "flow"
            flow_dir.mkdir()
            config = Path(directory) / "baseline.mk"

            with patch("scripts.eda.subprocess.run") as run:
                _run_make(flow_dir, config, 2, "finish")

            command = run.call_args.args[0]
            self.assertEqual(command[:3], ["make", "-C", str(flow_dir)])
            self.assertIn(f"DESIGN_CONFIG={config}", command)
            self.assertIn("NUM_CORES=2", command)
            self.assertEqual(command[-1], "finish")
            self.assertEqual(run.call_args.kwargs["env"]["PROJECT_ROOT"], str(Path(__file__).resolve().parents[1]))

    def test_failure_archives_partial_orfs_logs_and_error(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            flow_home = root / "orfs"
            log_dir = flow_home / "flow" / "logs" / "sky130hd" / "timing_demo_baseline" / "base"
            report_dir = flow_home / "flow" / "reports" / "sky130hd" / "timing_demo_baseline" / "base"
            log_dir.mkdir(parents=True)
            report_dir.mkdir(parents=True)
            (log_dir / "5_1_grt.log").write_text("route failure details\n", encoding="utf-8")
            (report_dir / "congestion.rpt").write_text("partial congestion data\n", encoding="utf-8")

            with patch("scripts.eda.ROOT", project):
                _archive_diagnostics(flow_home, "baseline", RuntimeError("routing failed"))

            archived = project / "results" / "diagnostics" / "baseline"
            self.assertEqual(
                (archived / "logs" / "5_1_grt.log").read_text(encoding="utf-8"),
                "route failure details\n",
            )
            self.assertEqual(
                (archived / "reports" / "congestion.rpt").read_text(encoding="utf-8"),
                "partial congestion data\n",
            )
            self.assertIn(
                "RuntimeError: routing failed",
                (archived / "failure.txt").read_text(encoding="utf-8"),
            )

    def test_completed_variant_archives_gds_def_and_spef(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            flow_home = root / "orfs"
            nickname = "timing_demo_baseline"
            reports = flow_home / "flow" / "reports" / "sky130hd" / nickname / "base"
            logs = flow_home / "flow" / "logs" / "sky130hd" / nickname / "base"
            results = flow_home / "flow" / "results" / "sky130hd" / nickname / "base"
            reports.mkdir(parents=True)
            logs.mkdir(parents=True)
            results.mkdir(parents=True)
            for name in ("6_final.gds", "6_final.def", "6_final.spef"):
                (results / name).write_text(name, encoding="utf-8")
            summary = {}

            with patch("scripts.eda.ROOT", project):
                _archive_variant(flow_home, "baseline", summary)

            archived = project / "results" / "variants" / "baseline" / "results"
            for name in ("6_final.gds", "6_final.def", "6_final.spef"):
                self.assertEqual((archived / name).read_text(encoding="utf-8"), name)
            self.assertEqual(
                summary["spef_file"],
                "results/variants/baseline/results/6_final.spef",
            )

    def test_load_variant_rejects_empty_required_congestion_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reports = root / "reports"
            reports.mkdir()
            for name in (
                "metadata.json",
                "setup_critical.json",
                "hold_critical.json",
                "setup_violations.json",
                "hold_violations.json",
                "6_finish.rpt",
            ):
                (reports / name).write_text("{}", encoding="utf-8")
            (reports / "congestion.rpt").write_text("", encoding="utf-8")

            with (
                patch("scripts.eda._report_directory", return_value=reports),
                patch("scripts.eda._gds_file", return_value=root / "6_final.gds"),
            ):
                with self.assertRaisesRegex(FileNotFoundError, "congestion report is empty"):
                    _load_variant(root, "baseline")

    def test_archive_rejects_empty_final_gds(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            flow_home = root / "orfs"
            nickname = "timing_demo_baseline"
            reports = flow_home / "flow" / "reports" / "sky130hd" / nickname / "base"
            logs = flow_home / "flow" / "logs" / "sky130hd" / nickname / "base"
            results = flow_home / "flow" / "results" / "sky130hd" / nickname / "base"
            reports.mkdir(parents=True)
            logs.mkdir(parents=True)
            results.mkdir(parents=True)
            (results / "6_final.gds").write_bytes(b"")
            (results / "6_final.def").write_text("DEF", encoding="utf-8")
            (results / "6_final.spef").write_text("*SPEF", encoding="utf-8")

            with patch("scripts.eda.ROOT", project):
                with self.assertRaisesRegex(FileNotFoundError, "missing or empty"):
                    _archive_variant(flow_home, "baseline", {})


if __name__ == "__main__":
    unittest.main()
