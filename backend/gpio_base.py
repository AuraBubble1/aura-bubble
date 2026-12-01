"""Common GPIO worker lifecycle and hardware pin definitions.

Button gestures, optocoupler interpretation, audio requests, and LED patterns
are implemented in :mod:`gpio_panel`. The base class only manages the worker
process and its event stream; it never starts a second GPIO controller.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import threading
import time

PINOUT = {
    'buttons': {
        'standby': {'bcm': 17, 'physical': 11, 'ground_physical': 9},
        'up': {'bcm': 22, 'physical': 15, 'ground_physical': 25},
        'down': {'bcm': 27, 'physical': 13, 'ground_physical': 14},
        'noise': {'bcm': 23, 'physical': 16, 'ground_physical': 30},
    },
    'leds': {
        'standby': {'bcm': 5, 'physical': 29, 'resistor_ohm': 330},
        'up': {'bcm': 12, 'physical': 32, 'resistor_ohm': 330},
        'down': {'bcm': 6, 'physical': 31, 'resistor_ohm': 330},
        'noise': {'bcm': 13, 'physical': 33, 'resistor_ohm': 330},
    },
    'optocoupler': {'collector_bcm': 24, 'collector_physical': 18, 'emitter_ground_physical': 20},
    'microphone': {
        'vdd_3v3_physical': 1, 'gnd_physical': 39,
        'bclk_bcm': 18, 'bclk_physical': 12,
        'lrclk_bcm': 19, 'lrclk_physical': 35,
        'data_bcm': 20, 'data_physical': 38, 'channel_select_ground_physical': 39,
    },
}


class GPIOController:
    """Own the single GPIO reader process for the active button panel."""

    def __init__(self, engine, store, worker_path=None, enabled=False,
                 python="/usr/bin/python3"):
        self.engine = engine
        self.store = store
        self.worker_path = Path(worker_path or Path(__file__).with_name("gpio_worker.py"))
        self.enabled = bool(enabled)
        self.python = python
        self._lock = threading.RLock()
        self._proc = None
        self._threads = []
        self._alive = False
        self._ready = False
        self._error = None
        self._opto_active = None
        self._last_button = None
        self._last_action = None
        self._last_action_error = None

    def status(self):
        """Return physical worker health without mutating the audio engine."""
        with self._lock:
            return {
                "enabled": self.enabled,
                "available": bool(self._ready and self._alive),
                "error": self._error,
                "last_button": self._last_button,
                "last_action": self._last_action,
                "last_action_error": self._last_action_error,
                "amplifier_switch_active": self._opto_active,
                "pins": PINOUT,
            }

    def handle(self, event):
        """Process worker availability notifications; the panel handles input."""
        with self._lock:
            if event.get("type") == "ready":
                self._ready = True
                self._error = None
            elif event.get("type") == "error":
                self._ready = False
                self._error = str(event.get("message", "Unknown GPIO error"))[:400]

    def start(self):
        if not self.enabled:
            return
        with self._lock:
            if self._alive:
                return
            self._alive = True
            self._ready = False
        try:
            self._proc = subprocess.Popen(
                [self.python, "-u", str(self.worker_path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
            self._threads = [
                threading.Thread(target=self._read_loop, daemon=True, name="aura-gpio-reader"),
                threading.Thread(target=self._led_loop, daemon=True, name="aura-gpio-leds"),
            ]
            for worker in self._threads:
                worker.start()
        except (OSError, ValueError) as error:
            with self._lock:
                self._alive = False
                self._error = str(error)

    def _read_loop(self):
        try:
            for line in self._proc.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    self.handle(event)
        except (OSError, ValueError) as error:
            with self._lock:
                self._error = str(error)
        finally:
            with self._lock:
                self._alive = False
                self._ready = False
                if self._error is None:
                    self._error = "GPIO worker exited; inspect GPIO driver and pin configuration."

    def _led_loop(self):
        """Overridden by the panel to send the device's LED pattern."""
        while self._alive:
            time.sleep(0.25)

    def stop(self):
        with self._lock:
            self._alive = False
        proc = self._proc
        if proc:
            try:
                if proc.stdin:
                    proc.stdin.write('{"shutdown":true}\n')
                    proc.stdin.flush()
            except (OSError, ValueError):
                pass
            try:
                proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            for stream in (proc.stdin, proc.stdout):
                if stream:
                    try:
                        stream.close()
                    except OSError:
                        pass
        self._proc = None
