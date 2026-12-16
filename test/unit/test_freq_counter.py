# SPDX-License-Identifier: Apache-2.0
"""fe_freq_counter: count accuracy against known clock ratios."""

import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, Timer

CNT_W = int(os.environ.get("FE_CNT_W", "20"))
GATE_W = int(os.environ.get("FE_GATE_W", "16"))
REF_PS = 16_666  # 60 MHz reference


_clocks = []


async def reset(dut, meas_period_ps, phase_ps=1234):
    """Reset with a fresh reference clock and (optionally) a measured clock.

    Clocks left over from an earlier call in the same test are cancelled
    first, otherwise two drivers would fight over the same signal.
    """
    while _clocks:
        _clocks.pop().cancel()
    dut.start.value = 0
    dut.gate_len.value = 0
    dut.clk_meas.value = 0
    dut.rst_n.value = 0
    _clocks.append(cocotb.start_soon(Clock(dut.clk, REF_PS, unit="ps").start()))
    if meas_period_ps:
        await Timer(phase_ps, unit="ps")
        _clocks.append(cocotb.start_soon(Clock(dut.clk_meas, meas_period_ps, unit="ps").start()))
    await ClockCycles(dut.clk, 4)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 4)
    if meas_period_ps:
        # the measured domain needs two of its own edges to leave reset
        await Timer(3 * meas_period_ps, unit="ps")


async def measure(dut, gate_len):
    """Run one measurement; returns (count, cycles from start to done)."""
    await FallingEdge(dut.clk)
    dut.gate_len.value = gate_len & ((1 << GATE_W) - 1)
    dut.start.value = 1
    await FallingEdge(dut.clk)
    dut.start.value = 0
    assert int(dut.busy.value) == 1
    assert int(dut.done.value) == 0
    limit = (gate_len if gate_len else 1 << GATE_W) + 4
    cycles = 0
    while int(dut.busy.value):
        assert cycles < limit, f"still busy {cycles} cycles into a gate of {gate_len}"
        await FallingEdge(dut.clk)
        cycles += 1
    assert int(dut.done.value) == 1
    return int(dut.count.value), cycles


def expected(gate_len, meas_period_ps):
    return gate_len * REF_PS / meas_period_ps


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_ratios(dut):
    """Count is within one of gate * f_meas / f_ref for a spread of ratios."""
    max_count = (1 << CNT_W) - 1
    max_gate = 1 << GATE_W
    rng = random.Random(5)
    # 13.7 MHz, about equal, 143 MHz, 200 MHz, 1 MHz
    for meas_ps in (73_000, 16_670, 6_994, 5_000, 1_000_002):
        await reset(dut, meas_ps, phase_ps=rng.randrange(1, meas_ps))
        gates = [1, 2, 3, 16, 100, 1000, 4096]
        for gate in gates:
            if gate >= max_gate or expected(gate, meas_ps) > max_count:
                continue
            for _ in range(3):
                await ClockCycles(dut.clk, rng.randrange(1, 9))
                count, cycles = await measure(dut, gate)
                want = expected(gate, meas_ps)
                assert abs(count - want) <= 1.0001, (
                    f"meas {meas_ps} ps, gate {gate}: counted {count}, expected {want:.2f}"
                )
                assert cycles == gate, f"gate {gate} took {cycles} cycles"


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_gate_zero_is_full_scale(dut):
    """gate_len = 0 means 2**GATE_W cycles."""
    meas_ps = 73_000 if CNT_W >= 16 else 300_000
    await reset(dut, meas_ps)
    count, cycles = await measure(dut, 0)
    assert cycles == 1 << GATE_W
    want = expected(1 << GATE_W, meas_ps)
    assert abs(count - want) <= 1.0001, f"counted {count}, expected {want:.2f}"


# Only worth running on the narrow-counter build, where wraps are frequent.
@cocotb.test(skip=CNT_W > 10, timeout_time=20, timeout_unit="ms")
async def test_counter_wraps(dut):
    """Measurements that straddle a wrap of the free-running counter."""
    meas_ps = 5_000
    gate = min(32, (1 << GATE_W) - 1)
    await reset(dut, meas_ps)
    assert expected(gate, meas_ps) < (1 << CNT_W) - 1
    rng = random.Random(6)
    for _ in range(60):
        await ClockCycles(dut.clk, rng.randrange(1, 40))
        count, _ = await measure(dut, gate)
        want = expected(gate, meas_ps)
        assert abs(count - want) <= 1.0001, f"counted {count}, expected {want:.2f}"


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_stopped_clock_counts_zero(dut):
    await reset(dut, None)
    count, _ = await measure(dut, 50)
    assert count == 0


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_clock_stops_mid_gate(dut):
    """A clock that dies during the gate gives a short count, not garbage."""
    meas_ps = 20_000
    await reset(dut, None)
    gate = min(60, (1 << GATE_W) - 1)

    async def burst(edges):
        for _ in range(edges):
            dut.clk_meas.value = 1
            await Timer(meas_ps // 2, unit="ps")
            dut.clk_meas.value = 0
            await Timer(meas_ps // 2, unit="ps")

    # let the measured domain come out of reset, then go quiet
    await burst(6)
    await ClockCycles(dut.clk, 6)

    await FallingEdge(dut.clk)
    dut.gate_len.value = gate
    dut.start.value = 1
    await FallingEdge(dut.clk)
    dut.start.value = 0
    await burst(7)
    for _ in range(gate + 4):
        if not int(dut.busy.value):
            break
        await FallingEdge(dut.clk)
    assert not int(dut.busy.value)
    assert int(dut.count.value) == 7


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_start_while_busy_is_ignored(dut):
    meas_ps = 16_670
    await reset(dut, meas_ps)
    gate = min(40, (1 << GATE_W) - 1)
    await FallingEdge(dut.clk)
    dut.gate_len.value = gate
    dut.start.value = 1
    await FallingEdge(dut.clk)
    # keep start asserted, and change gate_len, for the whole measurement
    dut.gate_len.value = 5
    cycles = 0
    while int(dut.busy.value):
        assert cycles <= gate, "start or gate_len changed a measurement in progress"
        await FallingEdge(dut.clk)
        cycles += 1
    assert cycles == gate
    assert abs(int(dut.count.value) - expected(gate, meas_ps)) <= 1.0001
    # start is still high, so the next measurement begins right away
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    assert int(dut.busy.value) == 1
    dut.start.value = 0
