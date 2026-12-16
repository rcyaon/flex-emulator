![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# flex-emulator

I'm building a chip that speaks hardware protocols from firmware you load after it's made, instead of from fixed UART, SPI or I2C blocks. It's going on the Tiny Tapeout IHP CMOS5L shuttle (March 2027) as an 8x4-tile design.

**Where it's at:** this is the bring-up skeleton. The plumbing is in; the programmable engines, the per-lane clocks and the edge-started oscillator aren't yet.

## What's on the chip

- **Host link:** an SPI target. The demo board's microcontroller uses it to read and write registers.
- **Registers:** ID, scratch, status, control, and the ports below.
- **UART transmitter:** an 8-byte FIFO feeding an 8N1 transmitter, with a fractional bit-rate divider.
- **Echo FIFO:** bytes in, the same bytes back out. It's there to test the host link.

The register map, command format and step-by-step bring-up are in [docs/info.md](docs/info.md).

## Layout

Screenshots go here once the first GDS build finishes. Until then, the [gds workflow](../../actions/workflows/gds.yaml) has the latest render.

## Verification

Everything runs in simulation on Icarus Verilog with cocotb. Here's how to run it:

```sh
pip install -r test/requirements.txt
make -C test          # integration: drives the top level through its pins
make -C test/unit     # unit: one run per leaf module
python3 test/mutate.py   # mutation check: breaks the RTL and makes sure a test fails
```

Results from the last run (Dec 16, 2026):

| Layer | What it covers | Result |
|---|---|---|
| Integration | reset state, registers, aborted transactions, echo FIFO, SPI speeds, UART output | 6/6 pass |
| Unit | sync FIFO, dual-clock FIFO (two depths), frequency counter (two widths) | 29/29 pass, 1 skipped on purpose (counter-wrap test only runs on the narrow build) |
| Mutation | 27 deliberate bugs across the host link, registers, UART, NCO, FIFOs and counter | 27/27 caught |

Not covered yet:

- **Gate-level simulation and precheck:** these run in CI after the GDS build, which hasn't passed yet.
- **Clock-domain crossings:** simulation can't show metastability. The dual-clock FIFO and the frequency counter need a formal proof and multi-clock timing constraints before they go into the top level. For now they're unit-tested only.
- **Real hardware:** none of this has been on a board yet.
