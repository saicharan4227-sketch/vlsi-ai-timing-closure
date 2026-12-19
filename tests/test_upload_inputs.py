import tempfile
import unittest
from pathlib import Path

from scripts.upload_inputs import validate_sdc, validate_submission, write_uploaded_design


RTL = """module up_counter8(input clk, input rst_n, input en, output reg [7:0] count);
always @(posedge clk) begin
  if (!rst_n) count <= 8'b0;
  else if (en) count <= count + 1'b1;
end
endmodule
"""

SDC = """# Safe upload constraint example
create_clock -name core_clk -period 10.0 [get_ports clk]
set_input_delay 1.0 -clock core_clk [get_ports rst_n]
set_input_delay 1.0 -clock core_clk [get_ports en]
set_output_delay 1.0 -clock core_clk [get_ports {count[*]}]
set_load 0.05 [get_ports {count[*]}]
set_clock_uncertainty 0.1 [get_clocks core_clk]
"""


class UploadInputTests(unittest.TestCase):
    def test_accepts_safe_clock_and_io_constraints(self):
        validate_submission("up_counter8", RTL, SDC)

    def test_rejects_executable_or_unrecognized_tcl(self):
        with self.assertRaisesRegex(ValueError, "Unsupported SDC syntax"):
            validate_sdc(
                "create_clock -name core_clk -period 10 [get_ports clk]\n"
                "exec touch should_not_run\n"
            )

    def test_rejects_tcl_after_an_inline_comment_marker(self):
        with self.assertRaisesRegex(ValueError, "Unsupported SDC syntax"):
            validate_sdc(
                "create_clock -name core_clk -period 10 [get_ports clk] # [exec touch should_not_run]\n"
            )

    def test_rejects_constraints_referencing_undefined_clock(self):
        with self.assertRaisesRegex(ValueError, "undefined clock"):
            validate_sdc(
                "create_clock -name core_clk -period 10 [get_ports clk]\n"
                "set_input_delay 1 -clock missing_clk [get_ports en]\n"
            )

    def test_rejects_top_module_not_declared_in_uploaded_rtl(self):
        with self.assertRaisesRegex(ValueError, "is not declared"):
            validate_submission("other_top", RTL, SDC)

    def test_writes_an_orfs_config_for_the_validated_top(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            write_uploaded_design(root, "up_counter8", RTL, SDC)

            self.assertEqual((root / "rtl" / "uploaded.v").read_text(encoding="utf-8"), RTL)
            self.assertEqual(
                (root / "flow" / "constraints" / "uploaded.sdc").read_text(encoding="utf-8"),
                SDC,
            )
            config = (root / "flow" / "configs" / "uploaded.mk").read_text(encoding="utf-8")
            self.assertIn("export DESIGN_NAME = up_counter8", config)
            self.assertIn("rtl/uploaded.v", config)


if __name__ == "__main__":
    unittest.main()
