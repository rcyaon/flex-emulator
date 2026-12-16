# SPDX-License-Identifier: Apache-2.0
"""Integration tests for the top level.

These use the top-level pins only, so the same file runs on the gate-level
netlist in CI.  Unit tests for the leaf modules live in test/unit.
"""

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer

import fe_host as fe

CLK_PS = 16_666  # 60 MHz
F_CLK = 1e12 / CLK_PS


async def start(dut, half_period_ps=83_000):
    """Clock, reset, and a host on the SPI pins."""
    cocotb.start_soon(Clock(dut.clk, CLK_PS, unit="ps").start())
    pins = fe.Pins(dut)
    dut.ena.value = 1
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)
    # Put the host at an arbitrary phase relative to clk.
    await Timer(random.randrange(1, CLK_PS), unit="ps")
    return fe.SpiHost(dut, pins, half_period_ps)


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_reset_state(dut):
    """Outputs after reset: UART idle high, MISO low, no pin driven."""
    await start(dut)
    assert fe.out_bit(dut, fe.UART_TX) == 1
    assert fe.out_bit(dut, fe.MISO) == 0
    assert int(dut.uio_oe.value) == 0
    assert int(dut.uio_out.value) == 0


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_registers(dut):
    """ID, scratch, and burst access with and without address increment."""
    host = await start(dut)

    assert await host.read1(fe.ID) == fe.ID_VALUE
    assert await host.read1(fe.VERSION) == fe.VERSION_VALUE
    assert await host.read(fe.ID, 2) == [fe.ID_VALUE, fe.VERSION_VALUE]

    for value in (0x00, 0xFF, 0xA5, 0x5A, 0x01, 0x80):
        await host.write(fe.SCRATCH, value)
        assert await host.read1(fe.SCRATCH) == value

    # burst write with increment, then read back both ways
    await host.write(fe.BAUD0, [0x12, 0x34, 0x56])
    assert await host.read(fe.BAUD0, 3) == [0x12, 0x34, 0x56]
    assert await host.read1(fe.BAUD1) == 0x34
    # without increment the same register is read again and again
    assert await host.read(fe.BAUD2, 3, inc=False) == [0x56, 0x56, 0x56]
    # without increment a burst write lands on one register, last byte wins
    await host.write(fe.SCRATCH, [0x11, 0x22, 0x33], inc=False)
    assert await host.read1(fe.SCRATCH) == 0x33
    assert await host.read(fe.BAUD0, 3) == [0x12, 0x34, 0x56]

    # unmapped addresses read as zero and ignore writes
    await host.write(0x3F, 0xEE)
    assert await host.read1(0x3F) == 0x00
    assert await host.read1(fe.SCRATCH) == 0x33


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_aborted_transactions(dut):
    """Raising CS_N mid-byte must not write anything."""
    host = await start(dut)
    await host.write(fe.SCRATCH, 0x77)

    # command byte complete, data byte cut off after 5 bits
    await host.begin()
    await host.byte(0x40 | fe.SCRATCH)
    for bit in (1, 0, 1, 0, 1):
        host.pins.set(fe.MOSI, bit)
        await Timer(host.half, unit="ps")
        host.pins.set(fe.SCK, 1)
        await Timer(host.half, unit="ps")
        host.pins.set(fe.SCK, 0)
    await host.end()
    assert await host.read1(fe.SCRATCH) == 0x77

    # command byte itself cut off; the next transaction must still parse
    await host.begin()
    for bit in (0, 1, 0):
        host.pins.set(fe.MOSI, bit)
        await Timer(host.half, unit="ps")
        host.pins.set(fe.SCK, 1)
        await Timer(host.half, unit="ps")
        host.pins.set(fe.SCK, 0)
    await host.end()
    assert await host.read1(fe.SCRATCH) == 0x77
    assert await host.read1(fe.ID) == fe.ID_VALUE


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_echo_fifo(dut):
    """Echo FIFO: order, flags, and no byte lost to the read prefetch."""
    host = await start(dut)

    status = await host.read1(fe.STATUS)
    assert status & fe.ST_ECHO_VALID == 0
    assert status & fe.ST_TX_EMPTY

    # empty FIFO reads as zero and stays empty
    assert await host.read(fe.ECHO, 2, inc=False) == [0, 0]

    data = [0xC0 + i for i in range(8)]
    await host.write(fe.ECHO, data, inc=False)
    status = await host.read1(fe.STATUS)
    assert status & fe.ST_ECHO_VALID and status & fe.ST_ECHO_FULL
    assert status & fe.ST_ECHO_OVF == 0

    # a ninth byte does not fit: dropped, and the sticky flag says so
    await host.write(fe.ECHO, 0xEE)
    assert (await host.read1(fe.STATUS)) & fe.ST_ECHO_OVF
    await host.write(fe.STATUS, 0x00)
    assert (await host.read1(fe.STATUS)) & fe.ST_ECHO_OVF == 0

    # A read command with no data clocks must not pop anything.
    await host.begin()
    await host.byte(0x80 | fe.ECHO)
    await host.end()

    # Reads split across transactions of different lengths: nothing skipped.
    got = await host.read(fe.ECHO, 1, inc=False)
    got += await host.read(fe.ECHO, 3, inc=False)
    for _ in range(4):
        got += await host.read(fe.ECHO, 1, inc=False)
    assert got == data, f"echo returned {got}"

    status = await host.read1(fe.STATUS)
    assert status & (fe.ST_ECHO_VALID | fe.ST_ECHO_FULL) == 0
    assert await host.read1(fe.ECHO) == 0

    # Reading past the end returns zeros and leaves the FIFO consistent.
    await host.write(fe.ECHO, [0x31, 0x32], inc=False)
    # partly filled: has data, not full, and the transmit side is untouched
    status = await host.read1(fe.STATUS)
    assert status == fe.ST_ECHO_VALID | fe.ST_TX_EMPTY, f"status {status:#04x}"
    assert await host.read(fe.ECHO, 4, inc=False) == [0x31, 0x32, 0, 0]
    await host.write(fe.ECHO, [0x41, 0x42, 0x43], inc=False)
    assert await host.read(fe.ECHO, 3, inc=False) == [0x41, 0x42, 0x43]

    # With increment, the burst walks on past ECHO after one pop.
    await host.write(fe.ECHO, [0x51, 0x52], inc=False)
    got = await host.read(fe.ECHO, 2)  # ECHO, then the unmapped 0x0E
    assert got == [0x51, 0x00]
    assert await host.read1(fe.ECHO) == 0x52


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_spi_speeds(dut):
    """Random traffic at several SCK rates, up to the documented limit."""
    host = await start(dut)
    rng = random.Random(1234)
    # 8.4, 10, 25 and 120 clk periods per SCK period, none a multiple of clk
    for half in (70_000, 83_333, 211_000, 1_000_003):
        host.half = half
        for _ in range(12):
            await Timer(rng.randrange(1, CLK_PS), unit="ps")
            value = rng.randrange(256)
            await host.write(fe.SCRATCH, value)
            assert await host.read1(fe.SCRATCH) == value, f"half period {half} ps"
        block = [rng.randrange(256) for _ in range(3)]
        await host.write(fe.BAUD0, block)
        assert await host.read(fe.BAUD0, 3) == block, f"half period {half} ps"


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_uart_tx(dut):
    """Bytes pushed through the host come out as 8N1 at the programmed rate."""
    host = await start(dut)

    baud = 1_000_000
    inc = fe.baud_to_inc(baud, F_CLK)
    bit_ps = (1 << fe.NCO_BITS) / inc * CLK_PS
    await host.write(fe.BAUD0, [inc & 0xFF, (inc >> 8) & 0xFF, (inc >> 16) & 0xFF])

    log = []
    stop = [False]
    cocotb.start_soon(fe.record_bit(dut, fe.UART_TX, log, stop))

    # Tick disabled: nine bytes fit (eight in the FIFO, one in the holding
    # register), the tenth is dropped and flagged, and nothing is sent yet.
    message = [0x48, 0x69, 0x21, 0x00, 0xFF, 0x55, 0xAA, 0x0D, 0x0A]
    await host.write(fe.TXDATA, message, inc=False)
    status = await host.read1(fe.STATUS)
    assert status == fe.ST_TX_FULL | fe.ST_UART_BUSY, f"status {status:#04x}"
    await host.write(fe.TXDATA, 0xEE)
    assert (await host.read1(fe.STATUS)) & fe.ST_TX_OVF
    await host.write(fe.STATUS, 0)
    assert len(log) == 1 and log[0][1] == 1, "UART moved while the tick was off"

    await host.write(fe.CTRL, 0x01)
    await Timer(int((len(message) * 10 + 3) * bit_ps), unit="ps")
    stop[0] = True

    status = await host.read1(fe.STATUS)
    assert status == fe.ST_TX_EMPTY, f"status {status:#04x}"

    # Every tick lands on the clk grid, up to one clk late.  The recorder adds
    # the same half-clk offset to every edge, which cancels.
    tol = CLK_PS + 100
    data, starts = fe.uart_decode(log, bit_ps, tol_ps=tol)
    assert data == message, f"UART sent {[hex(b) for b in data]}"

    # Back-to-back frames: exactly ten bit times from start bit to start bit.
    for a, b in zip(starts, starts[1:]):
        assert abs((b - a) - 10 * bit_ps) <= tol, f"frame spacing {b - a} ps"

    # Long-run rate: the fractional tick must not drift.
    span = starts[-1] - starts[0]
    ideal = (len(message) - 1) * 10 * bit_ps
    assert abs(span - ideal) <= tol, f"drift over the burst: {span - ideal:.0f} ps"
