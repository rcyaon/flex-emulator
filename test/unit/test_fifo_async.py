# SPDX-License-Identifier: Apache-2.0
"""fe_fifo_async with unrelated clocks, random stalls, and a stopped write clock.

A simulation cannot show metastability, so this checks the pointer logic and
the handshakes, not the synchronizers themselves.  The crossing also needs a
formal proof and the right SDC before it can be trusted.
"""

import os
import random
from collections import deque

import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer

LOG2_DEPTH = int(os.environ.get("FE_LOG2_DEPTH", "3"))
WIDTH = int(os.environ.get("FE_WIDTH", "8"))
DEPTH = 1 << LOG2_DEPTH


class GappedClock:
    """A clock that can be paused (low) and resumed."""

    def __init__(self, signal, period_ps):
        self.signal = signal
        self.half = period_ps // 2
        self.running = True

    async def run(self):
        self.signal.value = 0
        while True:
            await Timer(self.half, unit="ps")
            if self.running:
                self.signal.value = 1
            await Timer(self.half, unit="ps")
            self.signal.value = 0


class Bench:
    def __init__(self, dut, wperiod_ps, rperiod_ps, seed):
        self.dut = dut
        self.rng = random.Random(seed)
        self.model = deque()
        self.written = 0
        self.read = 0
        self.wclk = GappedClock(dut.wclk, wperiod_ps)
        self.rclk = GappedClock(dut.rclk, rperiod_ps)
        self.rperiod = rperiod_ps
        self.wperiod = wperiod_ps

    async def reset(self):
        dut = self.dut
        dut.wr_valid.value = 0
        dut.wr_data.value = 0
        dut.rd_ready.value = 0
        dut.wrst_n.value = 0
        dut.rrst_n.value = 0
        cocotb.start_soon(self.wclk.run())
        # an arbitrary phase between the two clocks
        await Timer(self.rng.randrange(1, 5000), unit="ps")
        cocotb.start_soon(self.rclk.run())
        for _ in range(3):
            await RisingEdge(dut.wclk)
            await RisingEdge(dut.rclk)
        dut.wrst_n.value = 1
        dut.rrst_n.value = 1

    async def writer(self, count, p_valid):
        """Offer `count` words, each accepted exactly once."""
        dut = self.dut
        sent = 0
        refused = 0
        while sent < count:
            await FallingEdge(dut.wclk)
            # Nothing in these tests keeps the FIFO full for long.
            assert refused < 20_000, "writer starved: wr_ready never came back"
            refused += 1
            if self.rng.random() < p_valid:
                data = self.rng.randrange(1 << WIDTH)
                dut.wr_valid.value = 1
                dut.wr_data.value = data
                # wr_ready is a flop: its value now is its value at the next edge
                if int(dut.wr_ready.value):
                    self.model.append(data)
                    self.written += 1
                    sent += 1
                    refused = 0
            else:
                dut.wr_valid.value = 0
        await FallingEdge(dut.wclk)
        dut.wr_valid.value = 0

    async def reader(self, p_ready, stop):
        """Pop whenever data is offered and we feel like it; check each word."""
        dut = self.dut
        while True:
            await FallingEdge(dut.rclk)
            if stop[0]:
                dut.rd_ready.value = 0
                return
            ready = self.rng.random() < p_ready
            dut.rd_ready.value = int(ready)
            if int(dut.rd_valid.value):
                assert self.model, "FIFO offers data that was never written"
                assert int(dut.rd_data.value) == self.model[0], "head word is wrong"
                if ready:
                    self.model.popleft()
                    self.read += 1

    async def drain(self, max_rclk_cycles=400):
        """Read until the model is empty; fail if the FIFO never delivers."""
        dut = self.dut
        for _ in range(max_rclk_cycles):
            if not self.model:
                break
            await FallingEdge(dut.rclk)
            dut.rd_ready.value = 1
            if int(dut.rd_valid.value):
                assert int(dut.rd_data.value) == self.model.popleft()
                self.read += 1
        await FallingEdge(dut.rclk)
        dut.rd_ready.value = 0
        assert not self.model, f"{len(self.model)} words never came out"


