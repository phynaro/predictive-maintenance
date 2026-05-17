#!/usr/bin/env python3
"""
Modbus TCP Simulator
--------------------
Simulates a motor + VFD Modbus server so the edge collector can be tested
without real hardware.

Register map (Holding Registers, Unit 1):
    HR:1000:FLOAT32  — Motor Current      (A)     normal ~15A, peak 20A
    HR:1002:FLOAT32  — Motor Voltage      (V)     normal ~400V
    HR:1004:FLOAT32  — Motor Temperature  (°C)    normal ~65°C
    HR:1006:FLOAT32  — Motor Speed RPM    (RPM)   normal ~1450
    HR:1008:FLOAT32  — Motor Power kW     (kW)    normal ~9.5
    HR:1010:FLOAT32  — Output Frequency   (Hz)    normal ~50
    HR:1012:UINT16   — Fault Code                 0 = no fault
    HR:1013:FLOAT32  — Motor Torque       (Nm)    normal ~63
    HR:1015:FLOAT32  — Ambient Temp       (°C)    normal ~28
    HR:1017:FLOAT32  — Speed Set Point    (RPM)   fixed 1450
    HR:1019:FLOAT32  — DC Bus Voltage     (V)     normal ~565
    HR:1021:FLOAT32  — Heatsink Temp      (°C)    normal ~48
    HR:1023:FLOAT32  — VFD Output Current (A)     normal ~15
    HR:1025:FLOAT32  — Input Power Factor         normal ~0.92

Discrete Inputs (Unit 1):
    DI:0:BOOL        — Running status     (1 = running)
    DI:1:BOOL        — Alarm status       (1 = alarm active)

Modes:
    normal      — stable values with ±2% Gaussian noise
    degrading   — values drift toward fault condition over --degrade-mins
    fault       — motor stopped, fault code set

Usage:
    python simulator.py                       # normal mode, port 5020
    python simulator.py --port 502            # run on standard Modbus port
    python simulator.py --mode degrading --degrade-mins 5
    python simulator.py --mode fault
    python simulator.py --help
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import math
import random
import struct
import time
from enum import Enum

from pymodbus.datastore import (
    ModbusSequentialDataBlock,
    ModbusServerContext,
    ModbusSlaveContext,
)
from pymodbus.server import StartAsyncTcpServer

log = logging.getLogger(__name__)


# ── Constants ─────────────────────────────────────────────────────────────────

class Mode(str, Enum):
    NORMAL = "normal"
    DEGRADING = "degrading"
    FAULT = "fault"


# Baseline motor values (realistic 11kW motor + PowerFlex VFD)
BASELINE = {
    "current":         15.0,   # A
    "voltage":        400.0,   # V
    "temperature":     65.0,   # °C
    "speed_rpm":     1450.0,   # RPM
    "power_kw":         9.5,   # kW
    "freq_hz":         50.0,   # Hz
    "fault_code":       0,     # int
    "torque":          63.0,   # Nm
    "ambient_temp":    28.0,   # °C
    "set_point":     1450.0,   # RPM
    "dc_bus":         565.0,   # V
    "heatsink_temp":   48.0,   # °C
    "output_current":  15.0,   # A
    "power_factor":     0.92,  # dimensionless
}

# Fault state (motor tripped)
FAULT_STATE = {
    **BASELINE,
    "current":      0.0,
    "speed_rpm":    0.0,
    "power_kw":     0.0,
    "freq_hz":      0.0,
    "torque":       0.0,
    "fault_code":   3,     # 3 = overcurrent trip (generic)
    "temperature":  95.0,  # stays hot after trip
}


# ── Float ↔ register helpers ──────────────────────────────────────────────────

def float_to_registers(value: float) -> tuple[int, int]:
    """Pack a float32 into two 16-bit big-endian Modbus registers."""
    raw = struct.pack(">f", value)
    hi, lo = struct.unpack(">HH", raw)
    return hi, lo


def set_float(block: ModbusSequentialDataBlock, address: int, value: float) -> None:
    hi, lo = float_to_registers(value)
    block.setValues(address + 1, [hi, lo])   # pymodbus is 1-indexed in setValues


def set_uint16(block: ModbusSequentialDataBlock, address: int, value: int) -> None:
    block.setValues(address + 1, [int(value)])


# ── Simulation logic ──────────────────────────────────────────────────────────

class MotorSimulator:
    def __init__(
        self,
        mode: Mode,
        degrade_mins: float,
        hr_block: ModbusSequentialDataBlock,
        di_block: ModbusSequentialDataBlock,
    ) -> None:
        self._mode = mode
        self._degrade_seconds = degrade_mins * 60.0
        self._hr = hr_block
        self._di = di_block
        self._start_time = time.time()

    def _noise(self, value: float, pct: float = 0.02) -> float:
        """Add Gaussian noise (±pct of value)."""
        return value + random.gauss(0, value * pct)

    def _degrade_factor(self) -> float:
        """
        Returns 0.0 at start → 1.0 when fully degraded.
        Linear ramp over degrade_seconds.
        """
        elapsed = time.time() - self._start_time
        return min(1.0, elapsed / max(1.0, self._degrade_seconds))

    def _get_values(self) -> dict:
        if self._mode == Mode.FAULT:
            return dict(FAULT_STATE)

        v = {k: self._noise(val) for k, val in BASELINE.items()
             if k != "fault_code"}
        v["fault_code"] = 0

        if self._mode == Mode.DEGRADING:
            d = self._degrade_factor()

            # Temperature rises (bearing friction / cooling degradation)
            v["temperature"] = self._noise(BASELINE["temperature"] + d * 40)
            v["heatsink_temp"] = self._noise(BASELINE["heatsink_temp"] + d * 20)

            # Current rises (mechanical load increases)
            v["current"] = self._noise(BASELINE["current"] * (1 + d * 0.4))
            v["output_current"] = v["current"]

            # DC bus droops (capacitor aging)
            v["dc_bus"] = self._noise(BASELINE["dc_bus"] * (1 - d * 0.05))

            # Power factor worsens
            v["power_factor"] = self._noise(BASELINE["power_factor"] * (1 - d * 0.1))

            # Speed droops slightly
            v["speed_rpm"] = self._noise(BASELINE["speed_rpm"] * (1 - d * 0.03))

            # At 90%+ degradation, trip the fault
            if d >= 0.9:
                v["fault_code"] = 7   # 7 = overtemperature
                v["current"] = self._noise(0.0, pct=0.001)
                v["speed_rpm"] = 0.0
                v["freq_hz"] = 0.0
                v["torque"] = 0.0
                v["power_kw"] = 0.0

        return v

    def update(self) -> None:
        v = self._get_values()
        running = v["speed_rpm"] > 10.0

        set_float(self._hr, 1000, v["current"])
        set_float(self._hr, 1002, v["voltage"])
        set_float(self._hr, 1004, v["temperature"])
        set_float(self._hr, 1006, v["speed_rpm"])
        set_float(self._hr, 1008, v["power_kw"])
        set_float(self._hr, 1010, v["freq_hz"])
        set_uint16(self._hr, 1012, int(v["fault_code"]))
        set_float(self._hr, 1013, v["torque"])
        set_float(self._hr, 1015, v["ambient_temp"])
        set_float(self._hr, 1017, v["set_point"])
        set_float(self._hr, 1019, v["dc_bus"])
        set_float(self._hr, 1021, v["heatsink_temp"])
        set_float(self._hr, 1023, v["output_current"])
        set_float(self._hr, 1025, v["power_factor"])

        self._di.setValues(1, [1 if running else 0])     # DI:0
        self._di.setValues(2, [1 if v["fault_code"] != 0 else 0])  # DI:1

        if self._mode == Mode.DEGRADING:
            d = self._degrade_factor()
            log.info(
                f"[SIM] degrade={d:.0%}  temp={v['temperature']:.1f}°C  "
                f"current={v['current']:.1f}A  dc_bus={v['dc_bus']:.1f}V  "
                f"fault={int(v['fault_code'])}"
            )
        else:
            log.debug(
                f"[SIM] current={v['current']:.1f}A  temp={v['temperature']:.1f}°C  "
                f"speed={v['speed_rpm']:.0f}RPM  fault={int(v['fault_code'])}"
            )


async def update_loop(sim: MotorSimulator, interval: float = 1.0) -> None:
    """Continuously update register values on a fixed interval."""
    while True:
        sim.update()
        await asyncio.sleep(interval)


# ── Entry point ───────────────────────────────────────────────────────────────

def build_context() -> tuple[ModbusServerContext, ModbusSequentialDataBlock, ModbusSequentialDataBlock]:
    """Build a fresh Modbus server context with zero-initialized registers."""
    # Holding registers: 2048 registers (addresses 0–2047)
    hr_block = ModbusSequentialDataBlock(0, [0] * 2048)
    # Discrete inputs: 10 bits
    di_block = ModbusSequentialDataBlock(0, [0] * 10)

    slave = ModbusSlaveContext(
        hr=hr_block,
        ir=ModbusSequentialDataBlock(0, [0] * 256),
        co=ModbusSequentialDataBlock(0, [0] * 64),
        di=di_block,
    )
    return ModbusServerContext(slaves={1: slave}, single=False), hr_block, di_block


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Modbus TCP motor+VFD simulator for edge collector testing"
    )
    parser.add_argument("--host", default="0.0.0.0", help="Bind host (default 0.0.0.0)")
    parser.add_argument("--port", type=int, default=5020, help="TCP port (default 5020)")
    parser.add_argument(
        "--mode",
        choices=[m.value for m in Mode],
        default=Mode.NORMAL.value,
        help="Simulation mode (default: normal)",
    )
    parser.add_argument(
        "--degrade-mins",
        type=float,
        default=5.0,
        help="Minutes from start to full fault in degrading mode (default 5)",
    )
    parser.add_argument(
        "--update-hz",
        type=float,
        default=1.0,
        help="Register update frequency in Hz (default 1.0)",
    )
    parser.add_argument("--debug", action="store_true", help="Verbose logging")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)-8s %(message)s",
        datefmt="%H:%M:%S",
    )

    mode = Mode(args.mode)
    context, hr_block, di_block = build_context()

    sim = MotorSimulator(
        mode=mode,
        degrade_mins=args.degrade_mins,
        hr_block=hr_block,
        di_block=di_block,
    )

    # Pre-populate with baseline values before accepting connections
    sim.update()

    log.info(f"━━━ Modbus TCP Simulator ━━━")
    log.info(f"  Address  : {args.host}:{args.port}")
    log.info(f"  Mode     : {mode.value}")
    log.info(f"  Unit ID  : 1")
    if mode == Mode.DEGRADING:
        log.info(f"  Degrade  : {args.degrade_mins} min to fault")
    log.info(f"  Update   : {args.update_hz} Hz")
    log.info(f"")
    log.info(f"  Register map:")
    log.info(f"    HR:1000:FLOAT32  Motor Current (A)")
    log.info(f"    HR:1002:FLOAT32  Motor Voltage (V)")
    log.info(f"    HR:1004:FLOAT32  Motor Temperature (°C)")
    log.info(f"    HR:1006:FLOAT32  Motor Speed RPM")
    log.info(f"    HR:1008:FLOAT32  Motor Power kW")
    log.info(f"    HR:1010:FLOAT32  Output Frequency Hz")
    log.info(f"    HR:1012:UINT16   Fault Code")
    log.info(f"    HR:1013:FLOAT32  Motor Torque (Nm)")
    log.info(f"    HR:1015:FLOAT32  Ambient Temperature (°C)")
    log.info(f"    HR:1017:FLOAT32  Speed Set Point (RPM)")
    log.info(f"    HR:1019:FLOAT32  DC Bus Voltage (V)")
    log.info(f"    HR:1021:FLOAT32  Heatsink Temperature (°C)")
    log.info(f"    HR:1023:FLOAT32  VFD Output Current (A)")
    log.info(f"    HR:1025:FLOAT32  Input Power Factor")
    log.info(f"    DI:0:BOOL        Running Status")
    log.info(f"    DI:1:BOOL        Alarm Status")
    log.info(f"")
    log.info(f"Press Ctrl+C to stop.")

    # Run the update loop and the server concurrently
    await asyncio.gather(
        StartAsyncTcpServer(
            context=context,
            address=(args.host, args.port),
        ),
        update_loop(sim, interval=1.0 / args.update_hz),
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Simulator stopped.")
