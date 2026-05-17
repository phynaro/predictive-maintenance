"""
Run ICMP ping + TCP port check against a PLC host.
Returns a structured dict suitable for publishing as a JSON MQTT message.

Requires CAP_NET_RAW (or root) for ICMP on Linux.
TCP check uses asyncio.open_connection — no extra capabilities needed.
"""
from __future__ import annotations

import asyncio
import re
import subprocess
import time
from typing import Optional

import structlog

log = structlog.get_logger(__name__)


async def run_connection_test(host: str, port: int, timeout_ms: int) -> dict:
    timeout_s = timeout_ms / 1000.0
    icmp_ok, icmp_latency, icmp_error = await _ping(host, timeout_s)
    tcp_ok, tcp_latency, tcp_error = await _tcp_check(host, port, timeout_s)

    latency = tcp_latency if tcp_latency is not None else icmp_latency
    if icmp_ok and tcp_ok:
        error = None
    elif icmp_ok and not tcp_ok:
        error = f"ping success, {tcp_error}"
    else:
        error = icmp_error

    log.info(
        "connection_test.done",
        host=host, port=port,
        icmp_ok=icmp_ok, tcp_ok=tcp_ok, latency_ms=latency,
    )
    return {
        "icmp_ok":    icmp_ok,
        "tcp_ok":     tcp_ok,
        "latency_ms": latency,
        "error":      error,
    }


async def _ping(host: str, timeout_s: float) -> tuple[bool, Optional[float], Optional[str]]:
    wait = max(1, int(timeout_s))
    try:
        loop = asyncio.get_running_loop()
        result = await asyncio.wait_for(
            loop.run_in_executor(
                None,
                lambda: subprocess.run(
                    ["ping", "-c", "1", "-W", str(wait), host],
                    capture_output=True,
                    text=True,
                ),
            ),
            timeout=timeout_s + 5,
        )
        if result.returncode != 0:
            return False, None, "host unreachable"
        # Parse avg RTT from: rtt min/avg/max/mdev = X/Y/Z/W ms
        match = re.search(r"rtt .* = [\d.]+/([\d.]+)/", result.stdout)
        latency = round(float(match.group(1)), 1) if match else None
        return True, latency, None
    except asyncio.TimeoutError:
        return False, None, "ping timeout"
    except FileNotFoundError:
        return False, None, "ping command not found"
    except Exception as exc:
        return False, None, str(exc)


async def _tcp_check(
    host: str, port: int, timeout_s: float
) -> tuple[bool, Optional[float], Optional[str]]:
    t0 = time.perf_counter()
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port),
            timeout=timeout_s,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return True, elapsed_ms, None
    except asyncio.TimeoutError:
        return False, None, "port connect timeout"
    except ConnectionRefusedError:
        return False, None, "port closed"
    except OSError as exc:
        return False, None, str(exc)
