"""
Modbus TCP Driver
-----------------
Async driver for reading sensor data over Modbus TCP using pymodbus.

Tag path format (stored in device_parameters.plc_tag_path):
    {REGISTER_TYPE}:{ADDRESS}:{DATA_TYPE}

REGISTER_TYPE:
    HR  — Holding Register (FC 03)
    IR  — Input Register   (FC 04)
    CO  — Coil             (FC 01)  → BOOL only
    DI  — Discrete Input   (FC 02)  → BOOL only

ADDRESS:
    0-based register/coil address

DATA_TYPE:
    UINT16   — 1 register,  unsigned 16-bit int
    INT16    — 1 register,  signed 16-bit int
    UINT32   — 2 registers, unsigned 32-bit int  (big-endian word order)
    INT32    — 2 registers, signed 32-bit int
    FLOAT32  — 2 registers, IEEE 754 float       (big-endian word order)
    BOOL     — 1 coil / discrete input

Examples:
    HR:1000:FLOAT32     → holding register 1000, float
    HR:1002:UINT16      → holding register 1002, unsigned int
    IR:200:INT16        → input register 200, signed int
    CO:5:BOOL           → coil 5
    DI:10:BOOL          → discrete input 10
"""

from __future__ import annotations

import asyncio
import struct
import time
from dataclasses import dataclass
from typing import Optional

import structlog
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.exceptions import ModbusException

log = structlog.get_logger(__name__)

# ── Tag path parsing ──────────────────────────────────────────────────────────

VALID_REG_TYPES = {"HR", "IR", "CO", "DI"}
VALID_DATA_TYPES = {"UINT16", "INT16", "UINT32", "INT32", "FLOAT32", "BOOL"}
REGISTER_COUNT = {
    "UINT16": 1,
    "INT16": 1,
    "UINT32": 2,
    "INT32": 2,
    "FLOAT32": 2,
    "BOOL": 1,
}


@dataclass(frozen=True)
class TagPath:
    register_type: str   # HR | IR | CO | DI
    address: int
    data_type: str       # UINT16 | INT16 | UINT32 | INT32 | FLOAT32 | BOOL


def parse_tag_path(raw: str) -> TagPath:
    """
    Parse a tag path string into a TagPath.
    Raises ValueError on invalid format.
    """
    parts = raw.strip().split(":")
    if len(parts) != 3:
        raise ValueError(
            f"Invalid tag path '{raw}'. Expected format: REG_TYPE:ADDRESS:DATA_TYPE"
        )

    reg_type, address_str, data_type = parts
    reg_type = reg_type.upper()
    data_type = data_type.upper()

    if reg_type not in VALID_REG_TYPES:
        raise ValueError(
            f"Unknown register type '{reg_type}'. Valid: {VALID_REG_TYPES}"
        )
    if data_type not in VALID_DATA_TYPES:
        raise ValueError(
            f"Unknown data type '{data_type}'. Valid: {VALID_DATA_TYPES}"
        )

    try:
        address = int(address_str)
    except ValueError:
        raise ValueError(f"Invalid address '{address_str}' — must be an integer")

    if address < 0:
        raise ValueError(f"Address must be >= 0, got {address}")

    # Coils and discrete inputs only support BOOL
    if reg_type in ("CO", "DI") and data_type != "BOOL":
        raise ValueError(
            f"Register type '{reg_type}' only supports BOOL data type"
        )

    # BOOL only makes sense on CO/DI
    if data_type == "BOOL" and reg_type not in ("CO", "DI"):
        raise ValueError(
            f"BOOL data type is only valid for CO/DI register types, got '{reg_type}'"
        )

    return TagPath(register_type=reg_type, address=address, data_type=data_type)


# ── Register → Python value conversion ───────────────────────────────────────

def _registers_to_value(registers: list[int], data_type: str) -> float:
    """Convert raw Modbus register list to a Python float."""
    if data_type == "UINT16":
        return float(registers[0])

    if data_type == "INT16":
        raw = registers[0]
        if raw >= 0x8000:
            raw -= 0x10000
        return float(raw)

    if data_type in ("UINT32", "INT32", "FLOAT32"):
        # Big-endian word order: high word first
        raw_bytes = struct.pack(">HH", registers[0], registers[1])
        if data_type == "UINT32":
            return float(struct.unpack(">I", raw_bytes)[0])
        if data_type == "INT32":
            return float(struct.unpack(">i", raw_bytes)[0])
        if data_type == "FLOAT32":
            return float(struct.unpack(">f", raw_bytes)[0])

    raise ValueError(f"Unhandled data type: {data_type}")


# ── Modbus Driver ─────────────────────────────────────────────────────────────

