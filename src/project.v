/*
 * flex-emulator: top level (bring-up skeleton)
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

// What is here so far: the host link, its register file, a UART transmitter
// fed from a FIFO, and an echo FIFO for testing the host link.  One clock
// domain.  The engines, the lanes and the second clock domain come next.
//
// Pin map (provisional, see docs/info.md):
//   ui_in[0]   host SCK        uo_out[0]  host MISO
//   ui_in[1]   host CS_N       uo_out[4]  UART TX
//   ui_in[2]   host MOSI
//   uio[7:0]   reserved for the protocol pins, inputs for now
module tt_um_rcyaon_flex_emulator (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock
    input  wire       rst_n     // reset_n - low to reset
);

  // ------------------------------------------------------------------ reset
  wire rst_sync_n;

  fe_reset_sync u_rst (
      .clk   (clk),
      .arst_n(rst_n),
      .rst_n (rst_sync_n)
  );

  // -------------------------------------------------------------- host link
  wire [5:0] bus_addr;
  wire [7:0] bus_wdata;
  wire [7:0] bus_rdata;
  wire       bus_wr;
  wire       bus_fetch;
  wire       bus_rd;
  wire       host_miso;

  fe_spi_host u_host (
      .clk      (clk),
      .rst_n    (rst_sync_n),
      .sck      (ui_in[0]),
      .cs_n     (ui_in[1]),
      .mosi     (ui_in[2]),
      .miso     (host_miso),
      .bus_addr (bus_addr),
      .bus_wdata(bus_wdata),
      .bus_wr   (bus_wr),
      .bus_fetch(bus_fetch),
      .bus_rd   (bus_rd),
      .bus_rdata(bus_rdata)
  );

  // -------------------------------------------------------------- registers
  wire        nco_en;
  wire [23:0] nco_inc;
  wire        tx_push;
  wire        tx_wr_ready;
  wire        tx_rd_valid;
  wire        uart_busy;
  wire        echo_push;
  wire        echo_wr_ready;
  wire        echo_pop;
  wire [ 7:0] echo_head;
  wire        echo_valid;

  fe_regs u_regs (
      .clk       (clk),
      .rst_n     (rst_sync_n),
      .addr      (bus_addr),
      .wdata     (bus_wdata),
      .wr        (bus_wr),
      .fetch     (bus_fetch),
      .rd        (bus_rd),
      .rdata     (bus_rdata),
      .nco_en    (nco_en),
      .nco_inc   (nco_inc),
      .tx_push   (tx_push),
      .tx_full   (!tx_wr_ready),
      .tx_empty  (!tx_rd_valid),
      .uart_busy (uart_busy),
      .echo_push (echo_push),
      .echo_full (!echo_wr_ready),
      .echo_pop  (echo_pop),
      .echo_head (echo_head),
      .echo_valid(echo_valid)
  );

  // ------------------------------------------------------------ UART TX path
  wire       bit_tick;
  wire [7:0] tx_data;
  wire       uart_ready;
  wire       uart_txd;

  fe_tick_nco #(
      .W(24)
  ) u_nco (
      .clk  (clk),
      .rst_n(rst_sync_n),
      .en   (nco_en),
      .inc  (nco_inc),
      .tick (bit_tick)
  );

  /* verilator lint_off PINCONNECTEMPTY */
  fe_fifo_sync #(
      .WIDTH     (8),
      .LOG2_DEPTH(3)
  ) u_tx_fifo (
      .clk     (clk),
      .rst_n   (rst_sync_n),
      .wr_valid(tx_push),
      .wr_ready(tx_wr_ready),
      .wr_data (bus_wdata),
      .rd_valid(tx_rd_valid),
      .rd_ready(uart_ready),
      .rd_data (tx_data),
      .level   ()
  );

  fe_fifo_sync #(
      .WIDTH     (8),
      .LOG2_DEPTH(3)
  ) u_echo_fifo (
      .clk     (clk),
      .rst_n   (rst_sync_n),
      .wr_valid(echo_push),
      .wr_ready(echo_wr_ready),
      .wr_data (bus_wdata),
      .rd_valid(echo_valid),
      .rd_ready(echo_pop),
      .rd_data (echo_head),
      .level   ()
  );
  /* verilator lint_on PINCONNECTEMPTY */

  fe_uart_tx u_uart_tx (
      .clk  (clk),
      .rst_n(rst_sync_n),
      .tick (bit_tick),
      .valid(tx_rd_valid),
      .ready(uart_ready),
      .data (tx_data),
      .txd  (uart_txd),
      .busy (uart_busy)
  );

  // ------------------------------------------------------------------- pins
  assign uo_out  = {3'b000, uart_txd, 3'b000, host_miso};
  assign uio_out = 8'h00;
  assign uio_oe  = 8'h00;

  // List all unused inputs to prevent warnings
  wire _unused = &{ena, ui_in[7:3], uio_in, 1'b0};

endmodule
