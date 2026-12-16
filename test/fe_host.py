# SPDX-License-Identifier: Apache-2.0
"""Pin-level host model for the flex-emulator tests.

Everything here goes through the top-level pins only (ui_in, uo_out), so the
same code runs against the RTL and against the gate-level netlist.  The SPI
controller is deliberately asynchronous to the chip clock: its timing comes
from Timer, never from clk edges.
"""

from cocotb.triggers import FallingEdge, Timer
from cocotb.utils import get_sim_time

# ui_in bit numbers
SCK = 0
CS_N = 1
MOSI = 2

# uo_out bit numbers
MISO = 0
UART_TX = 4

# register addresses (keep in step with src/fe_regs.v)
ID = 0x00
VERSION = 0x01
SCRATCH = 0x02
STATUS = 0x03
CTRL = 0x04
BAUD0 = 0x08
BAUD1 = 0x09
BAUD2 = 0x0A
TXDATA = 0x0C
ECHO = 0x0D

# STATUS bits
ST_TX_FULL = 1 << 0
ST_TX_EMPTY = 1 << 1
ST_UART_BUSY = 1 << 2
ST_ECHO_VALID = 1 << 3
ST_ECHO_FULL = 1 << 4
ST_TX_OVF = 1 << 5
ST_ECHO_OVF = 1 << 6

ID_VALUE = 0xFE
VERSION_VALUE = 0x01
NCO_BITS = 24


def baud_to_inc(baud, f_clk):
    """Tick increment for a bit rate, as written to BAUD2..BAUD0."""
    return round(baud * (1 << NCO_BITS) / f_clk)


class Pins:
    """Shadow copy of ui_in, so several coroutines can each own a few bits."""

    def __init__(self, dut, value=1 << CS_N):
        self.dut = dut
        self.value = value
        dut.ui_in.value = value

    def set(self, bit, level):
        self.value = (self.value & ~(1 << bit)) | ((level & 1) << bit)
        self.dut.ui_in.value = self.value


def out_bit(dut, bit):
    return (int(dut.uo_out.value) >> bit) & 1


class SpiHost:
    """SPI mode 0 controller for the host link."""

    def __init__(self, dut, pins, half_period_ps=83_000):
        self.dut = dut
        self.pins = pins
        self.half = half_period_ps

    async def _wait(self, ps):
        await Timer(ps, unit="ps")

    async def begin(self):
        self.pins.set(SCK, 0)
        self.pins.set(CS_N, 0)
        await self._wait(self.half)

    async def end(self):
        await self._wait(self.half)
        self.pins.set(CS_N, 1)
        # CS_N has to be seen high by the chip before the next transaction.
        await self._wait(2 * self.half)

    async def byte(self, value):
        """Shift one byte out on MOSI and return the byte that came back."""
        got = 0
        for i in range(7, -1, -1):
            self.pins.set(MOSI, (value >> i) & 1)
            await self._wait(self.half)
            # Sample MISO just before the rising edge, like a real controller.
            got = (got << 1) | out_bit(self.dut, MISO)
            self.pins.set(SCK, 1)
            await self._wait(self.half)
            self.pins.set(SCK, 0)
        return got

    async def write(self, addr, data, inc=True):
        """Write one byte or a list of bytes starting at addr."""
        if isinstance(data, int):
            data = [data]
        await self.begin()
        await self.byte((0x40 if inc else 0x00) | (addr & 0x3F))
        for b in data:
            await self.byte(b)
        await self.end()

    async def read(self, addr, n=1, inc=True):
        """Read n bytes starting at addr; returns a list."""
        await self.begin()
        await self.byte(0x80 | (0x40 if inc else 0x00) | (addr & 0x3F))
        got = [await self.byte(0x00) for _ in range(n)]
        await self.end()
        return got

    async def read1(self, addr):
        return (await self.read(addr, 1))[0]


async def record_bit(dut, bit, log, stop):
    """Log (time_ps, level) every time uo_out[bit] changes.

    Sampled on falling clk edges, so times are good to one clk period.  Runs
    until stop[0] is set.
    """
    last = None
    while not stop[0]:
        await FallingEdge(dut.clk)
        level = out_bit(dut, bit)
        if level != last:
            log.append((get_sim_time(unit="ps"), level))
            last = level


def uart_decode(log, bit_ps, tol_ps):
    """Decode 8N1 frames from an edge log and check every edge's timing.

    Returns (bytes, start_times_ps).  Raises AssertionError if a stop bit is
    low or an edge is further than tol_ps from the ideal bit grid of its frame.
    """

    def level_at(t):
        level = log[0][1]
        for when, lv in log:
            if when > t:
                break
            level = lv
        return level

    data = []
    starts = []
    i = 1  # log[0] is the initial level
    while i < len(log):
        t0, lv = log[i]
        if lv != 0:
            i += 1
            continue
        # falling edge while idle: a start bit
        value = 0
        for k in range(8):
            value |= level_at(t0 + (1.5 + k) * bit_ps) << k
        assert level_at(t0 + 9.5 * bit_ps) == 1, f"stop bit low in frame starting at {t0} ps"
        # every edge inside the frame must sit on the bit grid
        j = i + 1
        while j < len(log) and log[j][0] < t0 + 9.5 * bit_ps:
            off = log[j][0] - t0
            err = abs(off - round(off / bit_ps) * bit_ps)
            assert err <= tol_ps, f"edge {off} ps into frame is {err:.0f} ps off the bit grid"
            j += 1
        data.append(value)
        starts.append(t0)
        i = j
    return data, starts
