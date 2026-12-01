"""AuraBubble  configuration, fixed demo PIN and safe on-disk state.

No dependency on the legacy  implementation, or on Raspberry Pi hardware.
"""
from __future__ import annotations

import copy
import hmac
import hashlib
import json
import os
from pathlib import Path
import secrets
import threading
import time

MODES = {
    'custom': {'name': 'Custom', 'detail': 'Personal'},
    'work': {'name': 'Work', 'detail': 'Working'},
    'focus': {'name': 'Focus', 'detail': 'Deep work'},
    'privacy': {'name': 'Privacy', 'detail': 'Sound masking'},
    'sleep': {'name': 'Sleep', 'detail': 'Relax'},
    'smart': {'name': 'Smart', 'detail': 'Internal microphone'},
}
SOUND_KINDS = {'off', 'pink', 'brown', 'white', 'green', 'tone', 'mp3'}
DEFAULT = {
    'version': 12,
    'selected_mode': 'focus',
    'mic': {'device': 'auto', 'channel': 0, 'enabled': False,
            'phase_deg': 180, 'gain': 12., 'max_output': .18,
            'minimum_confidence': .55, 'offset_ms': 0.0},
    'modes': {k: {'sound': 'off', 'volume': 15, 'tone_hz': 100, 'anc_strength': 70,
                  'media_id': None} for k in MODES},
}


def clamp(value, low, high):
    return min(high, max(low, value))


def validate_mode_patch(patch):
    if not isinstance(patch, dict) or not patch:
        raise ValueError('Expected nonempty mode configuration.')
    allowed = {'sound', 'volume', 'tone_hz', 'media_id', 'anc_strength'}
    if not patch.keys() <= allowed:
        raise ValueError('Unknown mode configuration field.')
    out = {}
    if 'sound' in patch:
        if patch['sound'] not in SOUND_KINDS:
            raise ValueError('Invalid sound type.')
        out['sound'] = patch['sound']
    if 'volume' in patch:
        if isinstance(patch['volume'], bool) or not isinstance(patch['volume'], (int, float)) or not 0 <= patch['volume'] <= 100:
            raise ValueError('Volume must be between 0 and 100.')
        out['volume'] = int(patch['volume'])
    if 'anc_strength' in patch:
        value = patch['anc_strength']
        if isinstance(value, bool) or not isinstance(value,(int,float)) or not 0 <= value <= 100:
            raise ValueError('ANC strength must be between 0 and 100%.')
        out['anc_strength'] = int(value)
    if 'tone_hz' in patch:
        if isinstance(patch['tone_hz'], bool) or not isinstance(patch['tone_hz'], (int, float)) or not 40 <= patch['tone_hz'] <= 1000:
            raise ValueError('Tone frequency must be 40–1000 Hz.')
        out['tone_hz'] = round(float(patch['tone_hz']), 2)
    if 'media_id' in patch:
        if patch['media_id'] is not None and (not isinstance(patch['media_id'], str) or
            len(patch['media_id']) != 32 or not all(c in '0123456789abcdef' for c in patch['media_id'])):
            raise ValueError('Invalid audio ID.')
        out['media_id'] = patch['media_id']
    return out


