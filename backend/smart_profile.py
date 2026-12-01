"""Persistent Smart prototype options. Defaults off; no calibration is fabricated."""
from __future__ import annotations
import json,os,secrets,threading
from pathlib import Path

DEFAULT={'auto_enabled':False,'threshold_db':40.0,
         'phase_deg':180.0,'gain':12.0,'max_output':0.18,'offset_ms':0.0,
         'capture_device':'auto','channel':0}

class SmartSettings:
    def __init__(self,path):
        self.path=Path(path)
        self.lock=threading.RLock()
        self.data=dict(DEFAULT)
        if self.path.exists():
            try:
                saved=json.loads(self.path.read_text())
                if isinstance(saved,dict):
                    for k,v in saved.items():
                        try:self.data.update(self._validate({k:v}))
                        except ValueError:pass
            except (OSError,ValueError,TypeError):pass

    @staticmethod
    def _validate(patch):
        if not isinstance(patch,dict) or not patch or not patch.keys()<=DEFAULT.keys():
            raise ValueError('Unknown Smart setting.')
        out={}
        if 'auto_enabled' in patch:
            if type(patch['auto_enabled']) is not bool:raise ValueError('auto_enabled must be boolean.')
            out['auto_enabled']=patch['auto_enabled']
        if 'threshold_db' in patch:
            v=patch['threshold_db']
            if type(v) not in (int,float) or not 35<=v<=90:raise ValueError('Threshold must be 35–90 calibrated dB SPL.')
            out['threshold_db']=float(v)
        for key,low,high in (('phase_deg',0,360),('gain',0,80),('max_output',0,.6),('offset_ms',-10,10)):
            if key in patch:
                v=patch[key]
                if type(v) not in (int,float) or not low<=v<=high:raise ValueError(f'{key} must be {low}–{high}.')
                out[key]=float(v)
        if 'capture_device' in patch:
            v=patch['capture_device']
            if type(v) is not str or not 1<=len(v)<=80 or any(ch in v for ch in '\x00\r\n'):
                raise ValueError('Invalid ALSA device.')
            out['capture_device']=v
        if 'channel' in patch:
            v=patch['channel']
            if type(v) is not int or v not in (0,1):raise ValueError('Channel must be 0 or 1.')
            out['channel']=v
        return out

    def snapshot(self):
        with self.lock:return dict(self.data)

    def patch(self,patch):
        changed=self._validate(patch)
        with self.lock:
            after={**self.data,**changed}
            self.path.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.path.with_name('.'+self.path.name+'.'+secrets.token_hex(4))
            with tmp.open('w') as fh:
                json.dump(after,fh,separators=(',',':'))
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp,self.path)
            self.data=after
            return dict(after)
