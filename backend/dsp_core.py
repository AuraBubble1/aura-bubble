"""AuraBubble .  source presets; independent reference/noise and anti paths.

Open-loop LAB generator. The anti path is derived from known internal reference,
never from a live external sound; no guarantee of cancellation at the listener.
"""
import math
import os
import random
import struct
import subprocess
import threading
import time

from phase_rotation import quadrature_block

RATE = 44100
BLOCK = 512
PREDELAY_MS = 85.0  # constant reference latency. ANC may lead/lag without changing noise.
MAX_OFFSET_MS = 70.0
RING = int(RATE * (PREDELAY_MS + MAX_OFFSET_MS + 10) / 1000) + 8
DEVICE = os.getenv('AURABUBBLE_AUDIO_DEVICE', 'plughw:CARD=Headphones,DEV=0')
PRESETS = ('street', 'construction', 'train', 'rain', 'wind', 'bass_test', 'tone_100')


def _clip(x):
    return max(-1.0, min(1.0, x))


def _at(buf, index):
    """Interpolate a ring position at fractional sample index."""
    floor = math.floor(index)
    frac = index - floor
    return buf[floor % len(buf)] * (1.0 - frac) + buf[(floor + 1) % len(buf)] * frac


class Signal:
    """Restore original v2 noise recipes and cross-fades (without processing ANC)."""
    @staticmethod
    def source(preset, t, white, low, mid):
        if preset == 'tone_100':
            # Testsignal: ein einzelner, reiner 100-Hz-Sinus.
            return math.sin(2 * math.pi * 100.0 * t)
        # Band-limited, synthetic environmental sound profiles. They are not
        # field recordings; slow envelopes introduce realistic variation.
        def tone(frequency):
            return math.sin(2 * math.pi * frequency * t)
        if preset == 'street':
            swell = .55 + .35 * tone(.22) ** 2
            return swell * (.9 * low + .24 * tone(78) + .16 * tone(126) + .10 * tone(247))
        if preset == 'construction':
            pulse = .35 + .65 * tone(.8) ** 2
            return pulse * (.7 * low + .24 * tone(94) + .19 * tone(187) + .08 * tone(313))
        if preset == 'train':
            roll = .7 + .25 * tone(2.4)
            return roll * (.8 * low + .23 * tone(63) + .18 * tone(173) + .09 * tone(284))
        if preset == 'aircraft':
            return (.8 + .12 * tone(.17)) * (.65 * low + .27 * tone(72) + .19 * tone(144) + .10 * tone(288))
        if preset == 'ventilation':
            return .65 * low + .22 * tone(100) + .14 * tone(200) + .07 * tone(300)
        if preset == 'rain':
            return .8 * low + .10 * tone(151) + .06 * tone(327)
        if preset == 'wind':
            return (1.6 * low + .16 * tone(67)) * (.5 + .4 * tone(.12)**2)
        # Additional optional lab multi-tone. Other five presets are unchanged.
        return sum(a * math.sin(2 * math.pi * f * t) for f, a in
                   [(55, .18), (73, .16), (97, .14), (142, .11), (211, .10), (307, .08), (390, .07)])


