import tempfile
import unittest
from pathlib import Path

from scripts.render_artifacts import (
    build_dashboard,
    parse_def_placements,
    render_comparison_svg,
    render_layout_svg,
)


class LayoutRenderingTests(unittest.TestCase):
    def test_reads_real_def_format_placements_and_lef_dimensions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lef = root / "cells.lef"
            lef.write_text(
                "MACRO sky130_fd_sc_hd__dfxtp_1\n"
                "  SIZE 1.38 BY 2.72 ;\n"
                "END sky130_fd_sc_hd__dfxtp_1\n",
                encoding="utf-8",
            )
            design = root / "placed.def"
            design.write_text(
                "UNITS DISTANCE MICRONS 1000 ;\n"
                "DIEAREA ( 0 0 ) ( 10000 8000 ) ;\n"
                "COMPONENTS 2 ;\n"
                "- reg_a sky130_fd_sc_hd__dfxtp_1 + PLACED ( 100 200 ) N ;\n"
                "- reg_b sky130_fd_sc_hd__dfxtp_1 + FIXED ( 3000 4000 ) E ;\n"
                "END COMPONENTS\n",
                encoding="utf-8",
            )

            dbu, bounds, placements, unplaced = parse_def_placements(design, lef)

            self.assertEqual(dbu, 1000)
            self.assertEqual(bounds, (0, 0, 10000, 8000))
            self.assertEqual(unplaced, 0)
            self.assertEqual(len(placements), 2)
            self.assertEqual(placements[0]["width"], 1380.0)
            self.assertEqual(placements[0]["height"], 2720.0)
            self.assertEqual(placements[1]["width"], 2720.0)
            self.assertEqual(placements[1]["height"], 1380.0)

    def test_layout_svg_is_explicitly_a_def_placement_view(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lef = root / "cells.lef"
            lef.write_text(
                "MACRO cell_x\n SIZE 1 BY 2 ;\nEND cell_x\n",
                encoding="utf-8",
            )
            design = root / "placed.def"
            design.write_text(
                "UNITS DISTANCE MICRONS 1000 ;\n"
                "DIEAREA ( 0 0 ) ( 5000 4000 ) ;\n"
                "COMPONENTS 1 ;\n"
                "- inst cell_x + PLACED ( 100 200 ) N ;\n"
                "END COMPONENTS\n",
                encoding="utf-8",
            )
            image = root / "layout.svg"

            render_layout_svg(design, lef, image, "baseline")

            svg = image.read_text(encoding="utf-8")
            self.assertIn("placed standard-cell layout", svg)
            self.assertIn("inst", svg)
            self.assertIn("does not depict routed metal", svg)

    def test_dashboard_bundle_embeds_measured_json_and_has_no_runtime_dependency(self):
        report = {
            "run": {
                "run_id": "test-run",
                "platform": "sky130hd",
                "core_limit": 2,
                "results_are_tool_generated": True,
            },
            "baseline": {
                "variant": "baseline",
                "metrics": {},
                "tool_provenance": {},
                "recommendations": [],
            },
            "balanced": {
                "variant": "balanced",
                "metrics": {},
                "tool_provenance": {},
                "recommendations": [],
            },
            "delta_balanced_minus_baseline": {},
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "dashboard.html"

            build_dashboard(report, output)

            page = output.read_text(encoding="utf-8")
            self.assertIn("window.PPA_REPORT", page)
            self.assertIn("test-run", page)
            self.assertIn("<style>", page)
            self.assertNotIn('<script src="app.js"></script>', page)
            self.assertNotIn('<link rel="stylesheet" href="style.css">', page)

    def test_ppa_graph_shows_unavailable_values_instead_of_zero(self):
        report = {
            "baseline": {"metrics": {"setup_wns_ns": None, "hold_wns_ns": None, "area_um2": None, "power_w": None}, "tool_provenance": {}},
            "balanced": {"metrics": {"setup_wns_ns": None, "hold_wns_ns": None, "area_um2": None, "power_w": None}, "tool_provenance": {}},
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "comparison.svg"

            render_comparison_svg(report, output)

            graph = output.read_text(encoding="utf-8")
            self.assertEqual(graph.count(">n/a</text>"), 8)
            self.assertIn("missing values are shown as n/a", graph)


if __name__ == "__main__":
    unittest.main()
