"""Global simulated disturbance and LED settings, independent of user modes."""
from pathlib import Path
import json
import threading
from runtime_store import atomic_json

SOURCES = ('street', 'train', 'construction', 'aircraft', 'ventilation', 'rain', 'wind', 'tone_100', 'bass_test')
LABELS = dict(zip(SOURCES, ('Highway', 'Train', 'Construction', 'Aircraft', 'Ventilation', 'Rain', 'Wind', '100 Hz sine', 'Multi-tone 50–400 Hz')))

class DisturbanceSettings:
    """Store source, volume and requested playback independently of masking."""
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.data = {'preset': 'street', 'volume': 20, 'enabled': False}
        if self.path.exists():
            try:
                self.data.update(self.validate(json.loads(self.path.read_text())))
            except (OSError, ValueError, TypeError):
                pass

    @staticmethod
    def validate(patch):
        if not isinstance(patch, dict) or not patch or not patch.keys() <= {'preset', 'volume', 'enabled'}:
            raise ValueError('Invalid disturbance settings.')
        if 'preset' in patch and patch['preset'] not in SOURCES:
            raise ValueError('Unknown disturbance preset.')
        if 'volume' in patch and (type(patch['volume']) is not int or not 0 <= patch['volume'] <= 100):
            raise ValueError('Volume must be an integer from 0 to 100.')
        if 'enabled' in patch and type(patch['enabled']) is not bool:
            raise ValueError('Enabled must be boolean.')
        return patch

    def snapshot(self):
        with self.lock:
            return dict(self.data)

    def patch(self, patch):
        with self.lock:
            value = {**self.data, **self.validate(patch)}
            atomic_json(self.path, value)
            self.data = value
            return dict(value)

    def cycle(self):
        with self.lock:
            current = self.snapshot()
            if not current['enabled']:
                return self.patch({'enabled': True, 'preset': SOURCES[0]})
            index = SOURCES.index(current['preset']) + 1
            return self.patch({'preset': SOURCES[index]} if index < len(SOURCES) else {'enabled': False})


class LedSettings:
    """Logical LED brightness and electrical polarity, not button polarity."""
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.data = {'brightness': 80, 'active_high': True}
        if self.path.exists():
            try:
                self.data.update(self.validate(json.loads(self.path.read_text())))
            except (OSError, ValueError, TypeError):
                pass

    @staticmethod
    def validate(patch):
        if not isinstance(patch, dict) or not patch or not patch.keys() <= {'brightness', 'active_high'}:
            raise ValueError('Invalid LED settings.')
        if 'brightness' in patch and (type(patch['brightness']) is not int or not 10 <= patch['brightness'] <= 100):
            raise ValueError('Brightness must be 10–100%.')
        if 'active_high' in patch and type(patch['active_high']) is not bool:
            raise ValueError('LED polarity must be boolean.')
        return patch

    def snapshot(self):
        with self.lock:
            return dict(self.data)

    def patch(self, patch):
        with self.lock:
            value = {**self.data, **self.validate(patch)}
            atomic_json(self.path, value)
            self.data = value
            return dict(value)
