/*
 * flex-emulator: bring-up UART transmitter
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

// 8N1 transmitter driven by an external bit-rate tick.
//
// This is scaffolding: a known-good way to get bytes out of a pin before the
// programmable engines exist, and a reference to compare engine firmware
// against afterwards.
//
// A one-byte holding register sits in front of the shifter, so back-to-back
// bytes go out with exactly one stop bit.
module fe_uart_tx (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       tick,   // one pulse per bit time
    input  wire       valid,
    output wire       ready,
    input  wire [7:0] data,
    output reg        txd,
    output wire       busy    // a byte is waiting or a frame is on the wire
);

  reg [7:0] hold;
  reg       pending;
  reg [8:0] sr;       // data bits then stop bit, LSB first
  reg [3:0] cnt;      // bit times left in the current frame, 0 = idle

  assign ready = !pending;
  assign busy  = pending || (cnt != 4'd0);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      hold    <= 8'h00;
      pending <= 1'b0;
      sr      <= 9'h1FF;
      cnt     <= 4'd0;
      txd     <= 1'b1;
    end else begin
      if (valid && !pending) begin
        hold    <= data;
        pending <= 1'b1;
      end

      if (tick) begin
        if (cnt > 4'd1) begin
          // next data bit, or the stop bit when cnt == 2
          txd <= sr[0];
          sr  <= {1'b1, sr[8:1]};
          cnt <= cnt - 4'd1;
        end else if (pending) begin
          // start bit; the stop bit of the previous frame (if any) just ended
          txd     <= 1'b0;
          sr      <= {1'b1, hold};
          cnt     <= 4'd10;
          pending <= 1'b0;
        end else begin
          txd <= 1'b1;
          cnt <= 4'd0;
        end
      end
    end
  end

endmodule
