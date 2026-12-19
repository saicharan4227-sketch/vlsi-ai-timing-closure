module timing_demo_balanced (
    input wire clk,
    input wire rst_n,
    input wire [15:0] a,
    input wire [15:0] b,
    input wire [15:0] c,
    input wire [15:0] d,
    output reg [17:0] y
);
    wire [16:0] sum_ab = {1'b0, a} + {1'b0, b};
    wire [16:0] sum_cd = {1'b0, c} + {1'b0, d};
    wire [17:0] sum_all = {1'b0, sum_ab} + {1'b0, sum_cd};

    always @(posedge clk) begin
        if (!rst_n)
            y <= 18'b0;
        else
            y <= sum_all;
    end
endmodule
