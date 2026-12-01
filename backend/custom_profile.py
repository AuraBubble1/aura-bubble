"""Persistent, validated Custom mode presets; no hardware side effects on load."""
from __future__ import annotations
import json
import math
import os
from pathlib import Path
import secrets
import threading

DEFAULT = {
    'intensity': 70,
    'sound': 'off',
    'volume': 12,
    'tone_hz': 100,
    'preset': 'street',
    'offset_ms': 0.0,
    'anc_level_db': -6.0,
    'anc_phase_deg': 180.0,
    'filter_hz': 1600,
    'swap_channels': False,
}
PRESETS = {'street', 'construction', 'train', 'rain', 'wind', 'bass_test', 'tone_100'}


def validate_patch(patch):
    if not isinstance(patch, dict) or not patch or not patch.keys() <= DEFAULT.keys():
        raise ValueError('Unknown or empty Custom setting.')
    parsed = {}
    limits = {'intensity': (0, 100), 'volume': (0, 100), 'tone_hz': (40, 1000),
              'anc_phase_deg': (0, 360), 'offset_ms': (-10, 10), 'anc_level_db': (-30, 9), 'filter_hz': (0, 6000)}
    for key, value in patch.items():
        if key == 'sound':
            if value not in ('off', 'pink', 'brown', 'white', 'green', 'tone'): raise ValueError('Invalid Custom sound.')
        elif key == 'preset':
            if value not in PRESETS: raise ValueError('Invalid Custom test preset.')
        elif key == 'swap_channels':
            if type(value) is not bool: raise ValueError('swap_channels requires a boolean.')
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f'Invalid {key}.')
            low, high = limits[key]
            if not low <= value <= high: raise ValueError(f'{key} must be {low}..{high}.')
            value = int(value) if key in ('intensity', 'volume', 'filter_hz') else float(value)
        parsed[key] = value
    return parsed


class CustomSettings:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.data = dict(DEFAULT)
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text())
                if isinstance(loaded, dict):
                    for key, value in loaded.items():
                        if key in DEFAULT:
                            self.data.update(validate_patch({key: value}))
            except (OSError, ValueError, TypeError):
                # Preserve a damaged file for inspection; never silently erase it.
                pass

    def snapshot(self):
        with self.lock: return dict(self.data)

    def patch(self, updates):
        values = validate_patch(updates)
        with self.lock:
            after = {**self.data, **values}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(f'.{self.path.name}.{secrets.token_hex(6)}.tmp')
            with tmp.open('w', encoding='utf-8') as f:
                json.dump(after, f, separators=(',', ':'))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
            self.data = after
            return dict(after)
