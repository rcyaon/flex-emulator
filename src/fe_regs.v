/*
 * flex-emulator: host register file (bring-up version)
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

// Register map, v0.  This will grow and move as the engines arrive; the
// integration test and docs/info.md are the two other places that know it.
//
//   0x00 ID       R   0xFE
//   0x01 VERSION  R   0x01
//   0x02 SCRATCH  RW  no function
//   0x03 STATUS   R   [0] tx fifo full     [1] tx fifo empty   [2] uart busy
//                     [3] echo has data    [4] echo full
//                     [5] tx overflow      [6] echo overflow   (sticky)
//                 W   any write clears the sticky bits
//   0x04 CTRL     RW  [0] bit-rate tick enable
//   0x08 BAUD0    RW  tick increment [7:0]     f_bit = f_clk * BAUD / 2**24
//   0x09 BAUD1    RW  tick increment [15:8]
//   0x0A BAUD2    RW  tick increment [23:16]
//   0x0C TXDATA   W   push a byte to the UART transmit FIFO
//   0x0D ECHO     RW  write pushes to the echo FIFO, read pops it (0 if empty)
module fe_regs (
    input  wire        clk,
    input  wire        rst_n,

    // host bus, see fe_spi_host
    input  wire [ 5:0] addr,
    input  wire [ 7:0] wdata,
    input  wire        wr,
    input  wire        fetch,
    input  wire        rd,
    output reg  [ 7:0] rdata,

    // bit-rate tick
    output reg         nco_en,
    output reg  [23:0] nco_inc,

    // UART transmit FIFO (data is wdata)
    output wire        tx_push,
    input  wire        tx_full,
    input  wire        tx_empty,
    input  wire        uart_busy,

    // echo FIFO (push data is wdata)
    output wire        echo_push,
    input  wire        echo_full,
    output wire        echo_pop,
    input  wire [ 7:0] echo_head,
    input  wire        echo_valid
);

  localparam [5:0] A_ID = 6'h00;
  localparam [5:0] A_VERSION = 6'h01;
  localparam [5:0] A_SCRATCH = 6'h02;
  localparam [5:0] A_STATUS = 6'h03;
  localparam [5:0] A_CTRL = 6'h04;
  localparam [5:0] A_BAUD0 = 6'h08;
  localparam [5:0] A_BAUD1 = 6'h09;
  localparam [5:0] A_BAUD2 = 6'h0A;
  localparam [5:0] A_TXDATA = 6'h0C;
  localparam [5:0] A_ECHO = 6'h0D;

  localparam [7:0] ID_VALUE = 8'hFE;
  localparam [7:0] VERSION_VALUE = 8'h01;

  reg [7:0] scratch;
  reg       tx_ovf;
  reg       echo_ovf;
  // The byte last fetched from ECHO was real data.  Today only the host can
  // push to the echo FIFO, so this can never disagree with echo_valid; it is
  // here because the receive FIFOs that replace the echo FIFO will be filled
  // by an engine while the host is reading.
  reg       echo_fetched;

  // A push into a full FIFO is dropped by the FIFO itself; here it only sets
  // the sticky overflow flag.
  assign tx_push   = wr && (addr == A_TXDATA);
  assign echo_push = wr && (addr == A_ECHO);
  // Pop only what was actually handed to the host (see fe_spi_host).  rd
  // always follows a fetch of the same address, and echo_fetched is only set
  // by a fetch of ECHO, so the address needs no second check here.
  assign echo_pop  = rd && echo_fetched;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      scratch      <= 8'h00;
      nco_en       <= 1'b0;
      nco_inc      <= 24'd0;
      tx_ovf       <= 1'b0;
      echo_ovf     <= 1'b0;
      echo_fetched <= 1'b0;
    end else begin
      if (fetch) echo_fetched <= (addr == A_ECHO) && echo_valid;

      if (wr) begin
        case (addr)
          A_SCRATCH: scratch <= wdata;
          A_STATUS: begin
            tx_ovf   <= 1'b0;
            echo_ovf <= 1'b0;
          end
          A_CTRL:    nco_en <= wdata[0];
          A_BAUD0:   nco_inc[7:0] <= wdata;
          A_BAUD1:   nco_inc[15:8] <= wdata;
          A_BAUD2:   nco_inc[23:16] <= wdata;
          A_TXDATA:  if (tx_full) tx_ovf <= 1'b1;
          A_ECHO:    if (echo_full) echo_ovf <= 1'b1;
          default:   ;
        endcase
      end
    end
  end

  always @* begin
    case (addr)
      A_ID:      rdata = ID_VALUE;
      A_VERSION: rdata = VERSION_VALUE;
      A_SCRATCH: rdata = scratch;
      A_STATUS:  rdata = {1'b0, echo_ovf, tx_ovf, echo_full, echo_valid, uart_busy, tx_empty, tx_full};
      A_CTRL:    rdata = {7'd0, nco_en};
      A_BAUD0:   rdata = nco_inc[7:0];
      A_BAUD1:   rdata = nco_inc[15:8];
      A_BAUD2:   rdata = nco_inc[23:16];
      A_ECHO:    rdata = echo_valid ? echo_head : 8'h00;
      default:   rdata = 8'h00;
    endcase
  end

endmodule
