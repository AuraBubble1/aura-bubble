"""Offline behavior tests for release."""
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from noise_modes import ModeNoiseSettings,MODE_CHOICES,NOISE_LABELS
from smart_profile import SmartSettings
from settings_store import Store,validate_mode_patch
from stereo_mixer import Overlay

class TestModes(unittest.TestCase):
 def test_mode_order_and_noise_options(self):
  self.assertEqual(list(MODE_CHOICES),['custom','work','focus','privacy','sleep','smart'])
  self.assertNotIn('monitor',MODE_CHOICES)
  for k,options in MODE_CHOICES.items():
   self.assertEqual(options[0],'off')
   self.assertLessEqual(len(options),3)
   for v in options:self.assertIn(v,NOISE_LABELS)
 def test_persistence_and_invalid_selection(self):
  with tempfile.TemporaryDirectory() as t:
   path=Path(t)/'mode-noise.json'
   state=ModeNoiseSettings(path)
   state.select('focus','green')
   self.assertEqual(ModeNoiseSettings(path).public('focus')['selected'],'green')
   with self.assertRaises(ValueError):state.select('sleep','white')
   self.assertEqual(state.public('sleep')['selected'],'off')

class TestSmart(unittest.TestCase):
 def test_safe_default_and_persist_threshold(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/'smart.json';s=SmartSettings(p)
   self.assertFalse(s.snapshot()['auto_enabled'])
   self.assertEqual(s.snapshot()['threshold_db'],40.)
   s.patch({'threshold_db':52.0,'auto_enabled':True})
   self.assertEqual(SmartSettings(p).snapshot()['threshold_db'],52.0)
 def test_invalid(self):
  with tempfile.TemporaryDirectory() as t:
   s=SmartSettings(Path(t)/'smart.json')
   for patch in ({'threshold_db':34},{'threshold_db':'40'},{'auto_enabled':'yes'}, {'latency_ms':3}):
    with self.assertRaises(ValueError):s.patch(patch)

class TestColoredNoise(unittest.TestCase):
 def test_accept_colored_noises(self):
  for noise in ('brown','pink','white','green'):
   self.assertEqual(validate_mode_patch({'sound':noise})['sound'],noise)
 def test_all_colors_render_with_anti_strength_zero(self):
  with tempfile.TemporaryDirectory() as t:
   for noise in ('brown','pink','white','green'):
    with self.subTest(noise=noise):
     overlay=Overlay(Path(t)/'fake-render',rate=44100)
     overlay.config.snapshot={'sound':noise,'volume':20,'tone_hz':100,'mic_enabled':False}
     pcm=b'\x00'*4000
     result=overlay.mix(pcm,{'strength':0,'swap_channels':False})
     self.assertEqual(len(result),len(pcm))
     self.assertNotEqual(result,pcm)

if __name__=='__main__':unittest.main()