class DSP:
    def __init__(self, seed=101):
        self.rng = random.Random(seed)
        self.low = self.mid = self.filtered = 0.0
        self.preset = 'street'
        self.prior_preset = 'street'
        self.crossfade = 1.0
        self.history = [0.0] * RING
        self.anc_history = [0.0] * RING
        self.cursor = 0
        self.index = 0
        self.noise_amp = self.anc_amp = 0.0
        self.swap_blend = 0.0
        self.run_fade = 0.0

    def block(self, s, stopping=False):
        preset = s['preset']
        if preset != self.preset:
            self.prior_preset, self.preset = self.preset, preset
            self.crossfade = 0.0
        # The anti-signal is derived from the actual disturbance amplitude.
        noise_target = .17 * s['volume'] / 100.0
        anc_target = (noise_target * 10 ** (s['anc_level_db'] / 20.0)
                      * s['strength'] / 100.0 if s['anc_enabled'] else 0.0)
        cutoff = float(s['filter_hz'])
        alpha = 1 if cutoff <= 0 else 1 - math.exp(-2 * math.pi * cutoff / RATE)
        delay = float(s['offset_ms']) * RATE / 1000
        noise_back = PREDELAY_MS * RATE / 1000
        anti_back = noise_back + delay
        # 180 degrees is the exact inverse, 0 degrees is the original phase.
        # Intermediate angles use a centered Hilbert approximation; phase and
        # time offset are independent controls on the direct reference only.
        phase = math.radians(float(s.get('anc_phase_deg', 180)))
        in_phase, quadrature = math.cos(phase), -math.sin(phase)
        rotated = (quadrature_block(self.anc_history, self.cursor, anti_back, BLOCK)
                   if abs(quadrature) > 1e-8 and s['anc_enabled'] else None)
        out = bytearray(BLOCK * 4)
        for i in range(BLOCK):
            t = self.index / RATE
            w = self.rng.uniform(-1, 1)
            self.low += .014 * (w - self.low)
            self.mid += .19 * (w - self.mid)
            x = Signal.source(preset, t, w, self.low, self.mid)
            if self.crossfade < 1.0:
                old = Signal.source(self.prior_preset, t, w, self.low, self.mid)
                x = old * (1-self.crossfade) + x*self.crossfade
                self.crossfade = min(1, self.crossfade + 1 / (RATE * .08))
            x = _clip(x)
            # The ANC-only filter has no effect on the noise history or output.
            self.filtered += alpha * (x - self.filtered)
            self.history[self.cursor] = x
            self.anc_history[self.cursor] = self.filtered
            noise = _at(self.history, self.cursor - noise_back)
            anti = in_phase * _at(self.anc_history, self.cursor - anti_back)
            if rotated is not None:
                anti += quadrature * rotated[i]
            # Independent amplitude envelopes, about 35 ms for changes.
            smoothing = 1 / (RATE * .035)
            self.noise_amp += smoothing * (noise_target - self.noise_amp)
            self.anc_amp += smoothing * (anc_target - self.anc_amp)
            self.swap_blend += smoothing * (float(s['swap_channels']) - self.swap_blend)
            if stopping:self.run_fade = max(0, self.run_fade - 1/(RATE * .035))
            else:self.run_fade = min(1, self.run_fade + 1/(RATE * .035))
            n = noise * self.noise_amp * self.run_fade
            a = anti * self.anc_amp * self.run_fade
            mix = self.swap_blend
            left = a*(1-mix) + n*mix
            right = n*(1-mix) + a*mix
            struct.pack_into('<hh', out, 4*i, int(_clip(left)*32767), int(_clip(right)*32767))
            self.cursor = (self.cursor+1) % len(self.history)
            self.index += 1
        return bytes(out)


class AudioEngine:
    def __init__(self):
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = self._process = None
        self._error = None
        self._settings = {'preset':'street','volume':25,'anc_enabled':False,
                          'offset_ms':0.0,'filter_hz':1600,'anc_level_db':-6.0,'anc_phase_deg':180.0,
                          'swap_channels':False,'strength':70,'smart_reference':False}

    def config(self):
        with self._lock:return dict(self._settings)

    def configure(self, **updates):
        with self._lock:
            for key,val in updates.items():
                if key == 'anc_filter_hz':key = 'filter_hz'
                if key not in self._settings:raise ValueError('Unbekannte Audioeinstellung: '+key)
                self._settings[key] = val
            return dict(self._settings)

    def status(self):
        with self._lock:
            s = dict(self._settings)
            return {'running':bool(self._thread and self._thread.is_alive() and (self._process is None or self._process.poll() is None)),
                    'volume':s['volume'],'preset':s['preset'], 'anc_enabled':s['anc_enabled'],
                    'left_channel':'noise' if s['swap_channels'] else 'anc',
                    'right_channel':'anc' if s['swap_channels'] else 'noise',
                    'error':self._error}

    def start(self):
        with self._lock:
            if self._thread and self._thread.is_alive():return self.status()
            self._stop.clear();self._error=None
            self._thread = threading.Thread(target=self._run,daemon=True,name='aurabubble-v5-audio')
            self._thread.start()
        return self.status()

    def stop(self):
        self._stop.set()
        with self._lock:thread=self._thread
        if thread and thread.is_alive():thread.join(timeout=1.5)
        return self.status()

    def _run(self):
        proc=None
        try:
            base=['aplay','-q','-D',DEVICE,'-t','raw','-f','S16_LE','-r',str(RATE),'-c','2']
            for cmd in ([*base,'-B','80000','-F','20000'],base):
                proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
                time.sleep(.04)
                if proc.poll() is None:break
                if cmd is base:raise RuntimeError(proc.stderr.read().decode(errors='replace')[:300])
            with self._lock:self._process=proc
            dsp=DSP(seed=2026)
            while proc.poll() is None:
                with self._lock:s=dict(self._settings)
                b=dsp.block(s,stopping=self._stop.is_set())
                proc.stdin.write(b)
                if self._stop.is_set() and dsp.run_fade == 0:break
            if proc.poll() is not None and not self._stop.is_set():
                raise RuntimeError(proc.stderr.read().decode(errors='replace')[:300] or 'aplay beendet')
        except (OSError,RuntimeError,BrokenPipeError) as e:
            with self._lock:self._error=str(e)
        finally:
            if proc:
                try:proc.stdin.close()
                except (OSError,AttributeError):pass
                if proc.poll() is None:proc.terminate()
                try:proc.wait(timeout=1)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
            with self._lock:self._process=None

engine=AudioEngine()
