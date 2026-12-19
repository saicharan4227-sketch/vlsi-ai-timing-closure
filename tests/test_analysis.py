from pathlib import Path
import unittest

from scripts.analysis import compare_variants, parse_paths, summarize_variant


class AnalysisTests(unittest.TestCase):
    def test_parse_opensta_json_records(self):
        paths = parse_paths(
            {
                "checks": [
                    {
                        "startpoint": "u0/Q",
                        "endpoint": "u1/D",
                        "path_type": "max",
                        "slack": -1.2e-10,
                        "data_arrival_time": 9.2e-9,
                        "source_path": [
                            {"pin": "u0/Q", "cell": "DFF_X1", "arrival": 1.0e-10},
                            {"pin": "u1/D", "cell": "DFF_X1", "arrival": 9.2e-9},
                        ],
                    }
                ]
            }
        )
        self.assertEqual(len(paths), 1)
        self.assertEqual(paths[0]["slack_ns"], -0.12)
        self.assertEqual(paths[0]["endpoint"], "u1/D")
        self.assertEqual(paths[0]["data_arrival_time_ns"], 9.2)
        self.assertEqual(paths[0]["steps"][0]["arrival_ns"], 0.1)

    def test_missing_metrics_remain_unknown(self):
        summary = summarize_variant("baseline", {}, [], [], [], [], Path("reports"))
        self.assertIsNone(summary["metrics"]["setup_wns_ns"])
        self.assertEqual(summary["setup_status"], "unknown")
        self.assertIsNone(summary["critical_setup_path"])
        self.assertTrue(any(item["severity"] == "unknown" for item in summary["recommendations"]))

    def test_negative_wns_flags_setup_and_hold_violations(self):
        summary = summarize_variant(
            "baseline",
            {
                "finish__timing__setup__ws": -0.08,
                "finish__timing__hold__ws": -0.02,
                "finish__timing__setup__tns": -0.10,
                "finish__timing__hold__tns": -0.02,
                "finish__design__instance__area__stdcell": 120.0,
                "finish__design__instance__area": 150.0,
                "finish__power__total": 0.0004,
                "finish__power__total__units": "W",
            },
            [{"startpoint": "in", "endpoint": "r/D", "slack_ns": -0.08}],
            [{"startpoint": "r/Q", "endpoint": "r2/D", "slack_ns": -0.02}],
            [],
            [],
            Path("reports"),
        )
        self.assertEqual(summary["setup_status"], "violation")
        self.assertEqual(summary["hold_status"], "violation")
        self.assertIn("WNS is -0.08 ns", summary["recommendations"][0]["evidence"])
        self.assertEqual(summary["metrics"]["area_um2"], 120.0)
        self.assertEqual(
            summary["metric_sources"]["area_um2"],
            "finish__design__instance__area__stdcell",
        )
        self.assertEqual(summary["tool_provenance"]["power_units"], "W")

    def test_comparison_handles_zero_baseline_without_division(self):
        result = compare_variants(
            {"metrics": {"area_um2": 0.0, "setup_wns_ns": None}},
            {"metrics": {"area_um2": 1.0, "setup_wns_ns": 0.2}},
        )
        delta = result["delta_balanced_minus_baseline"]
        self.assertIsNone(delta["area_um2_change_percent"])
        self.assertIsNone(delta["setup_wns_ns_delta"])


if __name__ == "__main__":
    unittest.main()
