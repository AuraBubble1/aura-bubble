"""Per-mode noise selection; saved state shared by all clients.

Labels describe spectral *character*, not a measured frequency response.
One noise sound is rendered at a time in the existing ALSA owner.
"""
from __future__ import annotations
import json, os, secrets, threading
from pathlib import Path

MODE_CHOICES = {
    'custom': ('off', 'brown', 'pink'),
    'work': ('off', 'brown', 'pink'),
    'focus': ('off', 'brown', 'green'),
    'privacy': ('off', 'white', 'pink'),
    'sleep': ('off', 'pink', 'brown'),
    'smart': ('off',),  # Internal mic experiment; do not mix self-generated noise into it.
}
NOISE_LABELS = {
    'off': ('OFF', 'Silent'),
    'brown': ('Brown Noise', 'Low-frequency emphasis'),
    'pink': ('Pink Noise', '1/f spectrum'),
    'white': ('White Noise', 'Broadband spectrum'),
    'green': ('Green Noise', 'Mid-frequency emphasis'),
    'tone': ('Tone', 'Adjustable 40–1000 Hz'),
}
MODE_PROFILE = {mode: mode for mode in MODE_CHOICES}
DEFAULT_LEVEL = {'custom':12, 'work':12, 'focus':12, 'privacy':15, 'sleep':6, 'smart':0}

class ModeNoiseSettings:
    def __init__(self,path):
        self.path=Path(path)
        self.lock=threading.RLock()
        self.selected={key:'off' for key in MODE_CHOICES}
        self.custom_sound='off'
        if self.path.is_file():
            try:
                saved=json.loads(self.path.read_text())
                if isinstance(saved,dict):
                    for k,v in saved.items():
                        if k in MODE_CHOICES and (v in MODE_CHOICES[k] or k=='custom' and v in NOISE_LABELS):self.selected[k]=v
            except (OSError,ValueError,TypeError):pass

    def snapshot(self):
        with self.lock:return dict(self.selected)

    def select(self,mode,sound):
        allowed = MODE_CHOICES.get(mode,())
        if mode=='custom':allowed=(*allowed,'white','green','tone')
        if sound not in allowed:
            raise ValueError('Sound is not available for this mode.')
        with self.lock:
            after={**self.selected,mode:sound}
            self.path.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.path.with_name('.'+self.path.name+'.'+secrets.token_hex(4))
            with tmp.open('w') as fh:
                json.dump(after,fh,separators=(',',':'))
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp,self.path)
            self.selected=after
            return sound

    def configure_custom(self, sound):
        if sound not in NOISE_LABELS:
            raise ValueError('Invalid Custom sound.')
        self.custom_sound = sound

    def choices(self,mode):
        base=MODE_CHOICES.get(mode,('off',))
        selected=self.snapshot().get(mode,'off')
        if mode=='custom' and self.custom_sound not in base:
            other = selected if selected not in ('off', self.custom_sound) else 'brown'
            return ('off', self.custom_sound, other)
        if mode=='custom' and selected not in base:
            # Admin may configure an additional Custom sound; show max 3.
            return ('off',selected,'brown')
        return base

    def public(self,mode):
        return {'mode':mode,'selected':self.snapshot().get(mode,'off'),
                'options':[{'key':v,'label':NOISE_LABELS[v][0],'frequency':NOISE_LABELS[v][1]}
                           for v in self.choices(mode)]}
