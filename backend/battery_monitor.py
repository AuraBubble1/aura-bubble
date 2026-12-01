"""Read only battery telemetry. Supports 52Pi UPS Plus / GeeekPi EP-0136.

The UPS must actually be connected to I2C-1 at 0x17. No guesswork or battery
percentage inferred from Raspberry Pi power supply. No I2C writes to UPS
configuration registers are made (only a register-pointer selection).
"""
from __future__ import annotations

import fcntl
import os
import threading
import time
from pathlib import Path

_I2C_SLAVE = 0x0703
_CACHE_LOCK = threading.Lock()
_CACHE_TIME = 0
_CACHE_VALUE = None


def decode_upsplus(data):
    """Decode a 0x00..0x17 read, per 52Pi EP-0136 register map (LE words)."""
    if len(data) < 24:
        return None
    voltage_mv = data[5] | (data[6] << 8)       # 0x05/0x06
    remaining = data[19] | (data[20] << 8)       # 0x13/0x14
    power_status = data[23]                     # 0x17
    if not (2500 <= voltage_mv <= 4500 and 0 <= remaining <= 100 and power_status in (0, 1)):
        return None
    return dict(available=True, percentage=remaining, charging=None,
                remaining_minutes=None, source='52Pi UPS Plus (I2C 0x17)',
                voltage=round(voltage_mv / 1000, 3), power_mode_raw=power_status)


def read_upsplus(device='/dev/i2c-1', address=0x17):
    """Read-only SMBus-compatible transaction via Linux I2C character device."""
    fd = os.open(device, os.O_RDWR | os.O_CLOEXEC)
    try:
        fcntl.ioctl(fd, _I2C_SLAVE, address)
        os.write(fd, b'\x00')  # choose start register; NOT a persistent config write
        raw = os.read(fd, 24)
        return decode_upsplus(raw)
    finally:
        os.close(fd)


def _linux_battery(root):
    root = Path(root)
    try:
        entries = sorted(p for p in root.iterdir() if p.is_dir())
    except OSError:
        return None
    for p in entries:
        try:
            if (p / 'type').read_text().strip().lower() != 'battery':
                continue
            pct = int((p / 'capacity').read_text().strip())
            if not 0 <= pct <= 100:
                continue
            status = (p / 'status').read_text().strip().lower() if (p / 'status').exists() else ''
            return dict(available=True, percentage=pct, charging=status == 'charging' if status else None,
                        remaining_minutes=None, source=p.name)
        except (OSError, ValueError):
            continue
    return None


def battery_status(root='/sys/class/power_supply', i2c='/dev/i2c-1', now=None):
    global _CACHE_TIME, _CACHE_VALUE
    now = time.monotonic() if now is None else now
    with _CACHE_LOCK:
        if root == '/sys/class/power_supply' and i2c == '/dev/i2c-1' and _CACHE_VALUE is not None and now - _CACHE_TIME < 4:
            return dict(_CACHE_VALUE)
    result = _linux_battery(root)
    if result is None:
        try:
            result = read_upsplus(i2c)
        except (OSError, ValueError):
            result = None
    if result is None:
        result = dict(available=False, percentage=None, charging=None,
                      remaining_minutes=None, source=None)
    with _CACHE_LOCK:
        if root == '/sys/class/power_supply' and i2c == '/dev/i2c-1':
            _CACHE_TIME, _CACHE_VALUE = now, dict(result)
    return result
