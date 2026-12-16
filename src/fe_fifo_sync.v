/*
 * flex-emulator: single-clock FIFO
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

// Flop-based FIFO with first-word fall-through: rd_data is the head whenever
// rd_valid is high, and rd_ready pops it.
//
// The storage is reset on purpose.  Every flop in the CMOS5L library has a
// reset pin, so un-reset storage saves no area: the pin just gets tied off.
module fe_fifo_sync #(
    parameter WIDTH      = 8,
    parameter LOG2_DEPTH = 3   // depth = 2**LOG2_DEPTH, minimum 1
) (
    input  wire                clk,
    input  wire                rst_n,

    input  wire                wr_valid,
    output wire                wr_ready,
    input  wire [   WIDTH-1:0] wr_data,

    output wire                rd_valid,
    input  wire                rd_ready,
    output wire [   WIDTH-1:0] rd_data,

    output wire [LOG2_DEPTH:0] level      // entries in use, 0 .. depth
);

  localparam DEPTH = 1 << LOG2_DEPTH;

  reg  [WIDTH*DEPTH-1:0] mem;
  reg  [   LOG2_DEPTH:0] wptr;
  reg  [   LOG2_DEPTH:0] rptr;

  wire                   do_wr = wr_valid && wr_ready;
  wire                   do_rd = rd_valid && rd_ready;

  assign level    = wptr - rptr;
  assign wr_ready = !level[LOG2_DEPTH];
  assign rd_valid = (wptr != rptr);
  assign rd_data  = mem[rptr[LOG2_DEPTH-1:0]*WIDTH+:WIDTH];

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      mem  <= {(WIDTH * DEPTH) {1'b0}};
      wptr <= {(LOG2_DEPTH + 1) {1'b0}};
      rptr <= {(LOG2_DEPTH + 1) {1'b0}};
    end else begin
      if (do_wr) begin
        mem[wptr[LOG2_DEPTH-1:0]*WIDTH+:WIDTH] <= wr_data;
        wptr                                   <= wptr + 1'b1;
      end
      if (do_rd) rptr <= rptr + 1'b1;
    end
  end

endmodule
