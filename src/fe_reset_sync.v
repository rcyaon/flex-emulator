/*
 * flex-emulator: reset synchronizer
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

// Asynchronous assert, synchronous release.
//
// The release needs two clk edges.  A domain whose clock can be stopped (a
// pin clock, the edge-started oscillator) stays in reset until its clock
// runs, so do not use this in front of logic that must catch the very first
// edge of such a clock.
module fe_reset_sync (
    input  wire clk,
    input  wire arst_n,
    output wire rst_n
);

  (* keep *) reg [1:0] ff;

  always @(posedge clk or negedge arst_n) begin
    if (!arst_n) ff <= 2'b00;
    else ff <= {ff[0], 1'b1};
  end

  assign rst_n = ff[1];

endmodule