class ModbusDriver:
    """
    Async Modbus TCP driver.  One instance per PLC host:port.

    The driver maintains a persistent connection and auto-reconnects
    on failure using pymodbus's built-in retry support.
    """

    def __init__(
        self,
        host: str,
        port: int = 502,
        timeout_ms: int = 3000,
        unit_id: int = 1,
    ) -> None:
        self._host = host
        self._port = port
        self._timeout = timeout_ms / 1000.0
        self._unit_id = unit_id
        self._client: Optional[AsyncModbusTcpClient] = None
        self._lock = asyncio.Lock()

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def connect(self) -> None:
        if self._client is None:
            self._client = AsyncModbusTcpClient(
                host=self._host,
                port=self._port,
                timeout=self._timeout,
                retries=3,
                reconnect_delay=1.0,
                reconnect_delay_max=10.0,
            )
        connected = await self._client.connect()
        if not connected:
            raise ConnectionError(
                f"Could not connect to Modbus server at {self._host}:{self._port}"
            )
        log.info(
            "modbus.connected",
            host=self._host,
            port=self._port,
        )

    async def ensure_connected(self) -> bool:
        """Connect or reconnect if the TCP session dropped. Returns True when live."""
        if self.is_connected:
            return True
        try:
            await self.connect()
            return True
        except ConnectionError as exc:
            log.warning(
                "modbus.reconnect_failed",
                host=self._host,
                port=self._port,
                error=str(exc),
            )
            return False

    async def disconnect(self) -> None:
        if self._client:
            self._client.close()
            self._client = None
            log.info("modbus.disconnected", host=self._host)

    async def __aenter__(self) -> "ModbusDriver":
        await self.connect()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.disconnect()

    # ── Reading ───────────────────────────────────────────────────────────────

    async def read_tag(
        self,
        tag_path: str | TagPath,
        scaling_factor: float = 1.0,
        offset_value: float = 0.0,
    ) -> tuple[float, float]:
        """
        Read a single tag.

        Returns:
            (scaled_value, raw_value)
            scaled_value = raw_value * scaling_factor + offset_value
        """
        if isinstance(tag_path, str):
            tag = parse_tag_path(tag_path)
        else:
            tag = tag_path

        raw_value = await self._read_raw(tag)
        scaled = raw_value * scaling_factor + offset_value
        return scaled, raw_value

    async def _read_raw(self, tag: TagPath) -> float:
        """Execute the appropriate Modbus function code and return raw float."""
        if self._client is None or not self._client.connected:
            raise ConnectionError("Modbus client is not connected")

        async with self._lock:
            try:
                if tag.register_type == "HR":
                    count = REGISTER_COUNT[tag.data_type]
                    resp = await self._client.read_holding_registers(
                        address=tag.address,
                        count=count,
                        slave=self._unit_id,
                    )
                    self._check_response(resp, tag)
                    return _registers_to_value(resp.registers, tag.data_type)

                elif tag.register_type == "IR":
                    count = REGISTER_COUNT[tag.data_type]
                    resp = await self._client.read_input_registers(
                        address=tag.address,
                        count=count,
                        slave=self._unit_id,
                    )
                    self._check_response(resp, tag)
                    return _registers_to_value(resp.registers, tag.data_type)

                elif tag.register_type == "CO":
                    resp = await self._client.read_coils(
                        address=tag.address,
                        count=1,
                        slave=self._unit_id,
                    )
                    self._check_response(resp, tag)
                    return float(resp.bits[0])

                elif tag.register_type == "DI":
                    resp = await self._client.read_discrete_inputs(
                        address=tag.address,
                        count=1,
                        slave=self._unit_id,
                    )
                    self._check_response(resp, tag)
                    return float(resp.bits[0])

                else:
                    raise ValueError(f"Unknown register type: {tag.register_type}")

            except ModbusException as exc:
                log.error(
                    "modbus.read_error",
                    host=self._host,
                    tag=f"{tag.register_type}:{tag.address}:{tag.data_type}",
                    error=str(exc),
                )
                raise

    @staticmethod
    def _check_response(resp: object, tag: TagPath) -> None:
        if hasattr(resp, "isError") and resp.isError():
            raise ModbusException(
                f"Modbus error response for {tag.register_type}:{tag.address}: {resp}"
            )

    # ── Batch reading ─────────────────────────────────────────────────────────

    async def read_parameters(
        self, parameters: list[dict]
    ) -> list[dict]:
        """
        Read multiple parameters in one pass.

        Each parameter dict must have:
            id              — parameter UUID
            logical_name    — e.g. 'motor_current'
            plc_tag_path    — e.g. 'HR:1000:FLOAT32'
            scaling_factor  — float (default 1.0)
            offset_value    — float (default 0.0)
            unit            — str (passed through)

        Returns a list of result dicts:
            id, logical_name, value, raw_value, unit, ts_ms, error
        """
        ts_ms = int(time.time() * 1000)
        results: list[dict] = []

        for param in parameters:
            tag_path = param.get("plc_tag_path", "")
            try:
                scaled, raw = await self.read_tag(
                    tag_path=tag_path,
                    scaling_factor=float(param.get("scaling_factor", 1.0)),
                    offset_value=float(param.get("offset_value", 0.0)),
                )
                results.append(
                    {
                        "id": param["id"],
                        "logical_name": param.get("logical_name", ""),
                        "value": scaled,
                        "raw_value": raw,
                        "unit": param.get("unit", ""),
                        "ts_ms": ts_ms,
                        "error": None,
                    }
                )
            except Exception as exc:
                log.warning(
                    "modbus.param_read_failed",
                    param_id=param.get("id"),
                    logical_name=param.get("logical_name"),
                    tag_path=tag_path,
                    error=str(exc),
                )
                results.append(
                    {
                        "id": param["id"],
                        "logical_name": param.get("logical_name", ""),
                        "value": None,
                        "raw_value": None,
                        "unit": param.get("unit", ""),
                        "ts_ms": ts_ms,
                        "error": str(exc),
                    }
                )

        return results

    @property
    def is_connected(self) -> bool:
        return self._client is not None and self._client.connected
