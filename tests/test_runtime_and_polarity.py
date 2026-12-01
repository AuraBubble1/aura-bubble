"""Offline tests for durable state, polarity mapping and Admin/Smart UI wiring."""
import importlib.util, sys, tempfile, threading, types, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from runtime_store import RuntimeSettings,ContactSettings

class TestRuntime(unittest.TestCase):
    def test_restores_last_selected_mode_and_intensity(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'requested.json';runtime=RuntimeSettings(p)
            runtime.patch({'mode':'privacy','intensity':73})
            reread=RuntimeSettings(p)
            self.assertEqual(reread.snapshot()['mode'],'privacy')
            self.assertEqual(reread.snapshot()['intensity'],73)
            reread.patch({'intensity':0})
            self.assertEqual(RuntimeSettings(p).snapshot()['intensity'],0)

    def test_rejects_invalid_runtime_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime=RuntimeSettings(Path(tmp)/'runtime.json')
            for patch in ({'mode':'monitor'},{'intensity':101},{'intensity':'55'},
                          {'mode':'smart','evil':'execute'},{'smart_microphone_requested':1}):
                with self.subTest(patch=patch),self.assertRaises(ValueError):runtime.patch(patch)

class TestContacts(unittest.TestCase):
    def test_default_closed_is_off_and_config_is_durable(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'contacts.json';c=ContactSettings(p)
            self.assertTrue(c.decode_high(True))
            self.assertFalse(c.decode_high(False))
            c.patch(False)
            restored=ContactSettings(p)
            self.assertFalse(restored.decode_high(True))
            self.assertTrue(restored.decode_high(False))

    def test_invalid_contact_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=ContactSettings(Path(tmp)/'contacts.json')
            with self.assertRaises(ValueError):c.patch('closed')
            with self.assertRaises(ValueError):c.decode_high(1)

class TestHardwareEvent(unittest.TestCase):
    def test_raw_opto_is_inverted_and_off_stops_audio_intent(self):
        stub=types.ModuleType('gpio_base')
        class DummyGPIO:
            def __init__(self,*a,**k):self._lock=threading.RLock();self._last_action_error=None
            def handle(self,e):return None
            def status(self):return {}
        stub.GPIOController=DummyGPIO
        stub.PINOUT={'buttons':{'standby':17,'up':27,'down':22,'noise':23},'leds':{}}
        old=sys.modules.get('gpio_base');sys.modules['gpio_base']=stub
        try:
            spec=importlib.util.spec_from_file_location('gpio156',ROOT/'backend/gpio_panel.py')
            mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        finally:
            if old is None:sys.modules.pop('gpio_base',None)
            else:sys.modules['gpio_base']=old
        class Coordinator:
            def __init__(self):self.states=[]
            def set_amplifier(self,active,previous):self.states.append((active,previous))
        with tempfile.TemporaryDirectory() as tmp:
            c=ContactSettings(Path(tmp)/'contact.json')
            master=Coordinator();gpio=mod.GPIOPanelController(None,None,master,contact_settings=c)
            gpio.handle({'type':'opto','gpio_high':False,'active':False})
            self.assertEqual(master.states,[(False,None)])
            gpio.handle({'type':'opto','gpio_high':True,'active':True})
            self.assertEqual(master.states[-1],(True,False))
            c.patch(False)
            gpio.handle({'type':'opto','gpio_high':True,'active':True})
            self.assertEqual(master.states[-1],(False,True))
            gpio.handle({'type':'opto','gpio_high':True,'active':True})
            self.assertEqual(len(master.states),3) # periodic polling does not reset state

class TestFrontend(unittest.TestCase):
    def test_admin_sections_and_smart_stepper_are_separate(self):
        admin=(ROOT/'frontend/src/admin/AdminPanel.jsx').read_text()
        app=(ROOT/'frontend/src/App.jsx').read_text()
        button=(ROOT/'frontend/src/components/HoldStepButton.jsx').read_text()
        css=(ROOT/'frontend/src/responsive.css').read_text()
        self.assertIn('Hardware contacts',admin)
        self.assertIn("'/api/v15/admin/contacts'",admin)
        self.assertIn("'/api/v15/smart/threshold'",app)
        self.assertIn('Increase threshold by 1 decibel',button)
        self.assertIn('<summary>Stereo speaker outputs</summary>',admin)
        self.assertIn('.abui-admin-page', css)


if __name__ == '__main__':
    unittest.main()
