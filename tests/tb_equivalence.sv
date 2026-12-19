module tb_equivalence;
    reg clk = 1'b0;
    reg rst_n = 1'b0;
    reg [15:0] a = 16'b0;
    reg [15:0] b = 16'b0;
    reg [15:0] c = 16'b0;
    reg [15:0] d = 16'b0;
    wire [17:0] y_baseline;
    wire [17:0] y_balanced;
    reg [17:0] expected;
    integer i;

    timing_demo_baseline baseline (
        .clk(clk), .rst_n(rst_n), .a(a), .b(b), .c(c), .d(d), .y(y_baseline)
    );
    timing_demo_balanced balanced (
        .clk(clk), .rst_n(rst_n), .a(a), .b(b), .c(c), .d(d), .y(y_balanced)
    );

    always #5 clk = ~clk;

    initial begin
        @(posedge clk);
        #1;
        if (y_baseline !== 18'b0 || y_balanced !== 18'b0)
            $fatal(1, "Synchronous reset mismatch");
        @(negedge clk);
        rst_n = 1'b1;
        for (i = 0; i < 256; i = i + 1) begin
            a = i * 17;
            b = i * 31 + 7;
            c = 16'hffff - i;
            d = (i << 8) ^ 16'h5a5a;
            expected = {2'b0, a} + {2'b0, b} + {2'b0, c} + {2'b0, d};
            @(posedge clk);
            #1;
            if (y_baseline !== expected || y_balanced !== expected)
                $fatal(1, "RTL mismatch at vector %0d: expected=%0d baseline=%0d balanced=%0d",
                       i, expected, y_baseline, y_balanced);
            @(negedge clk);
        end
        $display("PASS: baseline and balanced RTL matched for 256 vectors");
        $finish;
    end
endmodule
