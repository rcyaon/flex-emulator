/*
 * flex-emulator: fractional tick generator
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

// Phase accumulator.  tick pulses for one clk cycle at an average rate of
//
//     f_tick = f_clk * inc / 2**W
//
// so the rate is set in steps of f_clk / 2**W (3.6 Hz at 60 MHz, W = 24).
// Individual ticks land on the clk grid, so each one can be up to one clk
// period late; the error does not accumulate.
module fe_tick_nco #(
    parameter W = 24
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         en,    // low holds the phase at zero
    input  wire [W-1:0] inc,
    output reg          tick
);

  reg  [W-1:0] acc;
  wire [  W:0] sum = {1'b0, acc} + {1'b0, inc};

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      acc  <= {W{1'b0}};
      tick <= 1'b0;
    end else if (!en) begin
      acc  <= {W{1'b0}};
      tick <= 1'b0;
    end else begin
      acc  <= sum[W-1:0];
      tick <= sum[W];
    end
  end

endmodule
