"""Exercise real state transitions with a fake audio device and isolated files."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CoordinatorIntegrationTests(unittest.TestCase):
    def test_modes_disturbance_anc_and_amplifier_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            backend = Path(directory) / 'backend'
            shutil.copytree(ROOT / 'backend', backend,
                            ignore=shutil.ignore_patterns('data', '__pycache__', '.venv'))
            program = r'''
import api_main as api
class Engine:
    def __init__(self):
        self.settings = {'anc_enabled': False}
        self.running = False
    def configure(self, **changes):
        self.settings.update(changes)
        return self.settings
    def config(self): return dict(self.settings)
    def start(self): self.running = True
    def stop(self): self.running = False
    def status(self): return {'running': self.running, 'ready': self.running}
class Mic:
    def status(self): return {'available': True}
    def configure(self): pass
engine = Engine()
c = api.Coordinator(engine, api.store, api.device_state, Mic())
api.prev.GPIO_ENABLED = True
c.set_amplifier(True)
c.change_disturbance({'preset':'train', 'volume':30, 'enabled':True})
c.set_intensity(70)
assert engine.settings['anc_enabled'] and engine.settings['volume'] == 30
for mode in ('work','focus','privacy','sleep','custom','smart'):
    c.apply_mode(mode)
    assert engine.settings['preset'] == 'train' and engine.settings['volume'] == 30
    assert engine.settings['anc_enabled'] and engine.settings['strength'] == 70
c.apply_mode('work')
c.select_mode_noise('work','pink')
assert api.store.admin()['modes']['work']['sound'] == 'pink'
c.adjust_disturbance_volume(5)
assert engine.settings['volume'] == 35 and engine.settings['strength'] == 70
c.cycle_test_source()
assert api.disturbance.snapshot()['preset'] == 'construction'
assert api.mode_noises.snapshot()['work'] == 'pink'
c.set_intensity(0)
assert engine.running and not engine.settings['anc_enabled']
c.test_off()
assert engine.running and engine.settings['volume'] == 0
c.select_mode_noise('work','off')
assert not engine.running
c.change_disturbance({'enabled':True})
c.set_intensity(65)
c.apply_mode('smart')
c.microphone_anc(True)
assert engine.settings['smart_reference'] and not engine.settings['anc_enabled']
assert engine.settings['volume'] == 35
c.microphone_anc(False)
assert engine.settings['anc_enabled'] and not engine.settings['smart_reference']
c.set_amplifier(False)
assert not engine.running and engine.settings['volume'] == 0
assert api.runtime_settings.snapshot()['intensity'] == 65
c.set_amplifier(True)
assert engine.settings['volume'] == 35 and engine.settings['anc_enabled']
assert not engine.settings['smart_reference']
'''
            result = subprocess.run([sys.executable, '-c', program], cwd=backend,
                                    env={**os.environ, 'AURA_GPIO_ENABLED': '0'},
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
