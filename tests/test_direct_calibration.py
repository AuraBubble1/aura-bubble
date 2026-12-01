"""Offline tests for direct ANC calibration and swapped volume controls."""
import math
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from custom_profile import CustomSettings
from dsp_core import DSP, RATE
from gpio_base import PINOUT
from gpio_panel import GPIOPanelController
from gpio_worker import ButtonGestures, BUTTONS, LEDS


class CalibrationTests(unittest.TestCase):
    def render(self, **changes):
        settings = dict(preset='tone_100', volume=50, anc_enabled=True,
                        strength=100, anc_level_db=0, anc_phase_deg=180,
                        filter_hz=0, offset_ms=0, swap_channels=False)
        settings.update(changes)
        dsp = DSP()
        for _ in range(60):
            data = dsp.block(settings)
        blocks = [np.frombuffer(dsp.block(settings), dtype='<i2').reshape(-1, 2)
                  for _ in range(10)]
        return np.concatenate(blocks).astype(float)

    def test_gain_at_full_and_half_intensity(self):
        full = self.render(anc_level_db=-6)
        half = self.render(anc_level_db=-6, strength=50)
        np.testing.assert_array_equal(full[:, 1], half[:, 1])
        np.testing.assert_allclose(full[:, 0], -full[:, 1] * 10**(-6/20), atol=2)
        np.testing.assert_allclose(half[:, 0], full[:, 0] / 2, atol=1)

    def test_phase_and_delay_are_independent(self):
        base = self.render(anc_phase_deg=0)
        np.testing.assert_array_equal(base[:, 0], base[:, 1])
        rotated = self.render(anc_phase_deg=90)
        delayed = self.render(anc_phase_deg=180, offset_ms=2.5)
        # 100 Hz: a 2.5 ms delay is a quarter cycle. Both configurations
        # produce +90 degrees relative to the unchanged disturbance channel.
        x = base[:, 1]
        n = np.arange(len(x))
        wave = np.exp(-2j * np.pi * 100 * n / RATE)
        for result in (rotated, delayed):
            np.testing.assert_array_equal(result[:, 1], x)
            ratio = (result[:, 0] @ wave) / (x @ wave)
            self.assertAlmostEqual(np.angle(ratio, deg=True), 90, delta=2)
            self.assertAlmostEqual(abs(ratio), 1, delta=.02)

    def test_persistent_phase_migration_and_bounds(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'custom.json'
            path.write_text('{"anc_level_db":-3,"offset_ms":1.2}')
            saved = CustomSettings(path)
            self.assertEqual(saved.snapshot()['anc_phase_deg'], 180)
            saved.patch({'anc_phase_deg': 217, 'anc_level_db': 2.5})
            loaded = CustomSettings(path).snapshot()
            self.assertEqual(loaded['anc_phase_deg'], 217)
            self.assertEqual(loaded['offset_ms'], 1.2)
            for value in (-1, 361, float('nan'), True):
                with self.assertRaises(ValueError):
                    saved.patch({'anc_phase_deg': value})


class VolumeGestureTests(unittest.TestCase):
    def test_swapped_input_and_led_mapping(self):
        self.assertEqual((BUTTONS['up'], LEDS['up']), (22, 12))
        self.assertEqual((BUTTONS['down'], LEDS['down']), (27, 6))
        for name in BUTTONS:
            self.assertEqual(PINOUT['buttons'][name]['bcm'], BUTTONS[name])
            self.assertEqual(PINOUT['leds'][name]['bcm'], LEDS[name])

    def test_short_press_and_full_range_hold(self):
        class FakeCoordinator:
            level = 0
            def adjust_disturbance_volume(self, delta):
                self.level = max(0, min(100, self.level + delta))
                return self.level
        coordinator = FakeCoordinator()
        panel = GPIOPanelController(None, None, coordinator)
        recognizer = ButtonGestures(BUTTONS)

        def tick(name, pressed, now):
            for event in recognizer.update(name, pressed, now):
                panel.handle(event)

        tick('up', True, .1)
        tick('up', True, .15)
        tick('up', False, .25)
        tick('up', False, .30)
        self.assertEqual(coordinator.level, 5)
        coordinator.level = 0
        for i in range(151):
            tick('up', True, 1 + i * .019)
        self.assertGreater(coordinator.level, 90)
        for i in range(8):
            tick('up', True, 3.87 + i * .018)
        self.assertEqual(coordinator.level, 100)
        tick('up', False, 4.1)
        tick('up', False, 4.15)
        for i in range(151):
            tick('down', True, 5 + i * .019)
        for i in range(8):
            tick('down', True, 7.87 + i * .018)
        self.assertEqual(coordinator.level, 0)
        tick('down', False, 8.1)
        tick('down', False, 8.15)
        self.assertFalse(panel._volume_ramp)

    def test_release_stops_and_does_not_add_short_press(self):
        class FakeCoordinator:
            level = 50
            def adjust_disturbance_volume(self, delta):
                self.level = max(0, min(100, self.level + delta))
                return self.level
        coordinator = FakeCoordinator()
        panel = GPIOPanelController(None, None, coordinator)
        recognizer = ButtonGestures(BUTTONS)
        for i in range(51):
            for event in recognizer.update('up', True, i * .02):
                panel.handle(event)
        for now in (1.01, 1.06, 2.0):
            for event in recognizer.update('up', False, now):
                panel.handle(event)
        self.assertLess(coordinator.level, 75)
        self.assertGreater(coordinator.level, 65)
        self.assertFalse(panel._volume_ramp)


if __name__ == '__main__':
    unittest.main()
