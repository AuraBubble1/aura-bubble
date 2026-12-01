"""AuraBubble  audio: preserved / noise, independent narrowband
phasor anti path for the fixed laboratory multi-tone stimulus. No direct audio
or AGC from mobile network; measurements only update anti coefficients.
"""
import math
import threading
from dsp_core import AudioEngine, DSP, Signal, RATE, BLOCK, _clip, _at, PREDELAY_MS
import struct

# Exactly the harmonic list used by Signal.source('bass_test') in v0.5.
TONES = ((55., .18), (73., .16), (97., .14), (142., .11),
         (211., .10), (307., .08), (390., .07))
FREQUENCIES = [int(f) for f, _ in TONES]
MAX_COEFF = 1.5

class DSP6(DSP):
    def __init__(self, seed=101):
        super().__init__(seed)
        self.smooth_coeff = {int(f): [0., 0.] for f, _ in TONES}

    def block(self, s, stopping=False):
        # For all original five stimuli, preserve v0.5 samples bit-for-bit.
        # Keep bass_test open-loop behaviour too until laboratory mode selected.
        if s['preset'] != 'bass_test' or not s.get('_lab', False):
            return super().block(s, stopping)
        # For bass_test lab, the noise path is STILL v0.5's reference-only
        # samples, at the same fixed digital gain. Only anti wave is replaced.
        preset = s['preset']
        if preset != self.preset:
            self.prior_preset, self.preset = self.preset, preset
            self.crossfade = 0.
        noise_target = .17 * s['volume'] / 100.
        anti_target = (.17 * .25 * 10**(s['anc_level_db'] / 20.) *
                       s['strength'] / 100. if s['anc_enabled'] else 0.)
        out = bytearray(BLOCK * 4)
        smooth = 1. / (RATE * .035)
        target = s.get('_coefficients', {})
        for i in range(BLOCK):
            t = self.index / RATE
            w = self.rng.uniform(-1, 1)
            self.low += .014 * (w - self.low)
            self.mid += .19 * (w - self.mid)
            x = Signal.source(preset, t, w, self.low, self.mid)
            if self.crossfade < 1:
                old = Signal.source(self.prior_preset, t, w, self.low, self.mid)
                x = old*(1-self.crossfade) + x*self.crossfade
                self.crossfade = min(1., self.crossfade + 1/(RATE*.08))
            self.history[self.cursor] = _clip(x)
            noise = _at(self.history, self.cursor - PREDELAY_MS * RATE / 1000.)
            anti = 0.
            for f, a in TONES:
                key = int(f)
                goal = target.get(key, (0., 0.))
                cur = self.smooth_coeff[key]
                cur[0] += smooth * (goal[0] - cur[0])
                cur[1] += smooth * (goal[1] - cur[1])
                # fixed phase relative to the original source generator;
                # reference delay is the same as in the noise path.
                phi = 2*math.pi*f * (t-PREDELAY_MS/1000.)
                anti += a * (cur[0]*math.sin(phi)+cur[1]*math.cos(phi))
            self.noise_amp += smooth * (noise_target - self.noise_amp)
            self.anc_amp += smooth * (anti_target - self.anc_amp)
            self.swap_blend += smooth * (float(s['swap_channels'])-self.swap_blend)
            if stopping:self.run_fade = max(0., self.run_fade - 1/(RATE*.035))
            else:self.run_fade = min(1., self.run_fade + 1/(RATE*.035))
            n = noise*self.noise_amp*self.run_fade
            a = anti*self.anc_amp*self.run_fade
            m = self.swap_blend
            struct.pack_into('<hh',out,4*i,int(_clip(a*(1-m)+n*m)*32767),
                             int(_clip(n*(1-m)+a*m)*32767))
            self.cursor=(self.cursor+1)%len(self.history)
            self.index += 1
        return bytes(out)

class AudioEngine6(AudioEngine):
    def __init__(self):
        super().__init__()
        self._lab = False
        self._coefficients = {int(f):(0.,0.) for f,_ in TONES}
        self._revision = 0

    def configure(self, **updates):
        # Switching to an original v0.2 preset automatically returns to
        # the known open-loop path (without altering the source level).
        with self._lock:
            if self._lab and updates.get('preset', 'bass_test') != 'bass_test':
                self._lab = False
                self._revision += 1
            return super().configure(**updates)

    def lab(self):
        with self._lock:
            return {'enabled':self._lab,'revision':self._revision,'frequencies_hz':FREQUENCIES,
                    'coefficients':{str(k):{'inphase':v[0],'quadrature':v[1]}
                                    for k,v in self._coefficients.items()},
                    'note':'Langsame Messwertoptimierung; kein sample-synchrones FxLMS'}

    def enable_lab(self,on):
        with self._lock:
            if on and self._settings['preset'] != 'bass_test':
                raise ValueError('Zuerst Mehrton 50-400 Hz unter Stoergeraeusch waehlen.')
            self._lab = bool(on)
            self._revision += 1
            return self.lab()

    def coefficient(self, freq, re, im):
        with self._lock:
            if not self._lab:raise ValueError('Labor-Modus ist nicht aktiv.')
            if int(freq) not in self._coefficients:raise ValueError('Unbekannte Frequenz')
            if not math.isfinite(re) or not math.isfinite(im):raise ValueError('Koeffizienten muessen endlich sein')
            if math.hypot(re,im) > MAX_COEFF+1e-9:raise ValueError('Sicherheitsgrenze 1.5 ueberschritten')
            self._coefficients[int(freq)] = (float(re),float(im))
            self._revision += 1
            return self.lab()

    def set_coefficients(self, coefficients):
        with self._lock:
            if not self._lab:raise ValueError('Labor-Modus ist nicht aktiv.')
            updated = dict(self._coefficients)
            for key, vals in coefficients.items():
                k=int(key); r=float(vals['inphase']); q=float(vals['quadrature'])
                if k not in updated or not math.isfinite(r) or not math.isfinite(q) or math.hypot(r,q)>MAX_COEFF+1e-9:
                    raise ValueError('Ungueltige Phasorkoeffizienten')
                updated[k]=(r,q)
            self._coefficients = updated
            self._revision += 1
            return self.lab()

    def _run(self):
        # Use the same ALSA pipe, buffers, and controls as v0.5; only DSP differs.
        import subprocess, time
        from dsp_core import DEVICE
        proc=None
        try:
            base=['aplay','-q','-D',DEVICE,'-t','raw','-f','S16_LE','-r',str(RATE),'-c','2']
            for cmd in ([*base,'-B','80000','-F','20000'],base):
                proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
                time.sleep(.04)
                if proc.poll() is None:break
                if cmd is base:raise RuntimeError(proc.stderr.read().decode(errors='replace')[:300])
            with self._lock:self._process=proc
            dsp=DSP6(seed=2026)
            while proc.poll() is None:
                with self._lock:
                    s=dict(self._settings)
                    s['_lab']=self._lab
                    s['_coefficients']=dict(self._coefficients)
                proc.stdin.write(dsp.block(s,stopping=self._stop.is_set()))
                if self._stop.is_set() and dsp.run_fade==0:break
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

engine=AudioEngine6()