class Store:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.media = self.root / 'media'
        self.media.mkdir(exist_ok=True)
        self.path = self.root / 'state.json'
        self.render = self.root / 'render.json'
        self.mic_path = self.root / 'mic.json'
        self.lock = threading.RLock()
        self.data = copy.deepcopy(DEFAULT)
        if self.path.exists():
            loaded = json.loads(self.path.read_text())
            for key in ('selected_mode', 'mic', 'modes'):
                if key in loaded:
                    if isinstance(loaded[key], dict) and isinstance(self.data[key], dict):
                        for subkey, subvalue in loaded[key].items():
                            if subkey in self.data[key] and isinstance(subvalue, dict):
                                self.data[key][subkey].update(subvalue)
                            elif subkey in self.data[key]:
                                self.data[key][subkey] = subvalue
                    else:
                        self.data[key] = loaded[key]
        if self.data['selected_mode'] not in MODES:
            self.data['selected_mode'] = 'work'
        self._write_render()

    @staticmethod
    def atomic(path, payload):
        path = Path(path)
        tmp = path.with_name(f'.{path.name}.{secrets.token_hex(6)}.tmp')
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(payload, fh, separators=(',', ':'), ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)

    def _write_render(self):
        selected = self.data['selected_mode']
        m = self.data['modes'][selected]
        media_id = m.get('media_id')
        pcm = self.media / (media_id + '.pcm') if media_id else None
        render = {'mode': selected, 'sound': m['sound'], 'volume': m['volume'],
                  'tone_hz': m['tone_hz'], 'pcm_path': str(pcm) if pcm and pcm.is_file() else None,
                  'mic_enabled': bool(self.data['mic']['enabled']),
                  'mic_phase_deg': self.data['mic']['phase_deg'],
                  'mic_offset_ms': self.data['mic']['offset_ms'],
                  'mic_gain': self.data['mic']['gain'],
                  'mic_max_output': self.data['mic']['max_output'],
                  'mic_minimum_confidence': self.data['mic']['minimum_confidence'],
                  'mic_path': str(self.mic_path)}
        self.atomic(self.render, render)

    def set_render_volume(self, volume):
        """Apply a temporary sleep fade without changing the saved volume."""
        with self.lock:
            render = json.loads(self.render.read_text())
            render['volume'] = volume
            self.atomic(self.render, render)

    def _save(self):
        self.atomic(self.path, self.data)
        self._write_render()

    def public(self):
        with self.lock:
            return {'selected_mode': self.data['selected_mode'],
                    'modes': [{**{'key':k}, **MODES[k], 'sound': self.data['modes'][k]['sound']}
                              for k in MODES], 'mic_enabled': self.data['mic']['enabled'],
                    'physical_reduction_db': None}

    def admin(self):
        with self.lock:
            return copy.deepcopy(self.data)

    def select(self, key):
        if key not in MODES: raise ValueError('Unknown mode.')
        with self.lock:
            self.data['selected_mode'] = key
            self._save()
            return self.public()

    def mode_patch(self, key, patch):
        if key not in MODES: raise ValueError('Unknown mode.')
        values = validate_mode_patch(patch)
        with self.lock:
            after = {**self.data['modes'][key], **values}
            if after['sound'] == 'mp3':
                media = after.get('media_id')
                if not media or not (self.media / (media + '.pcm')).is_file():
                    raise ValueError('Upload and select an MP3 file first.')
            self.data['modes'][key] = after
            self._save()
            return copy.deepcopy(after)

    def mic_patch(self, patch):
        allowed = {'device', 'channel', 'enabled', 'phase_deg', 'gain', 'max_output', 'minimum_confidence', 'offset_ms'}
        if not isinstance(patch, dict) or not patch or not patch.keys() <= allowed:
            raise ValueError('Invalid microphone configuration.')
        values = {}
        for k, v in patch.items():
            if k == 'device':
                if not isinstance(v, str) or not 1 <= len(v) <= 80 or any(ch in v for ch in '\x00\r\n'):
                    raise ValueError('Invalid ALSA device.')
            elif k in ('enabled',):
                if not isinstance(v, bool): raise ValueError(f'{k} must be a boolean.')
            elif k == 'channel':
                if type(v) is not int or v not in (0, 1): raise ValueError('Channel must be 0 or 1.')
            else:
                bounds = {'phase_deg': (0,360), 'gain':(0,80), 'max_output':(0,.60), 'minimum_confidence':(.2,.99), 'offset_ms':(-10,10)}[k]
                if isinstance(v, bool) or not isinstance(v,(int,float)) or not bounds[0] <= v <= bounds[1]:
                    raise ValueError(f'{k} outside safe range {bounds}.')
            values[k] = v
        with self.lock:
            self.data['mic'].update(values)
            self._save()
            return copy.deepcopy(self.data['mic'])


class DemoSessions:
    """Fixed prototype passcode; time-limited authenticated, HttpOnly cookies.

    A four-character passcode is NOT suitable for an internet-exposed service.
    """
    def __init__(self):
        self._secret = secrets.token_bytes(32)
        self._failures = {}
        self._lock = threading.Lock()

    def verify_password(self, password, client='unknown'):
        """Revalidate the admin password with the login rate limit.

        Used both for creating sessions and for confirming privileged power
        operations. Repeated failed confirmations cannot bypass login limits.
        """
        now = time.monotonic()
        with self._lock:
            failures = [t for t in self._failures.get(client, []) if now - t < 300]
            if len(failures) >= 5:
                raise PermissionError('Too many attempts. Try again in five minutes.')
            if not hmac.compare_digest(str(password).encode(), b'fish'):
                failures.append(now)
                self._failures[client] = failures
                raise PermissionError('Incorrect password.')
            self._failures.pop(client, None)

    def login(self, password, client='unknown'):
        """Create a time-limited administrator session after authentication."""
        self.verify_password(password, client)
        expiry = int(time.time()) + 3600
        nonce = secrets.token_hex(16)
        content = f'{expiry}.{nonce}'
        signature = hmac.new(self._secret, content.encode(), hashlib.sha256).hexdigest()
        return content + '.' + signature

    def valid(self, token):
        if not token or not isinstance(token, str): return False
        parts = token.split('.')
        if len(parts) != 3: return False
        expiry, nonce, signature = parts
        if not expiry.isdigit() or len(nonce) != 32 or len(signature) != 64: return False
        if int(expiry) < time.time(): return False
        expected = hmac.new(self._secret, f'{expiry}.{nonce}'.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)
