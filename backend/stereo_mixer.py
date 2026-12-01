"""Single-owner ALSA-stream overlay for existing DSP.block PCM bytes.

Music, pink noise, test tone and mic-referenced tonal synthesis are mixed into
THE SAME streaming callback, never played by a competing aplay process.
No disk I/O or API calls occur on the PCM processing thread.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import random
import struct
import threading
import time

RATE_FALLBACK = 44100


def output_for_tone(amp, mic_gain, max_output, strength):
    return min(float(max_output), max(0.,float(amp)*float(mic_gain))) * max(0., min(1.,strength/100.))


class RenderCache:
    def __init__(self, config_path):
        self.path = Path(config_path)
        self.snapshot = {}
        self.mic = {}
        self.pcm = b''
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True, name='aura-v12-render-loader')
        self._thread.start()

    def _watch(self):
        last_cfg = None
        last_pcm = None
        while not self._stop.wait(.13):
            try:
                st = self.path.stat()
                ver = (st.st_mtime_ns, st.st_size)
                if ver != last_cfg:
                    data = json.loads(self.path.read_text(encoding='utf-8'))
                    pcm_path = data.get('pcm_path') if data.get('sound') == 'mp3' else None
                    if pcm_path != last_pcm:
                        # Restrict read to 40 MB; decoded PCM is trusted by backend.
                        self.pcm = Path(pcm_path).read_bytes()[:40*1024*1024] if pcm_path else b''
                        last_pcm = pcm_path
                    self.snapshot = data
                    last_cfg = ver
                mic_path = self.snapshot.get('mic_path')
                if mic_path and self.snapshot.get('mic_enabled'):
                    self.mic = json.loads(Path(mic_path).read_text(encoding='utf-8'))
                else:
                    self.mic = {}
            except (OSError, ValueError, TypeError):
                # Keep the previously validated snapshot through an atomic rename.
                continue


class Overlay:
    def __init__(self, config_path, rate=RATE_FALLBACK):
        self.config = RenderCache(config_path)
        self.rate = rate
        self.sample_index = 0
        self.rng = random.Random(2027)
        self.pink_rows = [0.] * 16
        self.pink_counter = 0
        self.brown_state = 0.0
        self.green_low = 0.0
        self.green_high = 0.0
        self.level = 0.
        self.last_kind = None
        self.oscillators = []

    def _pink(self):
        # Voss-McCartney 1/f approximation; amplitude subsequently limited.
        self.pink_counter += 1
        changed = (self.pink_counter & -self.pink_counter).bit_length()-1
        if changed < len(self.pink_rows):
            self.pink_rows[changed] = self.rng.uniform(-1,1)
        return (sum(self.pink_rows)+self.rng.uniform(-1,1)) / (len(self.pink_rows)+1)

    def mix(self, pcm, settings, swap_from=None, swap_to=None):
        if not pcm or len(pcm)%4:
            return pcm
        snapshot = self.config.snapshot
        mic = self.config.mic
        sound = snapshot.get('sound','off')
        mic_active = bool(snapshot.get('mic_enabled')) and settings.get('smart_reference', True)
        mic_fresh = mic_active and mic.get('available') and time.monotonic() - mic.get('timestamp_monotonic',0) < .5
        enabled = (sound != 'off') or mic_fresh
        if not enabled and self.level <= 1e-6:
            self.sample_index += len(pcm)//4
            return pcm  # BIT-EXACT when overlay off.
        # Match the legacy per-sample left/right crossfade on channel swaps.
        requested_swap = float(bool(settings.get('swap_channels',False)))
        swap_from = requested_swap if swap_from is None else min(1., max(0.,float(swap_from)))
        swap_to = requested_swap if swap_to is None else min(1., max(0.,float(swap_to)))
        strength = float(settings.get('strength',70))
        count = len(pcm)//4
        words = list(struct.unpack('<'+'h'*(count*2),pcm))
        # Masking noise has an independent volume from the anti-noise Intensity dial.
        # Constrain all generated noise to the existing 0.5 FS maximum.
        volume = min(.5, max(0., float(snapshot.get('volume',0))/100 * .5))
        frequency = max(40., min(1000., float(snapshot.get('tone_hz',100))))
        pos = self.sample_index
        mp3 = self.config.pcm
        mp3_len = len(mp3)//2
        # Output timestamp has a constant ALSA queue delay that must be calibrated.
        reference_time = time.monotonic()
        peaks = mic.get('peaks',[]) if mic_fresh else []
        peaks = [p for p in peaks[:3] if p.get('confidence',0) >= snapshot.get('mic_minimum_confidence',.55)
                 and 50 <= p.get('hz',0) <= 400]
        phase_shift = math.radians(float(snapshot.get('mic_phase_deg',180)))
        mic_gain = float(snapshot.get('mic_gain',12))
        mic_cap = min(.6,float(snapshot.get('mic_max_output',.18)))
        # A low-bandwidth digital PLL preserves phase continuity across audio
        # blocks. Directly using monotonic time per sample would inject process
        # scheduler jitter as severe phase modulation at 100 Hz.
        active_oscillators = []
        for peak in peaks:
            f = float(peak['hz'])
            old = next((o for o in self.oscillators if abs(o['hz']-f) < 8),None)
            predicted_phase = peak['phase_rad'] + 2*math.pi*f*(reference_time-mic['timestamp_monotonic']) + phase_shift - 2*math.pi*f*float(snapshot.get('mic_offset_ms',0))/1000
            if old is None:
                old = {'hz':f,'phase':predicted_phase,'amp':0.}
            else:
                error = math.atan2(math.sin(predicted_phase-old['phase']),math.cos(predicted_phase-old['phase']))
                # Limit correction to prevent clicks and runaway capture feedback.
                old['phase'] += max(-.07,min(.07,error*.15))
                old['hz'] += max(-.05,min(.05,(f-old['hz'])*.1))
            target_amp = output_for_tone(peak['amplitude'],mic_gain,mic_cap,strength)
            old['amp'] += (target_amp-old['amp'])*.06
            active_oscillators.append(old)
        self.oscillators = active_oscillators
        for i in range(count):
            active_target = 1. if enabled else 0.
            # 80 ms fade to prevent abrupt starts/stops of the additional stream.
            self.level += (active_target-self.level)*min(1.,1/(.08*self.rate))
            t = (pos+i)/self.rate
            bg = 0.
            if sound == 'tone':
                bg = math.sin(2*math.pi*frequency*t)*volume
            elif sound == 'pink':
                bg = self._pink()*volume
            elif sound == 'white':
                bg = self.rng.uniform(-1., 1.) * volume * .45
            elif sound == 'brown':
                # Stable damped random walk: low-frequency weighted, soft-limited.
                self.brown_state = .997*self.brown_state + .042*self.rng.uniform(-1.,1.)
                bg = max(-1.,min(1.,self.brown_state))*volume*.60
            elif sound == 'green':
                # Simple approx. 450–2200 Hz band, not a calibrated filter spec.
                white=self.rng.uniform(-1.,1.)
                high_a=min(1.,2*math.pi*2200/self.rate)
                low_a=min(1.,2*math.pi*450/self.rate)
                self.green_high+=high_a*(white-self.green_high)
                self.green_low+=low_a*(white-self.green_low)
                bg=max(-1.,min(1.,(self.green_high-self.green_low)*1.4))*volume
            elif sound == 'mp3' and mp3_len:
                sample = struct.unpack_from('<h',mp3,2*((pos+i)%mp3_len))[0]
                bg = sample/32768.0*volume
            reference = 0.
            for osc in self.oscillators:
                reference += osc['amp'] * math.cos(osc['phase'])
                osc['phase'] = (osc['phase']+2*math.pi*osc['hz']/self.rate)%(2*math.pi)
            # Optional masking and Smart reference belong to the AuraBubble
            # speaker only; the disturbance samples from DSP are untouched.
            addition = (bg + max(-mic_cap, min(mic_cap, reference))) * self.level
            blend = swap_from + (swap_to-swap_from)*((i+1)/count)
            left_add = addition * (1.-blend)
            right_add = addition * blend
            for channel, addition in ((0, left_add), (1, right_add)):
                if abs(addition) < 1e-12:
                    continue
                old = words[2*i + channel]/32768.0
                new = max(-.92,min(.92,old + addition))
                words[2*i + channel] = int(round(new*32767.))
        self.sample_index += count
        return struct.pack('<'+'h'*(count*2),*words)


def install_dsp_hook(DSP, config_path, rate):
    """Patch only DSP.block; preserve legacy audio by default, reentrant safe."""
    if getattr(DSP, '_aura_v12_hook', False):
        return
    original = DSP.block
    original_init = DSP.__init__
    def extended_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        # Preload background resources on object construction, before PCM callbacks.
        self._aura_v12_overlay = Overlay(config_path,rate)
    DSP.__init__ = extended_init
    def extended(self, settings, *args, **kwargs):
        # The production FastDSP.block(s, stopping=False) passes stopping both
        # positionally and by keyword. Preserve the exact call signature for
        # normal, lab, and shutdown paths.
        previous_swap = getattr(self, 'swap_blend',float(bool(settings.get('swap_channels',False))))
        pcm = original(self, settings, *args, **kwargs)
        current_swap = getattr(self, 'swap_blend',previous_swap)
        stopping = kwargs.get('stopping', args[0] if args else False)
        if stopping:
            # Legacy fade-to-stop owns shutdown; never inject extra sound here.
            return pcm
        overlay = getattr(self, '_aura_v12_overlay', None)
        if overlay is None:
            overlay = Overlay(config_path, rate)
            self._aura_v12_overlay = overlay
        return overlay.mix(pcm, settings, swap_from=previous_swap, swap_to=current_swap)
    DSP.block = extended
    DSP._aura_v12_hook = True
