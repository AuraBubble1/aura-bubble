"""AuraBubble : independent audio PROCESS and table-driven harmonic DSP.

The phone NEVER sends audio frames to the Pi. HTTP changes control values only.
Stressor remains on its independent stereo channel; anti coefficients affect only ANC.
"""
import math
import multiprocessing as mp
import os
import struct
import subprocess
import threading
import time
from array import array

from dsp_core import BLOCK, DEVICE, PREDELAY_MS, RATE, Signal, _at, _clip
from dsp_adaptive import AudioEngine6, DSP6, FREQUENCIES, MAX_COEFF, TONES

# These frequencies are exact integers, hence the synth tables repeat every second.
SYNTH_PERIOD = RATE

class FastDSP(DSP6):
    def __init__(self, seed=101):
        super().__init__(seed)
        # The expensive sin/cos work is performed ONCE before the audio starts.
        self.waves = {}
        self.combined = array('f', [0.]) * SYNTH_PERIOD
        for freq, amplitude in TONES:
            phase = 2.0 * math.pi * freq / RATE
            offset = -2.0 * math.pi * freq * PREDELAY_MS / 1000.0
            sin_wave = array('f', (math.sin(i*phase+offset) for i in range(SYNTH_PERIOD)))
            cos_wave = array('f', (math.cos(i*phase+offset) for i in range(SYNTH_PERIOD)))
            self.waves[int(freq)] = (sin_wave, cos_wave)
            for i in range(SYNTH_PERIOD):
                # At index i source(t) uses phase i*phase (without pre-delay).
                self.combined[i] += amplitude * math.sin(i*phase)
        self.ramp = 0.

    def block(self, s, stopping=False):
        if s['preset'] != 'bass_test' or not s.get('_lab', False):
            return super().block(s, stopping)
        if self.preset != 'bass_test':
            self.prior_preset, self.preset = self.preset, 'bass_test'
            self.crossfade = 0.
        noise_target = .17 * s['volume'] / 100.
        anti_target = (.17 * .25 * 10 ** (s['anc_level_db'] / 20) *
                       s['strength'] / 100 if s['anc_enabled'] else 0.)
        smooth = 1. - math.exp(-1. / (RATE * .035))
        block_smooth = 1. - math.exp(-BLOCK / (RATE * .035))
        targets = s.get('_coefficients', {})
        # Calculate interpolation parameters once per block; 44k/s inner loop has no trigonometry.
        weights = []
        for freq, amplitude in TONES:
            current = self.smooth_coeff[int(freq)]
            goal = targets.get(int(freq), (0., 0.))
            current[0] += block_smooth * (goal[0] - current[0])
            current[1] += block_smooth * (goal[1] - current[1])
            sin_wave, cos_wave = self.waves[int(freq)]
            weights.append((amplitude * current[0], amplitude * current[1], sin_wave, cos_wave))
        mix = self.swap_blend
        out = bytearray(BLOCK * 4)
        for i in range(BLOCK):
            ix = self.index % SYNTH_PERIOD
            # Keep RNG/filters moving so a later preset change behaves as before.
            w = self.rng.uniform(-1., 1.)
            self.low += .014 * (w - self.low)
            self.mid += .19 * (w - self.mid)
            x = float(self.combined[ix])
            if self.crossfade < 1.:
                old = Signal.source(self.prior_preset, self.index / RATE,
                                    w, self.low, self.mid)
                x = old * (1 - self.crossfade) + x * self.crossfade
                self.crossfade = min(1., self.crossfade + 1. / (RATE * .08))
            self.history[self.cursor] = _clip(x)
            noise = _at(self.history, self.cursor - PREDELAY_MS * RATE / 1000.)
            anti = 0.
            for re, im, sin_wave, cos_wave in weights:
                anti += re * sin_wave[ix] + im * cos_wave[ix]
            self.noise_amp += smooth * (noise_target - self.noise_amp)
            self.anc_amp += smooth * (anti_target - self.anc_amp)
            self.swap_blend += smooth * (float(s['swap_channels']) - self.swap_blend)
            if stopping:
                self.run_fade = max(0., self.run_fade - 1. / (RATE * .035))
            else:
                self.run_fade = min(1., self.run_fade + 1. / (RATE * .035))
            n = noise * self.noise_amp * self.run_fade
            a = anti * self.anc_amp * self.run_fade
            mix = self.swap_blend
            struct.pack_into('<hh', out, 4*i,
                             int(_clip(a*(1-mix) + n*mix)*32767),
                             int(_clip(n*(1-mix) + a*mix)*32767))
            self.cursor = (self.cursor + 1) % len(self.history)
            self.index += 1
        return bytes(out)


