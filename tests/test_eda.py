import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.eda import _run_make


class EdaRunnerTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
