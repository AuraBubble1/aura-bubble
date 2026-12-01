"""Offline regression tests for stereo mapping, disturbance levels and GPIO behavior."""
import importlib.util
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / 'backend'
sys.path.insert(0, str(BACKEND))
from output_routing import OutputRouting


class PersistenceTests(unittest.TestCase):
    def test_left_right_swap_is_global_and_survives_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'routing.json'
            routing=OutputRouting(path)
            self.assertEqual(routing.snapshot()['left_channel'],'anti-noise')
            self.assertEqual(routing.snapshot()['right_channel'],'disturbance')
            routing.set_swap(True)
            restored=OutputRouting(path)
            self.assertEqual(restored.snapshot()['left_channel'],'disturbance')
            self.assertEqual(restored.snapshot()['right_channel'],'anti-noise')
            with self.assertRaises(ValueError):routing.set_swap('True')

    def test_global_disturbance_independent_and_persistent(self):
        from disturbance import DisturbanceSettings, SOURCES
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'disturbance.json'
            settings = DisturbanceSettings(path)
            self.assertFalse(settings.snapshot()['enabled'])
            settings.cycle()
            self.assertEqual(settings.snapshot()['preset'], SOURCES[0])
            settings.patch({'volume': 35})
            settings.cycle()
            self.assertEqual(DisturbanceSettings(path).snapshot(), settings.snapshot())
            self.assertEqual(settings.snapshot()['volume'], 35)
            with self.assertRaises(ValueError):
                settings.patch({'preset': 'pink'})


class GPIOTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stub=types.ModuleType('gpio_base')
        class DummyGPIO:
            def __init__(self,*args,**kwargs):
                self._lock=threading.RLock();self._last_action_error=None
            def handle(self,event):return None
            def status(self):return {}
        stub.GPIOController=DummyGPIO
        stub.PINOUT={'buttons':{'standby':17,'up':22,'down':27,'noise':23},
                     'leds':{'standby':5,'up':12,'down':6,'noise':13}}
        old=sys.modules.get('gpio_base')
        sys.modules['gpio_base']=stub
        try:
            spec=importlib.util.spec_from_file_location('_v155_gpio_test',BACKEND/'gpio_panel.py')
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            cls.GPIO=module.GPIOPanelController
        finally:
            if old is None:sys.modules.pop('gpio_base',None)
            else:sys.modules['gpio_base']=old

    def test_gpio_up_down_change_disturbance_not_anti_noise(self):
        class FakeController:
            def __init__(self):self.level=25;self.disturbance_calls=[]
            def adjust_disturbance_volume(self,step):
                self.disturbance_calls.append(step)
                self.level=max(0,min(100,self.level+step))
                return self.level
            def intensity_step(self,step):
                raise AssertionError('GPIO27/22 must not change anti-noise intensity')
        target=FakeController()
        g=self.GPIO(None,None,target)
        g.handle({'type':'button','name':'up','action':'press'})
        g.handle({'type':'button','name':'down','action':'press'})
        self.assertEqual(target.disturbance_calls,[5,-5])
        self.assertEqual(target.level,25)
        self.assertEqual(g.status()['button_gpio_bcm'],{'standby':17,'up':22,'down':27,'noise':23})


class StereoSeparationTests(unittest.TestCase):
    def test_optional_masking_stays_on_aurabubble_channel(self):
        from stereo_mixer import Overlay
        import struct
        with tempfile.TemporaryDirectory() as directory:
            for swapped in (False, True):
                with self.subTest(swapped=swapped):
                    overlay=Overlay(Path(directory)/'not-real-config.json',rate=44100)
                    overlay.config.snapshot={'sound':'white','volume':30,'tone_hz':100,'mic_enabled':False}
                    result=overlay.mix(bytes(4000), {'strength':70,'swap_channels':swapped})
                    words=struct.unpack('<'+'h'*(len(result)//2),result)
                    left=words[::2]; right=words[1::2]
                    if swapped:
                        self.assertTrue(all(x==0 for x in left))
                        self.assertTrue(any(x!=0 for x in right))
                    else:
                        self.assertTrue(any(x!=0 for x in left))
                        self.assertTrue(all(x==0 for x in right))



    def test_internal_microphone_anti_reference_uses_opposite_channel(self):
        from stereo_mixer import Overlay
        import struct, time
        with tempfile.TemporaryDirectory() as directory:
            for swapped in (False, True):
                with self.subTest(swapped=swapped):
                    overlay=Overlay(Path(directory)/'not-real-config.json',rate=44100)
                    overlay.config.snapshot={'sound':'off','volume':0,'tone_hz':100,'mic_enabled':True,
                                             'mic_minimum_confidence':.55,'mic_gain':12,
                                             'mic_phase_deg':180,'mic_max_output':.18}
                    overlay.config.mic={'available':True,'timestamp_monotonic':time.monotonic(),
                                        'peaks':[{'hz':100.,'amplitude':.04,
                                                  'phase_rad':0.,'confidence':.95}]}
                    result=overlay.mix(bytes(4000),{'strength':80,'swap_channels':swapped})
                    words=struct.unpack('<'+'h'*(len(result)//2),result)
                    left=words[::2];right=words[1::2]
                    if swapped:
                        self.assertTrue(all(x==0 for x in left))
                        self.assertTrue(any(x!=0 for x in right))
                    else:
                        self.assertTrue(any(x!=0 for x in left))
                        self.assertTrue(all(x==0 for x in right))



class UIRegressionTests(unittest.TestCase):
    def test_single_off_choice_hidden_and_output_routing(self):
        controls=(BACKEND.parent/'frontend/src/components/Controls.jsx').read_text()
        app=(BACKEND.parent/'frontend/src/App.jsx').read_text()
        admin=(BACKEND.parent/'frontend/src/admin/AdminPanel.jsx').read_text()
        self.assertIn('options.length <= 1',controls)
        self.assertIn('sleepStarted ?',app)
        self.assertIn('Swap left / right outputs',admin)
        self.assertIn("'/api/v15/admin/output-routing'",admin)

    def test_modes_are_taller_and_clamped(self):
        css=(BACKEND.parent/'frontend/src/responsive.css').read_text()
        self.assertIn('min-height: 93px',css)
        self.assertIn('grid-template-columns: 44px minmax(0, 1fr) 24px',css)
        self.assertIn('overflow-wrap: anywhere',css)


if __name__ == '__main__':
    unittest.main()