def audio_process(conn, init):
    """Dedicated process avoids Python GIL contention with web requests."""
    proc = None
    try:
        dsp = FastDSP(seed=2026)
        s = dict(init)
        stop = False
        base = ['aplay', '-q', '-D', DEVICE, '-t', 'raw', '-f', 'S16_LE',
                '-r', str(RATE), '-c', '2']
        # Larger buffers eliminate many underruns; measurements wait for them.
        for cmd in ([*base, '-B', '240000', '-F', '60000'], base):
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            time.sleep(.06)
            if proc.poll() is None:
                break
        if proc.poll() is not None:
            raise RuntimeError(proc.stderr.read().decode(errors='replace')[:500])
        conn.send({'ready': True})
        while proc.poll() is None:
            # Last received settings win; do not restart the sound device.
            while conn.poll():
                try:
                    message = conn.recv()
                except EOFError:
                    stop = True
                    break
                if message.get('stop'):
                    stop = True
                elif 'state' in message:
                    s = message['state']
            proc.stdin.write(dsp.block(s, stopping=stop))
            if stop and dsp.run_fade == 0:
                break
        if proc.poll() is not None and not stop:
            raise RuntimeError(proc.stderr.read().decode(errors='replace')[:500] or 'ALSA beendet')
    except Exception as exc:
        try:
            conn.send({'error': str(exc)})
        except Exception:
            pass
    finally:
        if proc:
            try: proc.stdin.close()
            except (OSError, AttributeError): pass
            if proc.poll() is None: proc.terminate()
            try: proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        try: conn.close()
        except Exception: pass


class AudioEngine7(AudioEngine6):
    def __init__(self):
        super().__init__()
        self._context = mp.get_context('spawn')
        self._child = None
        self._pipe = None
        self._ready = False

    def _state(self):
        return {**self._settings, '_lab': self._lab,
                '_coefficients': dict(self._coefficients)}

    def _notify(self):
        if self._pipe and self._child and self._child.is_alive():
            try: self._pipe.send({'state': self._state()})
            except (OSError, EOFError, BrokenPipeError): pass

    def _poll(self):
        if self._pipe:
            try:
                while self._pipe.poll():
                    msg = self._pipe.recv()
                    if msg.get('ready'):self._ready = True
                    if msg.get('error'):self._error = msg['error']
            except (EOFError, OSError): pass

    def configure(self, **updates):
        with self._lock:
            data = super().configure(**updates)
            self._notify()
            return data

    def enable_lab(self, on):
        with self._lock:
            result = super().enable_lab(on)
            self._notify()
            return result

    def coefficient(self, freq, re, im):
        with self._lock:
            result = super().coefficient(freq, re, im)
            self._notify()
            return result

    def set_coefficients(self, values):
        with self._lock:
            result = super().set_coefficients(values)
            self._notify()
            return result

    def start(self):
        with self._lock:
            if self._child and self._child.is_alive():return self.status()
            if self._pipe:
                self._pipe.close()
                self._pipe = None
            parent, child = self._context.Pipe(duplex=True)
            self._pipe = parent
            self._child = self._context.Process(target=audio_process, args=(child, self._state()),
                                                daemon=True, name='AuraBubble-Audio')
            self._ready = False
            self._error = None
            try:
                self._child.start()
            except Exception:
                self._pipe.close()
                self._pipe = None
                raise
            finally:
                child.close()
            return self.status()

    def stop(self):
        with self._lock:
            child = self._child
            if child and child.is_alive() and self._pipe:
                try: self._pipe.send({'stop': True})
                except (OSError, EOFError): pass
        if child and child.is_alive():
            child.join(timeout=1.25)
            if child.is_alive():
                child.terminate()
                child.join(timeout=1.)
        return self.status()

    def status(self):
        with self._lock:
            self._poll()
            s = self._settings
            if self._child and not self._child.is_alive() and self._child.exitcode not in (0, None) and not self._error:
                self._error = f'Audio-Prozess beendet ({self._child.exitcode})'
            return {'running': bool(self._child and self._child.is_alive()),
                    'ready': self._ready,
                    'volume': s['volume'], 'preset': s['preset'],
                    'anc_enabled': s['anc_enabled'],
                    'left_channel': 'noise' if s['swap_channels'] else 'anc',
                    'right_channel': 'anc' if s['swap_channels'] else 'noise',
                    'error': self._error}


engine = AudioEngine7()


# AURABUBBLE_V12_INTEGRATED_HOOK
# Install only on the actual v0.7 process DSP. Legacy DSP5/6 remain unchanged.
# The hook accepts stopping=..., including legacy lab processing.
from pathlib import Path as _aura_path
from stereo_mixer import install_dsp_hook as _aura_install_v12
_aura_install_v12(FastDSP, _aura_path(__file__).resolve().parent / 'data' / 'render.json', RATE)
