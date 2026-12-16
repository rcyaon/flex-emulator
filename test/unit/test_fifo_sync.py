# SPDX-License-Identifier: Apache-2.0
"""fe_fifo_sync against a queue model, cycle by cycle."""

import os
import random
from collections import deque

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer

LOG2_DEPTH = int(os.environ.get("FE_LOG2_DEPTH", "3"))
WIDTH = int(os.environ.get("FE_WIDTH", "8"))
DEPTH = 1 << LOG2_DEPTH


async def reset(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.wr_valid.value = 0
    dut.wr_data.value = 0
    dut.rd_ready.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    dut.rst_n.value = 1
    await FallingEdge(dut.clk)


async def run(dut, model, rng, cycles, p_write, p_read):
    """Drive random traffic and check every output every cycle."""
    for _ in range(cycles):
        wr_valid = rng.random() < p_write
        rd_ready = rng.random() < p_read
        wr_data = rng.randrange(1 << WIDTH)
        dut.wr_valid.value = int(wr_valid)
        dut.wr_data.value = wr_data
        dut.rd_ready.value = int(rd_ready)
        await Timer(1, unit="ns")  # let the combinational outputs settle

        wr_ready = int(dut.wr_ready.value)
        rd_valid = int(dut.rd_valid.value)
        assert int(dut.level.value) == len(model)
        assert wr_ready == (len(model) < DEPTH)
        assert rd_valid == (len(model) > 0)
        if rd_valid:
            assert int(dut.rd_data.value) == model[0]

        # what the coming clock edge will do
        if rd_valid and rd_ready:
            model.popleft()
        if wr_valid and wr_ready:
            model.append(wr_data)
        await FallingEdge(dut.clk)


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_reset(dut):
    await reset(dut)
    assert int(dut.rd_valid.value) == 0
    assert int(dut.wr_ready.value) == 1
    assert int(dut.level.value) == 0


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_fill_then_drain(dut):
    await reset(dut)
    model = deque()
    rng = random.Random(1)
    await run(dut, model, rng, 3 * DEPTH, p_write=1.0, p_read=0.0)
    assert len(model) == DEPTH
    await run(dut, model, rng, 3 * DEPTH, p_write=0.0, p_read=1.0)
    assert len(model) == 0


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_random_traffic(dut):
    await reset(dut)
    model = deque()
    rng = random.Random(2)
    for p_write, p_read in ((0.5, 0.5), (0.9, 0.3), (0.3, 0.9), (1.0, 1.0), (0.7, 0.7)):
        await run(dut, model, rng, 3000, p_write, p_read)


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_reset_empties(dut):
    await reset(dut)
    model = deque()
    await run(dut, model, random.Random(3), DEPTH, p_write=1.0, p_read=0.0)
    dut.wr_valid.value = 0
    dut.rd_ready.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 2)
    dut.rst_n.value = 1
    await FallingEdge(dut.clk)
    assert int(dut.rd_valid.value) == 0
    assert int(dut.level.value) == 0
    await run(dut, deque(), random.Random(4), 200, 0.6, 0.6)
