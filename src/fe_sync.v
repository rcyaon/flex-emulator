/*
 * flex-emulator: flop synchronizer
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

// STAGES-flop synchronizer for a WIDTH-bit bus.
//
// Every bit is synchronized on its own, so a bus wider than one bit is only
// safe if it changes one bit at a time (gray code) or if its bits are used
// independently of each other.
module fe_sync #(
    parameter             WIDTH     = 1,
    parameter             STAGES    = 2,
    parameter [WIDTH-1:0] RESET_VAL = {WIDTH{1'b0}}
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire [WIDTH-1:0] d,
    output wire [WIDTH-1:0] q
);

  // ff[WIDTH-1:0] is the first (metastable) stage, the top slice is the output.
  (* keep *) reg [WIDTH*STAGES-1:0] ff;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) ff <= {STAGES{RESET_VAL}};
    else ff <= {ff[WIDTH*(STAGES-1)-1:0], d};
  end

  assign q = ff[WIDTH*STAGES-1-:WIDTH];

endmodule
