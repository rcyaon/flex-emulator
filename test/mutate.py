#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Mutation check: break the RTL in known ways and confirm the tests notice.

    python3 test/mutate.py            run every mutant
    python3 test/mutate.py fifo       only mutants whose name contains "fifo"

Each mutant is one text substitution in one source file, applied to a
throwaway copy of the repository (the working tree is never touched), followed
by the test target that ought to catch it.  A mutant that still passes is a
hole in the tests, or a piece of logic nothing depends on.  Add a mutant
whenever a module gains a behaviour worth protecting.

Not part of CI: a full run takes a few minutes.
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
RUN_TIMEOUT_S = 180

# (name, file, old text, new text, test target)
#   target "top"        -> make in test/
#   target "unit:<u>"   -> make <u> in test/unit
MUTANTS = [
    ("host: side effect at fetch instead of delivery", "src/fe_spi_host.v",
     "assign bus_rd    = rd_p;", "assign bus_rd    = fetch_p;", "top"),
    ("host: write address never increments", "src/fe_spi_host.v",
     "if (wr_p && inc) addr <= addr + 6'd1;", "", "top"),
    ("host: read address never increments", "src/fe_spi_host.v",
     "addr    <= addr + {5'd0, inc};", "addr    <= addr;", "top"),
    ("host: MISO shifted on the wrong edge", "src/fe_spi_host.v",
     "if (sck_fall) begin\n          miso  <= tx_sr[7];", "if (sck_rise) begin\n          miso  <= tx_sr[7];", "top"),
    ("host: aborted byte still writes", "src/fe_spi_host.v",
     "wire       byte_done = sck_rise && (bitcnt == 3'd7);", "wire       byte_done = sck_rise && (bitcnt[1:0] == 2'd3);", "top"),
    ("regs: sticky flags never clear", "src/fe_regs.v",
     "tx_ovf   <= 1'b0;\n            echo_ovf <= 1'b0;", "tx_ovf   <= tx_ovf;\n            echo_ovf <= echo_ovf;", "top"),
    ("regs: echo overflow not flagged", "src/fe_regs.v",
     "A_ECHO:    if (echo_full) echo_ovf <= 1'b1;", "A_ECHO:    ;", "top"),
    ("regs: tx overflow not flagged", "src/fe_regs.v",
     "A_TXDATA:  if (tx_full) tx_ovf <= 1'b1;", "A_TXDATA:  ;", "top"),
    ("regs: status bits swapped", "src/fe_regs.v",
     "echo_full, echo_valid, uart_busy, tx_empty, tx_full};", "echo_valid, echo_full, uart_busy, tx_empty, tx_full};", "top"),
    ("regs: any read pops the echo fifo", "src/fe_regs.v",
     "if (fetch) echo_fetched <= (addr == A_ECHO) && echo_valid;", "if (fetch) echo_fetched <= echo_valid;", "top"),
    ("regs: empty echo fifo read as stale data", "src/fe_regs.v",
     "A_ECHO:    rdata = echo_valid ? echo_head : 8'h00;", "A_ECHO:    rdata = echo_head;", "top"),
    ("uart: frame one bit short", "src/fe_uart_tx.v",
     "cnt     <= 4'd10;", "cnt     <= 4'd9;", "top"),
    ("uart: sends MSB first", "src/fe_uart_tx.v",
     "sr      <= {1'b1, hold};", "sr      <= {1'b1, hold[0], hold[1], hold[2], hold[3], hold[4], hold[5], hold[6], hold[7]};", "top"),
    ("uart: no holding register reuse (extra idle bit)", "src/fe_uart_tx.v",
     "end else if (pending) begin", "end else if (pending && cnt == 4'd0) begin", "top"),
    ("nco: tick from the wrong bit", "src/fe_tick_nco.v",
     "tick <= sum[W];", "tick <= sum[W-1];", "top"),
    ("nco: enable ignored", "src/fe_tick_nco.v",
     "end else if (!en) begin", "end else if (1'b0) begin", "top"),
    ("nco: accumulator one bit narrow", "src/fe_tick_nco.v",
     "acc  <= sum[W-1:0];", "acc  <= {1'b0, sum[W-2:0]};", "top"),
    ("sync fifo: never full", "src/fe_fifo_sync.v",
     "assign wr_ready = !level[LOG2_DEPTH];", "assign wr_ready = 1'b1;", "unit:fifo_sync"),
    ("sync fifo: reads the wrong slot", "src/fe_fifo_sync.v",
     "assign rd_data  = mem[rptr[LOG2_DEPTH-1:0]*WIDTH+:WIDTH];", "assign rd_data  = mem[wptr[LOG2_DEPTH-1:0]*WIDTH+:WIDTH];", "unit:fifo_sync"),
    ("async fifo: full mask wrong", "src/fe_fifo_async.v",
     "localparam [PW-1:0] FULL_MASK = 3 << (PW - 2);", "localparam [PW-1:0] FULL_MASK = 1 << (PW - 1);", "unit:fifo_async"),
    ("async fifo: full mask wrong (min depth)", "src/fe_fifo_async.v",
     "localparam [PW-1:0] FULL_MASK = 3 << (PW - 2);", "localparam [PW-1:0] FULL_MASK = 1 << (PW - 1);", "unit:fifo_async_min"),
    ("async fifo: empty from the stale pointer", "src/fe_fifo_async.v",
     "rempty <= (rgray_nxt == wgray_r);", "rempty <= (rgray == wgray_r);", "unit:fifo_async"),
    ("async fifo: full from the stale pointer", "src/fe_fifo_async.v",
     "wfull <= (wgray_nxt == (rgray_w ^ FULL_MASK));", "wfull <= (wgray == (rgray_w ^ FULL_MASK));", "unit:fifo_async"),
    ("async fifo: write ignores full", "src/fe_fifo_async.v",
     "wire                   do_wr = wr_valid && !wfull;", "wire                   do_wr = wr_valid;", "unit:fifo_async"),
    ("freq counter: gate one cycle long", "src/fe_freq_counter.v",
     "if (gate_cnt == GATE_ONE) begin", "if (gate_cnt == {GATE_W{1'b0}}) begin", "unit:freq_counter"),
    ("freq counter: no wrap-safe subtraction", "src/fe_freq_counter.v",
     "count <= bin_r - snap;", "count <= (bin_r >= snap) ? (bin_r - snap) : {CNT_W{1'b0}};", "unit:freq_counter_small"),
    ("freq counter: start accepted while busy", "src/fe_freq_counter.v",
     "end else begin\n        gate_cnt <= gate_cnt - GATE_ONE;", "end else begin\n        gate_cnt <= start ? gate_len : gate_cnt - GATE_ONE;", "unit:freq_counter"),
]


