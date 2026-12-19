create_clock -name core_clk -period 10.000 [get_ports clk]
set_clock_uncertainty -setup 0.100 [get_clocks core_clk]
set_clock_uncertainty -hold 0.050 [get_clocks core_clk]

set_input_delay -max 0.500 -clock core_clk [get_ports {a* b* c* d* rst_n}]
set_input_delay -min 0.100 -clock core_clk [get_ports {a* b* c* d* rst_n}]
set_output_delay -max 0.500 -clock core_clk [get_ports {y*}]
set_output_delay -min 0.100 -clock core_clk [get_ports {y*}]
set_load 0.010 [get_ports {y*}]