async def traffic(dut, wperiod_ps, rperiod_ps, seed, words, p_valid, p_ready):
    bench = Bench(dut, wperiod_ps, rperiod_ps, seed)
    await bench.reset()
    stop = [False]
    rd = cocotb.start_soon(bench.reader(p_ready, stop))
    await bench.writer(words, p_valid)
    stop[0] = True
    await rd
    await bench.drain()
    assert bench.read == bench.written == words
    # and it ends empty
    await FallingEdge(dut.rclk)
    await FallingEdge(dut.rclk)
    await FallingEdge(dut.rclk)
    assert int(dut.rd_valid.value) == 0


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_fast_writer(dut):
    await traffic(dut, 7_000, 16_666, seed=11, words=1500, p_valid=0.9, p_ready=0.8)


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_fast_reader(dut):
    await traffic(dut, 16_666, 7_000, seed=12, words=1500, p_valid=0.9, p_ready=0.8)


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_nearly_equal_clocks(dut):
    # 0.1 % apart, so the phase sweeps slowly through every alignment
    await traffic(dut, 10_000, 10_010, seed=13, words=3000, p_valid=1.0, p_ready=1.0)


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_very_different_clocks(dut):
    await traffic(dut, 3_000, 50_000, seed=14, words=600, p_valid=1.0, p_ready=0.6)
    await traffic(dut, 50_000, 3_000, seed=15, words=600, p_valid=0.6, p_ready=1.0)


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_fills_to_exactly_depth(dut):
    """With nobody reading, exactly DEPTH words are accepted."""
    bench = Bench(dut, 9_000, 14_000, seed=16)
    await bench.reset()
    accepted = 0
    for _ in range(4 * DEPTH + 8):
        await FallingEdge(dut.wclk)
        dut.wr_valid.value = 1
        data = bench.rng.randrange(1 << WIDTH)
        dut.wr_data.value = data
        if int(dut.wr_ready.value):
            bench.model.append(data)
            accepted += 1
    await FallingEdge(dut.wclk)
    dut.wr_valid.value = 0
    assert accepted == DEPTH, f"accepted {accepted} words into a depth-{DEPTH} FIFO"
    assert int(dut.wr_ready.value) == 0
    await bench.drain()
    # the write side sees the space again after its synchronizer delay
    for _ in range(6):
        await FallingEdge(dut.wclk)
    assert int(dut.wr_ready.value) == 1


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_stopped_write_clock(dut):
    """Words written before wclk stops stay readable; restart works."""
    bench = Bench(dut, 6_000, 16_666, seed=17)
    await bench.reset()
    n = DEPTH - 1 if DEPTH > 2 else DEPTH
    await bench.writer(n, p_valid=1.0)
    # one more edge so the last pointer update is registered, then stop wclk
    await FallingEdge(dut.wclk)
    bench.wclk.running = False
    await Timer(5 * bench.rperiod, unit="ps")
    await bench.drain()
    assert bench.read == n

    # restart: the full/empty view may be stale for a few cycles, never unsafe
    bench.wclk.running = True
    stop = [False]
    rd = cocotb.start_soon(bench.reader(1.0, stop))
    await bench.writer(5 * DEPTH, p_valid=1.0)
    stop[0] = True
    await rd
    await bench.drain()
    assert bench.read == bench.written == n + 5 * DEPTH


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_stopped_read_clock(dut):
    """The writer fills up and holds while rclk is stopped, then recovers."""
    bench = Bench(dut, 6_000, 16_666, seed=18)
    await bench.reset()
    bench.rclk.running = False
    accepted = 0
    for _ in range(3 * DEPTH + 6):
        await FallingEdge(dut.wclk)
        dut.wr_valid.value = 1
        data = bench.rng.randrange(1 << WIDTH)
        dut.wr_data.value = data
        if int(dut.wr_ready.value):
            bench.model.append(data)
            accepted += 1
    await FallingEdge(dut.wclk)
    dut.wr_valid.value = 0
    assert accepted == DEPTH
    bench.rclk.running = True
    await bench.drain()
