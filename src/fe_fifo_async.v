/*
 * flex-emulator: dual-clock FIFO
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

// Dual-clock FIFO with gray-coded pointers (the usual Cummings arrangement):
// each side keeps a binary and a gray pointer, the gray pointers cross through
// two-flop synchronizers, and full/empty are registered on their own side.
//
// Things to know before using it between a lane clock and the core:
//
//  * Both sides must be reset together (wrst_n and rrst_n low at the same
//    time).  Resetting one side alone corrupts the pointers.
//  * A stopped clock is fine.  If wclk stops, everything already written stays
//    readable.  When a stopped side restarts, its full/empty flag is stale for
//    two or three of its own cycles, always in the safe direction (it may
//    report full or empty when it no longer is, never the reverse).
//  * rd_data is read straight out of flops that live in the write domain.
//    That is safe because a word is written at least two rclk edges before
//    the read side can see it, but the path must be cut in the SDC (the two
//    clocks are asynchronous).
module fe_fifo_async #(
    parameter WIDTH      = 8,
    parameter LOG2_DEPTH = 3   // depth = 2**LOG2_DEPTH, minimum 2
) (
    input  wire             wclk,
    input  wire             wrst_n,
    input  wire             wr_valid,
    output wire             wr_ready,
    input  wire [WIDTH-1:0] wr_data,

    input  wire             rclk,
    input  wire             rrst_n,
    output wire             rd_valid,
    input  wire             rd_ready,
    output wire [WIDTH-1:0] rd_data
);

  localparam DEPTH = 1 << LOG2_DEPTH;
  localparam PW = LOG2_DEPTH + 1;  // pointer width, one wrap bit on top
  // Full is "gray pointers equal except for the top two bits".
  localparam [PW-1:0] FULL_MASK = 3 << (PW - 2);

  reg  [WIDTH*DEPTH-1:0] mem;

  // ---------------------------------------------------------------- write side
  reg  [         PW-1:0] wbin;
  reg  [         PW-1:0] wgray;
  reg                    wfull;
  wire [         PW-1:0] rgray_w;  // read pointer as seen from wclk

  wire                   do_wr = wr_valid && !wfull;
  wire [         PW-1:0] wbin_nxt = wbin + {{(PW - 1) {1'b0}}, do_wr};
  wire [         PW-1:0] wgray_nxt = wbin_nxt ^ (wbin_nxt >> 1);

  assign wr_ready = !wfull;

  always @(posedge wclk or negedge wrst_n) begin
    if (!wrst_n) begin
      mem   <= {(WIDTH * DEPTH) {1'b0}};
      wbin  <= {PW{1'b0}};
      wgray <= {PW{1'b0}};
      wfull <= 1'b0;
    end else begin
      wbin  <= wbin_nxt;
      wgray <= wgray_nxt;
      wfull <= (wgray_nxt == (rgray_w ^ FULL_MASK));
      if (do_wr) mem[wbin[LOG2_DEPTH-1:0]*WIDTH+:WIDTH] <= wr_data;
    end
  end

  // ----------------------------------------------------------------- read side
  reg  [PW-1:0] rbin;
  reg  [PW-1:0] rgray;
  reg           rempty;
  wire [PW-1:0] wgray_r;  // write pointer as seen from rclk

  wire          do_rd = rd_ready && !rempty;
  wire [PW-1:0] rbin_nxt = rbin + {{(PW - 1) {1'b0}}, do_rd};
  wire [PW-1:0] rgray_nxt = rbin_nxt ^ (rbin_nxt >> 1);

  assign rd_valid = !rempty;
  assign rd_data  = mem[rbin[LOG2_DEPTH-1:0]*WIDTH+:WIDTH];

  always @(posedge rclk or negedge rrst_n) begin
    if (!rrst_n) begin
      rbin   <= {PW{1'b0}};
      rgray  <= {PW{1'b0}};
      rempty <= 1'b1;
    end else begin
      rbin   <= rbin_nxt;
      rgray  <= rgray_nxt;
      rempty <= (rgray_nxt == wgray_r);
    end
  end

  // ------------------------------------------------------------ pointer crossing
  fe_sync #(
      .WIDTH(PW)
  ) u_r2w (
      .clk  (wclk),
      .rst_n(wrst_n),
      .d    (rgray),
      .q    (rgray_w)
  );

  fe_sync #(
      .WIDTH(PW)
  ) u_w2r (
      .clk  (rclk),
      .rst_n(rrst_n),
      .d    (wgray),
      .q    (wgray_r)
  );

endmodule
