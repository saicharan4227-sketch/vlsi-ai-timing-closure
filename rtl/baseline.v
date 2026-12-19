module timing_demo_baseline (
    input wire clk,
    input wire rst_n,
    input wire [15:0] a,
    input wire [15:0] b,
    input wire [15:0] c,
    input wire [15:0] d,
    output reg [17:0] y
);
    always @(posedge clk) begin
        if (!rst_n)
            y <= 18'b0;
        else
            y <= {2'b0, a} + {2'b0, b} + {2'b0, c} + {2'b0, d};
    end
endmodule
