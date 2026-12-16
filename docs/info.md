<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

flex-emulator is a programmable protocol emulator: a chip that speaks hardware protocols from firmware
loaded after fabrication, instead of from fixed UART, SPI or I2C blocks.

**Status: bring-up skeleton.** What is on the chip so far is the plumbing the rest will hang from. The
programmable engines, the lane front-ends with their own clocks, and the edge-started oscillator are not
here yet.

What exists today:

- **Host link.** An SPI mode 0 target that turns transactions from the demo board's microcontroller into
  register reads and writes. It is sampled by the system clock, so SCK should stay at or below one tenth
  of the system clock (6 MHz at 60 MHz).
- **Register file.** Identification, a scratch register, status flags, and the ports below.
- **UART transmitter.** Bytes written to `TXDATA` go through an 8-byte FIFO and out as 8N1 on `UART_TX`.
  The bit rate comes from a 24-bit fractional divider, `f_bit = f_clk * BAUD / 2^24`.
- **Echo FIFO.** Bytes written to `ECHO` come back when it is read. It exists to test the host link.

A host transaction is one command byte followed by any number of data bytes:

| Command bit | Meaning |
|---|---|
| 7 | 1 = read, 0 = write |
| 6 | 1 = address increments after each data byte, 0 = address stays (for streaming into or out of a port) |
| 5:0 | register address |

Register map (provisional, it will change as the design grows):

| Address | Name | Access | Function |
|---|---|---|---|
| 0x00 | ID | R | 0xFE |
| 0x01 | VERSION | R | 0x01 |
| 0x02 | SCRATCH | RW | no function |
| 0x03 | STATUS | R | bit 0 TX FIFO full, 1 TX FIFO empty, 2 UART busy, 3 echo has data, 4 echo full, 5 TX overflow (sticky), 6 echo overflow (sticky). Any write clears the sticky bits. |
| 0x04 | CTRL | RW | bit 0 enables the bit-rate divider |
| 0x08 to 0x0A | BAUD | RW | bit-rate divider increment, least significant byte first |
| 0x0C | TXDATA | W | push a byte to the UART transmit FIFO |
| 0x0D | ECHO | RW | write pushes, read pops (reads 0 when empty) |

## How to test

With a 60 MHz clock and the design out of reset:

1. Read register 0x00 over the host link (send `0x80`, then clock out one byte). It returns `0xFE`.
2. Write a few bytes to `ECHO` (command `0x0D`) and read them back (command `0x8D`). They return in order.
3. Set the bit rate: for 115200 baud at 60 MHz write `0xD4 0x7D 0x00` starting at `BAUD` (command `0x48`).
4. Write `0x01` to `CTRL` (command `0x04`), then write bytes to `TXDATA` (command `0x0C`). They appear
   on `UART_TX`, the pin Tiny Tapeout's recommended pinout uses for the board's USB serial bridge.

The simulation tests in `test/` run the same steps through the pins.

## External hardware

None for the bring-up tests: the demo board's microcontroller drives the host link and can bridge the
UART to USB.

The pin assignment is provisional. `ui_in[0]`, `ui_in[1]` and `ui_in[2]` still have to be checked against
which microcontroller pins can drive SPI on the demo board.
