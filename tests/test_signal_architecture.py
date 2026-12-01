"""Regression tests for the three independent signal paths."""
import sys
import tempfile
import unittest
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from dsp_core import DSP, Signal, RATE
from disturbance import DisturbanceSettings, LedSettings, SOURCES
from internal_microphone import resolve_capture_device, spectral_reference
from noise_modes import ModeNoiseSettings
from stereo_mixer import Overlay


class SignalArchitectureTests(unittest.TestCase):
    def test_direct_reference_is_inverse_and_tracks_volume(self):
        settings = dict(preset='train', volume=30, anc_enabled=True, strength=100,
                        anc_level_db=0, filter_hz=0, offset_ms=0, swap_channels=False)
        dsp = DSP()
        for _ in range(40):
            data = dsp.block(settings)
        samples = np.frombuffer(data, dtype='<i2').reshape(-1, 2).astype(float)
        self.assertGreater(np.max(np.abs(samples[:, 1])), 10)
        np.testing.assert_allclose(samples[:, 0], -samples[:, 1], atol=1)
        settings['anc_enabled'] = False
        for _ in range(45):
            data = dsp.block(settings)
        samples = np.frombuffer(data, dtype='<i2').reshape(-1, 2)
        self.assertLessEqual(np.max(np.abs(samples[:, 0])), 1)
        self.assertGreater(np.max(np.abs(samples[:, 1])), 10)

    def test_masking_leaves_existing_disturbance_bit_exact(self):
        with tempfile.TemporaryDirectory() as directory:
            for swapped in (False, True):
                overlay = Overlay(Path(directory) / 'missing.json')
                overlay.config.snapshot = {'sound': 'pink', 'volume': 30}
                samples = np.zeros((2048, 2), dtype='<i2')
                channel = 0 if swapped else 1
                samples[:, channel] = 1000
                result = np.frombuffer(overlay.mix(samples.tobytes(), {'swap_channels': swapped, 'strength': 0}), dtype='<i2').reshape(-1, 2)
                np.testing.assert_array_equal(result[:, channel], samples[:, channel])
                self.assertTrue(np.any(result[:, 1-channel]))

    def test_modes_do_not_change_global_disturbance(self):
        with tempfile.TemporaryDirectory() as directory:
            disturbance = DisturbanceSettings(Path(directory) / 'source.json')
            masking = ModeNoiseSettings(Path(directory) / 'masking.json')
            original = disturbance.patch({'preset': 'train', 'volume': 45, 'enabled': True})
            self.assertTrue(all(value == 'off' for value in masking.snapshot().values()))
            masking.select('work', 'pink')
            masking.select('focus', 'green')
            self.assertEqual(original, disturbance.snapshot())

    def test_all_presets_have_low_frequency_content(self):
        for preset in SOURCES:
            samples = np.array([Signal.source(preset, i / 8000, 0, 0, 0) for i in range(8000)])
            spectrum = abs(np.fft.rfft(samples)) ** 2
            self.assertGreater(spectrum[50:401].sum() / spectrum.sum(), .8, preset)

    def test_i2s_card_discovery_and_channel_signal(self):
        listing = 'card 2: sndrpigooglevoi [snd_rpi_googlevoicehat_soundcar], device 0: Google voiceHAT SoundCard'
        self.assertEqual(resolve_capture_device('auto', listing), 'plughw:CARD=sndrpigooglevoi,DEV=0')
        with self.assertRaises(RuntimeError):
            resolve_capture_device('default', 'card 0: USB [USB Audio], device 0: USB')
        t = np.arange(8192) / 48000
        result = spectral_reference(.05 * np.sin(2*np.pi*100*t))
        self.assertAlmostEqual(result['peaks'][0]['hz'], 100, delta=5)

    def test_led_settings_persist(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'led.json'
            saved = LedSettings(path).patch({'active_high': False, 'brightness': 90})
            self.assertEqual(LedSettings(path).snapshot(), saved)
            with self.assertRaises(ValueError):
                LedSettings(path).patch({'brightness': 101})

if __name__ == '__main__':
    unittest.main()
