"""Optional single-I2S-microphone tonal reference analysis.

One internal mic estimates coherent tonal sources. It is not an error mic at
head position; no cancellation claim is made based on this data alone.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import struct
import subprocess
import threading
import time

import numpy as np

from settings_store import Store

RATE = 48000
CHANNELS = 2
SAMPLES_PER_READ = 4096


def spectral_reference(samples, rate=RATE, timestamp=None):
    """Estimate up to three separated 50–400 Hz sinusoidal components.

    Input should be mono, full-scale-normalized PCM; timestamp approximates
    acquisition time of final sample, not guaranteed ALSA hardware timestamp.
    """
    x = np.asarray(samples, dtype=np.float64)
    if x.size < 4096 or not np.all(np.isfinite(x)):
        raise ValueError('At least 4096 valid samples required.')
    x = x - np.mean(x)
    rms = float(np.sqrt(np.mean(x*x)))
    dbfs = round(20*math.log10(max(rms,1e-10)), 1)
    n = x.size
    window = np.hanning(n)
    # Zero padding interpolates the spectrum; physical resolution still 1/T.
    fft_n = 1 << (n * 4 - 1).bit_length()
    spectrum = np.abs(np.fft.rfft(x*window, n=fft_n))
    freqs = np.fft.rfftfreq(fft_n, 1/rate)
    indices = np.where((freqs >= 50) & (freqs <= 400))[0]
    pool = spectrum[indices]
    band_energy = float(np.sum(pool*pool)) + 1e-24
    selected = []
    for peak_index in indices[np.argsort(pool)[::-1]]:
        f = float(freqs[peak_index])
        if any(abs(f - other) < 14 for other in selected):
            continue
        selected.append(f)
        if len(selected) == 3:
            break
    results = []
    for f in selected:
        # Single-frequency least-squares projection, phase anchored at end.
        t = (np.arange(n, dtype=np.float64) - (n-1)) / rate
        complex_amp = 2.0 / float(np.sum(window)) * np.sum(x*window*np.exp(-2j*np.pi*f*t))
        amp = abs(complex_amp)
        if amp < 1e-5:
            continue
        local = (freqs >= f-8) & (freqs <= f+8)
        conf = min(1., float(np.sum(spectrum[local]**2) / band_energy))
        if conf < .10:
            continue
        results.append({'hz': round(f,2), 'amplitude': round(float(amp),7),
                        'phase_rad': round(float(np.angle(complex_amp)),6),
                        'confidence': round(conf,3)})
    results.sort(key=lambda item: item['amplitude'], reverse=True)
    return {'available': True, 'rms_dbfs': dbfs, 'peaks': results,
            'sample_rate': rate, 'timestamp_monotonic': timestamp if timestamp is not None else time.monotonic(),
            'note': 'Reference estimate at the internal microphone; not an ear-position noise-reduction measurement.'}


def resolve_capture_device(device, listing=None):
    """Select the known I2S card, never an arbitrary default microphone."""
    import re
    if device not in ('auto', 'default'):
        return device
    if listing is None:
        result = subprocess.run(['arecord', '-l'], capture_output=True, text=True,
                                timeout=4, env={**os.environ, 'LC_ALL': 'C'})
        listing = result.stdout + result.stderr
    matches = []
    for line in listing.splitlines():
        match = re.search(r'card (\d+):\s*(\S+) .*?device (\d+):', line, re.I)
        if match and any(name in line.lower() for name in ('googlevoi', 'voicehat', 'i2s', 'dmic', 'sph0645')):
            matches.append(f'plughw:CARD={match[2]},DEV={match[3]}')
    if len(set(matches)) != 1:
        raise RuntimeError('No unique I2S capture card found. Check arecord -l and select the ALSA device in Admin.')
    return matches[0]


class MicrophoneMonitor:
    """One capture process for diagnostics and Smart; no capture handover."""
    def __init__(self, store: Store):
        self.store = store
        self._thread = None
        self._stop = threading.Event()
        self._mutex = threading.RLock()
        self._config = None

    def configure(self):
        setting = self.store.admin()['mic']
        wanted = (setting['device'], setting['channel'])
        with self._mutex:
            if wanted == self._config and self._thread and self._thread.is_alive():
                return
            self.stop()
            self._config = wanted
            self._stop = threading.Event()
            self.store.atomic(self.store.mic_path, {'available': False, 'reason': 'Opening I2S capture…'})
            self._thread = threading.Thread(target=self._run, args=(*wanted, self._stop),
                                            daemon=True, name='aura-mic')
            self._thread.start()

    def stop(self):
        with self._mutex:
            self._stop.set()
            if self._thread and self._thread.is_alive():
                self._thread.join(timeout=6)
                if self._thread.is_alive():
                    raise RuntimeError('Previous microphone capture is still stopping.')
            self._config = None

    def status(self):
        import json
        try:
            result = json.loads(self.store.mic_path.read_text())
        except (OSError, ValueError):
            return {'available': False, 'reason': 'No microphone samples received.'}
        age = time.monotonic() - result.get('timestamp_monotonic', 0)
        if result.get('available') and not 0 <= age <= 1.0:
            return {'available': False, 'reason': 'Microphone signal is stale.'}
        return result

    def _run(self, device, channel, stop):
        import select
        import tempfile
        proc = None
        try:
            device = resolve_capture_device(device)
            cmd = ['arecord', '-q', '-D', device, '-f', 'S32_LE', '-r', str(RATE),
                   '-c', '2', '-t', 'raw', '--period-size', '512', '--buffer-size', '4096']
            with tempfile.TemporaryFile() as errors:
                proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=errors, bufsize=0)
                pending = bytearray()
                window = np.empty((0, 2), dtype=np.float64)
                last_report = 0.0
                last_data = time.monotonic()
                while not stop.is_set():
                    ready, _, _ = select.select([proc.stdout], [], [], .2)
                    if not ready:
                        if time.monotonic() - last_data > 2:
                            raise RuntimeError('ALSA capture timed out: ' + device)
                        continue
                    chunk = os.read(proc.stdout.fileno(), SAMPLES_PER_READ * 8)
                    if not chunk:
                        proc.wait(timeout=1)
                        errors.seek(0)
                        raise RuntimeError('ALSA: ' + errors.read(1000).decode(errors='replace'))
                    last_data = time.monotonic()
                    pending.extend(chunk)
                    usable = len(pending) // 8 * 8
                    if not usable:
                        continue
                    raw = np.frombuffer(pending[:usable], dtype='<i4').reshape(-1, 2)
                    frames = raw.astype(np.float64) / 2**31
                    del raw
                    del pending[:usable]
                    window = np.concatenate((window, frames))[-8192:]
                    now = time.monotonic()
                    if len(window) >= 8192 and now - last_report >= .16:
                        report = spectral_reference(window[:, channel], timestamp=now)
                        levels = np.sqrt(np.mean((window - window.mean(axis=0)) ** 2, axis=0))
                        report.update(device=device, channel=channel,
                                      channel_dbfs=[round(20 * math.log10(max(float(v), 1e-10)), 1) for v in levels])
                        if levels[channel] < 1e-9:
                            report.update(available=False, reason='Selected I2S channel has no signal. Check SEL and wiring.')
                        self.store.atomic(self.store.mic_path, report)
                        last_report = now
        except Exception as exc:
            if not stop.is_set():
                self.store.atomic(self.store.mic_path, {'available': False, 'reason': str(exc)[:400]})
        finally:
            if proc is not None:
                if proc.poll() is None:
                    proc.terminate()
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                proc.stdout.close()
