"""AuraBubble  user state, one-use consent grants, conservative trigger.
No Raspberry Pi dependencies; state is safe at boot and testable offline.
"""
from __future__ import annotations
import json, os, secrets, threading, time
from pathlib import Path

ACK = {
 'automatic':'automatic-anc-prototype-v1',
 'privacy':'privacy-sound-masking-v1',
}
MODES = ('smart','sleep','focus','work','privacy','monitor','custom')
from disturbance import SOURCES
DEFAULT = {'mode':'monitor','intensity':45,'audio_on':False,'test_on':False,
           'automatic_anc_enabled':False,'privacy_mode_enabled':False,
           'microphone_anc_enabled':False,'demo_mode':False,
           'spl_offset_db':None,'spl_threshold_db':40.0,'relative_trigger_dbfs':None,
           'timer_started':None,'timer_duration':1500,'timer_running':False,
           'timer_paused_remaining':None, 'sleep_fade_minutes':45}

class DeviceState:
 def __init__(self, path):
  self.path=Path(path)
  self.path.parent.mkdir(parents=True,exist_ok=True)
  self.lock=threading.RLock()
  self.data=dict(DEFAULT)
  self.permits={}
  if self.path.exists():
   try:
    saved=json.loads(self.path.read_text())
    if isinstance(saved,dict):
     for k in ('mode','intensity','demo_mode','spl_offset_db','spl_threshold_db','relative_trigger_dbfs','timer_duration','sleep_fade_minutes'):
      if k in saved:self.data[k]=saved[k]
   except (OSError,ValueError): pass
  if self.data['mode'] not in MODES:self.data['mode']='monitor'
  # Deliberately fail-closed after every reboot: no audio or automatic ANC.
  self.data.update(audio_on=False,test_on=False,automatic_anc_enabled=False,
                   privacy_mode_enabled=False,microphone_anc_enabled=False,
                   timer_running=False,timer_started=None)
  self._save()

 def _save(self):
  tmp=self.path.with_name('.'+self.path.name+'.'+secrets.token_hex(4))
  tmp.write_text(json.dumps(self.data,ensure_ascii=False,separators=(',',':')))
  os.replace(tmp,self.path)

 def snapshot(self):
  with self.lock:
   out=dict(self.data)
   if out['timer_running'] and out['timer_started'] is not None:
    out['timer_remaining']=max(0,round(out['timer_duration']-(time.monotonic()-out['timer_started'])))
   else:out['timer_remaining']=out['timer_paused_remaining'] or out['timer_duration']
   return out

 def set(self,**values):
  with self.lock:
   for key,value in values.items():
    if key not in DEFAULT:raise ValueError('Unknown setting')
    self.data[key]=value
   self._save()
   return self.snapshot()

 def acknowledge(self, kind, version, client):
  if kind not in ACK or version!=ACK[kind]: raise ValueError('Notice version mismatch')
  with self.lock:
   now=time.monotonic()
   self.permits={k:v for k,v in self.permits.items() if v[2]>now}
   token=secrets.token_urlsafe(24)
   self.permits[token]=(kind,client,now+90)
   return token

 def consume(self, kind, token, client):
  with self.lock:
   entry=self.permits.pop(token,None)
   return bool(entry and entry[0]==kind and entry[1]==client and entry[2]>=time.monotonic())

 def start_timer(self, seconds):
  if type(seconds) is not int or not 60<=seconds<=7200:raise ValueError('Timer 1 to 120 minutes')
  with self.lock:
   self.data.update(timer_duration=seconds,timer_running=True,timer_started=time.monotonic(),timer_paused_remaining=None)
   self._save()
   return self.snapshot()

 def timer_command(self, action):
  with self.lock:
   d=self.data
   if action=='pause' and d['timer_running']:
    remaining=max(0,round(d['timer_duration']-(time.monotonic()-d['timer_started'])))
    d.update(timer_running=False,timer_paused_remaining=remaining,timer_started=None)
   elif action=='resume' and not d['timer_running']:
    d.update(timer_duration=d['timer_paused_remaining'] or d['timer_duration'],timer_started=time.monotonic(),timer_running=True,timer_paused_remaining=None)
   elif action=='extend':
    if d['timer_running']:d['timer_duration']+=900
    else:d['timer_paused_remaining']=(d['timer_paused_remaining'] or d['timer_duration'])+900
   elif action=='reset':
    d.update(timer_running=False,timer_started=None,timer_paused_remaining=None)
   else:raise ValueError('Unsupported timer action')
   self._save()
   return self.snapshot()

class StableNoiseGate:
 """Hysteresis for a calibrated loudness + stable low-frequency signal.
 Reject self-playback: until true capture/playback-aligned AEC is validated,
 the raw mic must never be interpreted as 'external noise' while playing audio.
 """
 def __init__(self,on_delay=2.0,off_delay=10.0):
  self.on_delay=on_delay
  self.off_delay=off_delay
  self.began=None
  self.below=None
  self.active=False
 def update(self, now, db_spl, stable, own_sound, calibrated=True, threshold=40.0):
  if not calibrated or db_spl is None or own_sound:
   self.began=None
   self.below=None
   # Never start from contaminated samples. Active trigger is not automatically
   # claimed to be cancelled; activation life-cycle must check more state.
   return self.active
  if not self.active:
   if stable and db_spl>=threshold:
    if self.began is None:self.began=now
    if now-self.began>=self.on_delay:self.active=True;self.below=None
   else:self.began=None
  else:
   if db_spl < threshold-3 or not stable:
    if self.below is None:self.below=now
    if now-self.below>=self.off_delay:self.active=False;self.began=None
   else:self.below=None
  return self.active