def run(target, repo):
    """True if the tests pass on this copy of the repo."""
    if target == "top":
        cwd = repo / "test"
        cmd = "make clean >/dev/null 2>&1; make 2>&1 && python3 -m cocotb_tools.check_results results.xml"
    else:
        cwd = repo / "test" / "unit"
        cmd = f"make clean >/dev/null 2>&1; make {target.split(':', 1)[1]} 2>&1"
    try:
        p = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=RUN_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return False  # a hang is a failure too
    return p.returncode == 0


def main():
    wanted = sys.argv[1] if len(sys.argv) > 1 else ""
    mutants = [m for m in MUTANTS if wanted in m[0]]
    survivors = []
    for name, rel, old, new, target in mutants:
        with tempfile.TemporaryDirectory() as tmp:
            repo = pathlib.Path(tmp) / "repo"
            shutil.copytree(
                REPO,
                repo,
                ignore=shutil.ignore_patterns(".git", "sim_build", "__pycache__", "*.fst", "results*.xml", "runs"),
            )
            f = repo / rel
            text = f.read_text()
            if text.count(old) != 1:
                print(f"STALE     {name}: pattern found {text.count(old)} times in {rel}", flush=True)
                survivors.append(name)
                continue
            f.write_text(text.replace(old, new))
            passed = run(target, repo)
        print(f"{'SURVIVED' if passed else 'killed':9s} {name}  [{target}]", flush=True)
        if passed:
            survivors.append(name)
    print(f"\n{len(mutants) - len(survivors)} of {len(mutants)} mutants killed")
    if survivors:
        print("not killed:", *survivors, sep="\n  ")
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
