"""Persist user intent and GPIO contact polarity in durable JSON files.

The physical amplifier guard, not these files, decides whether audio may play.
No saved state is evidence of a live or correctly wired amplifier.
"""
from __future__ import annotations
import json, os, secrets, threading
from pathlib import Path


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name('.' + path.name + '.' + secrets.token_hex(5))
    with tmp.open('w', encoding='utf-8') as fh:
        json.dump(value, fh, ensure_ascii=False, separators=(',', ':'))
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    # Best-effort directory sync to avoid a lost rename on sudden power loss.
    try:
        fd = os.open(str(path.parent), os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
    except OSError:
        pass


class ContactSettings:
    """GPIO24 pull-up: closed contact=LOW, open contact=HIGH."""
    def __init__(self, path):
        self.path=Path(path)
        self.lock=threading.RLock()
        self.closed_means_off=True
        if self.path.is_file():
            try:
                raw=json.loads(self.path.read_text(encoding='utf-8'))
                if type(raw) is dict and type(raw.get('closed_means_off')) is bool:
                    self.closed_means_off=raw['closed_means_off']
            except (OSError, ValueError, TypeError): pass

    def snapshot(self):
        with self.lock:
            return {'closed_means_off':self.closed_means_off,
                    'contact_type':'closed=OFF / open=ON' if self.closed_means_off else 'closed=ON / open=OFF'}

    def decode_high(self, high):
        if type(high) is not bool: raise ValueError('Raw GPIO level must be boolean.')
        with self.lock: return high if self.closed_means_off else not high

    def patch(self, closed_means_off):
        if type(closed_means_off) is not bool: raise ValueError('Invalid contact polarity.')
        with self.lock:
            atomic_json(self.path,{'closed_means_off':closed_means_off})
            self.closed_means_off=closed_means_off
            return self.snapshot()


class RuntimeSettings:
    """Persist requested user state, never infer actual audio/safety state from it."""
    DEFAULT={'mode':'custom','intensity':0,'smart_microphone_requested':False}
    VALID_MODES=('custom','work','focus','privacy','sleep','smart')
    def __init__(self,path):
        self.path=Path(path)
        self.lock=threading.RLock()
        self.data=dict(self.DEFAULT)
        if self.path.is_file():
            try:
                raw=json.loads(self.path.read_text(encoding='utf-8'))
                if type(raw) is dict:self.data.update(self.validate(raw))
            except (OSError,ValueError,TypeError):pass

    @classmethod
    def validate(cls,patch):
        if type(patch) is not dict or not patch.keys()<=cls.DEFAULT.keys():
            raise ValueError('Unknown runtime setting.')
        out={}
        if 'mode' in patch:
            if patch['mode'] not in cls.VALID_MODES:raise ValueError('Invalid mode.')
            out['mode']=patch['mode']
        if 'intensity' in patch:
            if type(patch['intensity']) is not int or not 0<=patch['intensity']<=100:
                raise ValueError('Invalid intensity.')
            out['intensity']=patch['intensity']
        if 'smart_microphone_requested' in patch:
            if type(patch['smart_microphone_requested']) is not bool:raise ValueError('Invalid Smart preference.')
            out['smart_microphone_requested']=patch['smart_microphone_requested']
        return out

    def snapshot(self):
        with self.lock:return dict(self.data)

    def patch(self,patch):
        new=self.validate(patch)
        with self.lock:
            merged={**self.data,**new}
            if merged!=self.data or not self.path.exists():
                atomic_json(self.path,merged)
                self.data=merged
            return dict(self.data)
