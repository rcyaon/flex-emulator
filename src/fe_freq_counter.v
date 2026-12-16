/*
 * flex-emulator: frequency counter
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

// Counts rising edges of clk_meas during a gate of gate_len cycles of clk.
//
//     f_meas = count * f_clk / gate_len        (count is exact to +/-1)
//
// This is how the on-chip oscillators get calibrated against the crystal: the
// host starts a measurement, reads count, and adjusts the tuning code.
//
// How it crosses domains: a free-running counter in the clk_meas domain is
// exported in gray code, synchronized into clk, and sampled at both ends of
// the gate.  The synchronizer delay is the same for both samples, so it
// cancels.  The counter wraps, which is harmless as long as fewer than
// 2**CNT_W edges fall inside one gate.
//
// Start-up: the clk_meas domain has its own reset synchronizer, so it leaves
// reset on the second clk_meas edge after rst_n rises.  Edges before that are
// not counted.  Let the measured clock run for a few cycles after reset
// before trusting a result.
module fe_freq_counter #(
    parameter CNT_W  = 20,
    parameter GATE_W = 16
) (
    input  wire              clk,       // reference clock
    input  wire              rst_n,
    input  wire              clk_meas,  // clock under measurement, asynchronous to clk

    input  wire              start,     // one-cycle pulse; ignored while busy
    input  wire [GATE_W-1:0] gate_len,  // gate length in clk cycles, 0 means 2**GATE_W
    output reg               busy,
    output reg               done,      // count is valid; cleared by the next start
    output reg  [ CNT_W-1:0] count
);

  // ------------------------------------------------------- clk_meas domain
  wire             m_rst_n;
  reg  [CNT_W-1:0] m_bin;
  reg  [CNT_W-1:0] m_gray;
  wire [CNT_W-1:0] m_bin_nxt = m_bin + {{(CNT_W - 1) {1'b0}}, 1'b1};

  fe_reset_sync u_mrst (
      .clk   (clk_meas),
      .arst_n(rst_n),
      .rst_n (m_rst_n)
  );

  always @(posedge clk_meas or negedge m_rst_n) begin
    if (!m_rst_n) begin
      m_bin  <= {CNT_W{1'b0}};
      m_gray <= {CNT_W{1'b0}};
    end else begin
      m_bin  <= m_bin_nxt;
      m_gray <= m_bin_nxt ^ (m_bin_nxt >> 1);
    end
  end

  // ------------------------------------------------------------ clk domain
  wire [CNT_W-1:0] gray_s;

  fe_sync #(
      .WIDTH(CNT_W)
  ) u_sync (
      .clk  (clk),
      .rst_n(rst_n),
      .d    (m_gray),
      .q    (gray_s)
  );

  // gray to binary
  reg [CNT_W-1:0] bin_c;
  integer         i;
  always @* begin
    bin_c[CNT_W-1] = gray_s[CNT_W-1];
    for (i = CNT_W - 2; i >= 0; i = i - 1) bin_c[i] = bin_c[i+1] ^ gray_s[i];
  end

  localparam [GATE_W-1:0] GATE_ONE = {{(GATE_W - 1) {1'b0}}, 1'b1};

  reg [ CNT_W-1:0] bin_r;
  reg [ CNT_W-1:0] snap;
  reg [GATE_W-1:0] gate_cnt;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      bin_r    <= {CNT_W{1'b0}};
      snap     <= {CNT_W{1'b0}};
      gate_cnt <= {GATE_W{1'b0}};
      busy     <= 1'b0;
      done     <= 1'b0;
      count    <= {CNT_W{1'b0}};
    end else begin
      bin_r <= bin_c;
      if (!busy) begin
        if (start) begin
          snap     <= bin_r;
          gate_cnt <= gate_len;
          busy     <= 1'b1;
          done     <= 1'b0;
        end
      end else begin
        gate_cnt <= gate_cnt - GATE_ONE;
        if (gate_cnt == GATE_ONE) begin
          // exactly gate_len cycles after snap was taken
          count <= bin_r - snap;
          busy  <= 1'b0;
          done  <= 1'b1;
        end
      end
    end
  end

endmodule
