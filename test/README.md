# Sample testbench for a Tiny Tapeout project

This is a sample testbench for a Tiny Tapeout project. It uses [cocotb](https://docs.cocotb.org/en/stable/) to drive the DUT and check the outputs.
See below to get started or for more information, check the [website](https://tinytapeout.com/hdl/testing/).

## Setting up

1. Edit [Makefile](Makefile) and modify `PROJECT_SOURCES` to point to your Verilog files.
2. Edit [tb.v](tb.v) and replace `tt_um_example` with your module name.

## How to run

To run the RTL simulation:

```sh
make -B
```

To run gatelevel simulation, first harden your project and copy `../runs/wokwi/results/final/verilog/gl/{your_module_name}.v` to `gate_level_netlist.v`.

Then run:

```sh
make -B GATES=yes
```

If you wish to save the waveform in VCD format instead of FST format, edit tb.v to use `$dumpfile("tb.vcd");` and then run:

```sh
make -B FST=
```

This will generate `tb.vcd` instead of `tb.fst`.

## How to view the waveform file

Using GTKWave

```sh
gtkwave tb.fst tb.gtkw
```

Using Surfer

```sh
surfer tb.fst
```

## flex-emulator tests

Three layers, all cocotb on Icarus Verilog:

- **Integration** (`test.py`, this directory, `make -B`). Drives the top level through its pins only, with
  an SPI controller that is asynchronous to the chip clock, so the same file also runs on the gate-level
  netlist in CI. `fe_host.py` is the pin-level host model the tests share.
- **Unit** (`unit/`, `make -C unit`). One run per leaf module, with the module itself as the simulation top.
  Run a single one with `make -C unit fifo_async`.
- **Mutation check** (`python3 mutate.py`). Breaks the RTL in known ways, one at a time, on a throwaway
  copy of the repository, and confirms a test fails each time. A mutant that survives is a hole in the
  tests or logic nothing depends on. It takes a few minutes and is not part of CI. Add a mutant whenever
  a module gains a behaviour worth protecting.

What simulation cannot show: metastability, and whether the clock-domain crossings are constrained
correctly. The dual-clock FIFO and the frequency counter still need a formal proof and a multi-clock SDC
before they go into the top level.
