/*
 * flex-emulator: host link (SPI to register bus)
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

// SPI mode 0 target, MSB first, sampled by clk.  The demo board's
// microcontroller is the controller.
//
// A transaction is one command byte followed by any number of data bytes:
//
//     bit 7    1 = read, 0 = write
//     bit 6    1 = address increments after each data byte
//              0 = address stays put (stream into or out of a FIFO port)
//     bits 5:0 register address
//
// Speed: the pins are oversampled, and MISO changes two to three clk cycles
// after the SCK edge that caused it.  The logic works up to f_clk / 8, but the
// pads add roughly 10 ns on top, so keep SCK at or below f_clk / 10.
//
// Read side effects: the bus fetches a byte one SPI bit before the controller
// starts clocking it out, because it has to.  If the controller then stops,
// that byte was never delivered.  So fetching (bus_fetch) has no side
// effects, and bus_rd fires only once the controller has clocked the first
// bit of that byte.  A register with a read side effect (a FIFO pop) uses
// bus_rd, not bus_fetch.
module fe_spi_host (
    input  wire       clk,
    input  wire       rst_n,

    // SPI pins, asynchronous to clk
    input  wire       sck,
    input  wire       cs_n,
    input  wire       mosi,
    output reg        miso,

    // register bus, synchronous to clk
    output wire [5:0] bus_addr,
    output wire [7:0] bus_wdata,
    output wire       bus_wr,     // one cycle: write bus_wdata to bus_addr
    output wire       bus_fetch,  // one cycle: bus_rdata is sampled now, no side effects
    output wire       bus_rd,     // one cycle: the fetched byte is being delivered
    input  wire [7:0] bus_rdata   // combinational function of bus_addr
);

  // ----------------------------------------------------------- pin sampling
  wire sck_s;
  wire cs_n_s;
  wire mosi_s;

  fe_sync #(
      .WIDTH    (3),
      .RESET_VAL(3'b010)  // sck low, cs_n high, mosi low
  ) u_sync (
      .clk  (clk),
      .rst_n(rst_n),
      .d    ({sck, cs_n, mosi}),
      .q    ({sck_s, cs_n_s, mosi_s})
  );

  reg sck_d;
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) sck_d <= 1'b0;
    else sck_d <= sck_s;
  end

  wire       active = !cs_n_s;
  wire       sck_rise = active && sck_s && !sck_d;
  wire       sck_fall = active && !sck_s && sck_d;

  // ------------------------------------------------------------ transaction
  reg  [2:0] bitcnt;
  reg  [6:0] rx;
  reg        in_data;  // command byte received
  reg        rw;
  reg        inc;
  reg  [5:0] addr;
  reg  [7:0] wdata;
  reg  [7:0] tx_sr;
  reg        wr_p;
  reg        fetch_p;
  reg        rd_p;

  wire [7:0] byte_in = {rx, mosi_s};
  wire       byte_done = sck_rise && (bitcnt == 3'd7);
  wire       byte_first = sck_rise && (bitcnt == 3'd0);

  assign bus_addr  = addr;
  assign bus_wdata = wdata;
  assign bus_wr    = wr_p;
  assign bus_fetch = fetch_p;
  assign bus_rd    = rd_p;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      bitcnt  <= 3'd0;
      rx      <= 7'd0;
      in_data <= 1'b0;
      rw      <= 1'b0;
      inc     <= 1'b0;
      addr    <= 6'd0;
      wdata   <= 8'd0;
      tx_sr   <= 8'd0;
      wr_p    <= 1'b0;
      fetch_p <= 1'b0;
      rd_p    <= 1'b0;
      miso    <= 1'b0;
    end else begin
      wr_p    <= 1'b0;
      fetch_p <= 1'b0;
      rd_p    <= 1'b0;

      if (!active) begin
        bitcnt  <= 3'd0;
        in_data <= 1'b0;
        rw      <= 1'b0;
        inc     <= 1'b0;
        tx_sr   <= 8'd0;
        miso    <= 1'b0;
      end else begin
        if (sck_rise) begin
          rx     <= byte_in[6:0];
          bitcnt <= bitcnt + 3'd1;
        end

        // The controller has sampled the first bit of a read byte.
        if (byte_first && in_data && rw) rd_p <= 1'b1;

        if (byte_done) begin
          if (!in_data) begin
            in_data <= 1'b1;
            rw      <= byte_in[7];
            inc     <= byte_in[6];
            addr    <= byte_in[5:0];
            fetch_p <= byte_in[7];
          end else if (!rw) begin
            wdata <= byte_in;
            wr_p  <= 1'b1;
          end else begin
            addr    <= addr + {5'd0, inc};
            fetch_p <= 1'b1;
          end
        end

        // Write address moves on after the write strobe has gone out.
        if (wr_p && inc) addr <= addr + 6'd1;

        if (fetch_p) tx_sr <= bus_rdata;

        if (sck_fall) begin
          miso  <= tx_sr[7];
          tx_sr <= {tx_sr[6:0], 1'b0};
        end
      end
    end
  end

endmodule
