"""Persistent  stereo output routing.

A physical stereo channel is always a dedicated output destination:
noise/disturbance occupies one channel and the anti-noise output the other.
Never allow a mode profile to silently override routing.
"""
from __future__ import annotations
import json, os, secrets, threading
from pathlib import Path

def _atomic(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name('.' + path.name + '.' + secrets.token_hex(5))
    with tmp.open('w', encoding='utf-8') as stream:
        json.dump(payload, stream, separators=(',', ':'))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


class OutputRouting:
    def __init__(self, path, initial_swap=False):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.swap_channels = bool(initial_swap)
        if self.path.exists():
            try:
                data=json.loads(self.path.read_text(encoding='utf-8'))
                if type(data) is dict and type(data.get('swap_channels')) is bool:
                    self.swap_channels=data['swap_channels']
            except (OSError, ValueError, TypeError):
                pass

    def snapshot(self):
        with self.lock:
            swapped=self.swap_channels
        return {'swap_channels':swapped,
                'left_channel':'disturbance' if swapped else 'anti-noise',
                'right_channel':'anti-noise' if swapped else 'disturbance'}

    def set_swap(self, swapped):
        if type(swapped) is not bool:
            raise ValueError('swap_channels must be true or false.')
        with self.lock:
            _atomic(self.path, {'swap_channels':swapped})
            self.swap_channels=swapped
        return self.snapshot()
