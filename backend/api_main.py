"""AuraBubble composition root and guarded audio coordination.

The direct reference, optional soundscape and Smart capture remain independent.
"""
from __future__ import annotations
import os,threading,time
from pathlib import Path
import api_hardware as prev
from device_state import DeviceState, StableNoiseGate, ACK
from gpio_panel import GPIOPanelController
from battery_monitor import battery_status
from custom_profile import CustomSettings
from noise_modes import ModeNoiseSettings, MODE_CHOICES, MODE_PROFILE
from smart_profile import SmartSettings
from output_routing import OutputRouting
from runtime_store import RuntimeSettings, ContactSettings, atomic_json
from device_power import DeviceMaintenance

app=prev.app
app.version='1.0.0'
engine=prev.prior.engine
store=prev.prior.store
device_state=DeviceState(Path(__file__).resolve().parent/'data'/'device_state.json')
custom_settings=CustomSettings(Path(__file__).resolve().parent/'data'/'custom.json')
smart_settings=SmartSettings(Path(__file__).resolve().parent/'data'/'smart.json')
if smart_settings.snapshot()['capture_device'] == 'default':
    smart_settings.patch({'capture_device': 'auto'})
output_routing=OutputRouting(Path(__file__).resolve().parent/'data'/'routing.json',
                             initial_swap=bool(engine.config().get('swap_channels',False)))
runtime_path=Path(__file__).resolve().parent/'data'/'runtime.json'
runtime_settings=RuntimeSettings(runtime_path)
if not runtime_path.exists():
 # First upgrade: preserve the last mode, but deliberately require the user to
 # set intensity once after upgrading. A stale v0.15.5 intensity may be unsafe.
 old_mode=device_state.snapshot().get('mode')
 runtime_settings.patch({'mode':old_mode if old_mode in RuntimeSettings.VALID_MODES else 'custom',
                         'intensity':0})
contact_settings=ContactSettings(Path(__file__).resolve().parent/'data'/'contacts.json')
device_maintenance=DeviceMaintenance()
engine.configure(swap_channels=output_routing.snapshot()['swap_channels'])

# One capture owner serves both level diagnostics and Smart synthesis.
from disturbance import DisturbanceSettings, LedSettings, LABELS

data_dir = Path(__file__).resolve().parent / 'data'
disturbance = DisturbanceSettings(data_dir / 'disturbance.json')
led_settings = LedSettings(data_dir / 'leds.json')
# Earlier releases used this file for physical disturbance selection. A new
# filename prevents interpreting those selections as consent to masking noise.
soundscape_path = data_dir / 'soundscapes.json'
mode_noises = ModeNoiseSettings(soundscape_path)
if not soundscape_path.exists():
    # The former sound fields were used as disturbance choices, and OFF also
    # stored volume=0. Start the corrected masking subsystem silently but with
    # usable volume presets; preserve unrelated hardware and DSP settings.
    for mode in MODE_CHOICES:
        level = store.admin()['modes'][mode]['volume']
        store.mode_patch(mode, {'sound': 'off', 'volume': (level or 12) if mode != 'smart' else 0})
    if custom_settings.snapshot()['volume'] == 0:
        custom_settings.patch({'volume': 12})
    atomic_json(soundscape_path, mode_noises.snapshot())
mode_noises.configure_custom(custom_settings.snapshot()['sound'])
ambient = prev.prior.monitor

class Coordinator:
    """Coordinate three independent signals and the physical amplifier guard."""
    def __init__(self, engine, store, state, ambient):
        self.engine, self.store, self.state, self.ambient = engine, store, state, ambient
        self.lock = threading.RLock()
        self.amplifier = None
        self._restore_pending = True
        self._restoring = False
        self.sleep_started = None
        self.last_sleep_volume = None
        self.sleep_base_volume = 6
        self.gate = StableNoiseGate()
        self.last_trigger = None
        self.auto_until = 0.0
        self.cooldown_until = 0.0

    def assert_amplifier(self):
        if prev.GPIO_ENABLED and self.amplifier is not True:
            raise ValueError('Amplifier switch is off or has not been verified.')

    def sync_output(self):
        """Apply desired settings, never starting output with an unverified switch."""
        d = self.state.snapshot()
        source = disturbance.snapshot()
        allowed = not prev.GPIO_ENABLED or self.amplifier is True
        mic = d['mode'] == 'smart' and d['microphone_anc_enabled'] and allowed
        armed = d['mode'] == 'smart' and d['automatic_anc_enabled']
        playing = allowed and source['enabled'] and source['volume'] > 0
        masking = allowed and mode_noises.snapshot().get(d['mode'], 'off') != 'off'
        strength = d['intensity'] if allowed else 0
        # While Smart is armed but waiting, mute the local anti-speaker so that
        # its own playback cannot trigger the automatic microphone experiment.
        direct = playing and strength > 0 and not mic and not armed
        self.engine.configure(preset=source['preset'], volume=source['volume'] if playing else 0,
                              strength=strength, anc_enabled=direct, smart_reference=mic and strength > 0,
                              swap_channels=output_routing.snapshot()['swap_channels'])
        running = playing or masking or (mic and strength > 0)
        if running:
            self.engine.start()
        else:
            self.engine.stop()
        self.state.set(audio_on=running, test_on=playing)
        return self.engine.status()

    def set_amplifier(self, active, previous=None):
        with self.lock:
            self.amplifier = active
            if not active:
                self._restore_pending = True
                self._deactivate_mic()
                self.state.set(intensity=0, automatic_anc_enabled=False)
                self.sleep_started = None
                self.sync_output()
            elif self._restore_pending:
                self._restore_pending = False
                try:
                    self.restore_requested()
                except Exception as exc:
                    self.engine.configure(volume=0, anc_enabled=False, strength=0)
                    self.engine.stop()
                    self.state.set(audio_on=False, test_on=False, intensity=0)
                    self._restore_pending = True
                    self.last_trigger = f'Restore failed: {exc}'[:140]

    def restore_requested(self):
        self.assert_amplifier()
        saved = runtime_settings.snapshot()
        self._restoring = True
        try:
            self.state.set(intensity=saved['intensity'])
            self.apply_mode(saved['mode'])
        finally:
            self._restoring = False

    def set_intensity(self, value):
        if type(value) is not int or not 0 <= value <= 100:
            raise ValueError('Intensity must be between 0 and 100.')
        with self.lock:
            if value > 0:
                self.assert_amplifier()
            self.state.set(intensity=value)
            if not self._restoring:
                runtime_settings.patch({'intensity': value})
            self.sync_output()
            return value

    def intensity_step(self, delta):
        return self.set_intensity(max(0, min(100, self.state.snapshot()['intensity'] + delta)))

    def toggle_anti_intensity(self):
        return self.set_intensity(0 if self.state.snapshot()['intensity'] else 100)

    def set_audio(self, on):
        # Compatibility endpoint: changes ANC only, not the disturbance source.
        return self.set_intensity(100 if on else 0)

    def change_disturbance(self, patch):
        with self.lock:
            if patch.get('enabled') is True:
                self.assert_amplifier()
            saved = disturbance.patch(patch)
            self.sync_output()
            return saved

    def adjust_disturbance_volume(self, delta):
        with self.lock:
            value = max(0, min(100, disturbance.snapshot()['volume'] + delta))
            if value == disturbance.snapshot()['volume']:
                return value
            return self.change_disturbance({'volume': value})['volume']

    def cycle_test_source(self):
        with self.lock:
            self.assert_amplifier()
            result = disturbance.cycle()
            self.sync_output()
            return result

    def cycle_source(self):
        return self.cycle_test_source()

    def test_off(self):
        return self.change_disturbance({'enabled': False})

    def toggle_test(self):
        return self.change_disturbance({'enabled': not disturbance.snapshot()['enabled']})

    def source(self, name):
        return self.change_disturbance({'preset': name})['preset']

    def _deactivate_mic(self):
        self.engine.configure(smart_reference=False)
        self.store.mic_patch({'enabled': False})
        self.state.set(microphone_anc_enabled=False)
        self.auto_until = 0.0

    def configure_microphone(self):
        smart = smart_settings.snapshot()
        self.store.mic_patch({'device': smart['capture_device'], 'channel': smart['channel'],
                              'phase_deg': smart['phase_deg'], 'gain': smart['gain'],
                              'max_output': smart['max_output'], 'offset_ms': smart['offset_ms']})
        self.ambient.configure()

    def microphone_anc(self, on):
        with self.lock:
            if on:
                self.assert_amplifier()
                if self.state.snapshot()['mode'] != 'smart':
                    raise ValueError('Select Smart mode first.')
                if not self.ambient.status().get('available'):
                    raise ValueError('Internal microphone unavailable. Check admin diagnostics.')
                self.engine.configure(anc_enabled=False)
                self.store.mic_patch({'enabled': True})
                self.state.set(microphone_anc_enabled=True)
                if self.state.snapshot()['intensity'] == 0:
                    self.state.set(intensity=25)
                    runtime_settings.patch({'intensity': 25})
            else:
                self._deactivate_mic()
            runtime_settings.patch({'smart_microphone_requested': bool(on)})
            self.sync_output()
            return self.state.snapshot()

    def apply_mode(self, mode):
        if mode not in MODE_CHOICES:
            raise ValueError('Unknown mode.')
        with self.lock:
            self._deactivate_mic()
            self.gate = StableNoiseGate()
            self.sleep_started = None
            self.state.set(mode=mode, automatic_anc_enabled=False,
                           privacy_mode_enabled=mode == 'privacy',
                           spl_threshold_db=smart_settings.snapshot()['threshold_db'])
            self._apply_noise(mode, mode_noises.snapshot()[mode], sync=False)
            if mode == 'custom':
                self.apply_custom_settings()
            if not self._restoring:
                runtime_settings.patch({'mode': mode, 'smart_microphone_requested': False})
            self.sync_output()
            return self.state.snapshot()

    def _apply_noise(self, mode, sound, sync=True):
        profile = MODE_PROFILE[mode]
        level = custom_settings.snapshot()['volume'] if mode == 'custom' else self.store.admin()['modes'][profile]['volume'] if mode != 'smart' else 0
        self.store.mode_patch(profile, {'sound': sound, 'volume': level})
        if mode == self.state.snapshot()['mode']:
            self.store.select(profile)
            if sync:
                self.sync_output()

    def select_mode_noise(self, mode, sound):
        with self.lock:
            if mode != self.state.snapshot()['mode'] or mode not in MODE_CHOICES:
                raise ValueError('Select the mode first.')
            if sound not in [item['key'] for item in mode_noises.public(mode)['options']]:
                raise ValueError('Sound not offered for that mode.')
            if sound != 'off':
                self.assert_amplifier()
            mode_noises.select(mode, sound)
            self._apply_noise(mode, sound)
            return mode_noises.public(mode)

    def apply_custom_settings(self):
        c = custom_settings.snapshot()
        if self.state.snapshot()['mode'] == 'custom':
            self.store.mode_patch('custom', {'tone_hz': c['tone_hz'], 'volume': c['volume']})
        # Direct reference tuning is shared; a user mode never changes source.
        self.engine.configure(offset_ms=c['offset_ms'], anc_level_db=c['anc_level_db'],
                              anc_phase_deg=c['anc_phase_deg'], filter_hz=c['filter_hz'])
        return c

    def status(self):
        d = self.state.snapshot()
        source = disturbance.snapshot()
        audio_status = self.engine.status()
        return {'version': '1.0.0', 'device': 'AuraBubble Mock-up', **d,
                'amplifier_on': self.amplifier if prev.GPIO_ENABLED else None,
                'microphone': self.ambient.status(), 'source': source['preset'],
                'disturbance': {**source, 'active': bool(d['test_on'] and audio_status['running'] and audio_status.get('ready', True)), 'label': LABELS[source['preset']]},
                'audio': audio_status, 'gpio': prev.gpio.status(),
                'measured_reduction_db': None, 'automatic_status': self.last_trigger or 'Inactive',
                'ack_versions': ACK, 'battery': battery_status(),
                'noise': mode_noises.public(d['mode'] if d['mode'] in MODE_CHOICES else 'custom'),
                'output_routing': output_routing.snapshot(), 'contact_polarity': contact_settings.snapshot(),
                'saved_runtime': runtime_settings.snapshot(), 'disturbance_level': source['volume'],
                'smart': {**smart_settings.snapshot(), 'calibrated': d['spl_offset_db'] is not None}}

    def tick(self):
        with self.lock:
            d = self.state.snapshot()
            if d['mode'] == 'sleep' and self.sleep_started is not None:
                fraction = min(1.0, (time.monotonic() - self.sleep_started) / (d['sleep_fade_minutes'] * 60))
                level = max(0, round(self.sleep_base_volume * (1 - fraction)))
                if level != self.last_sleep_volume:
                    self.store.set_render_volume(level)
                    self.last_sleep_volume = level
                if fraction >= 1.0:
                    mode_noises.select('sleep', 'off')
                    self._apply_noise('sleep', 'off')
                    self.sleep_started = None
            now = time.monotonic()
            if d['microphone_anc_enabled'] and not self.ambient.status().get('available'):
                self.microphone_anc(False)
                self.last_trigger = 'Microphone unavailable'
                return
            if self.auto_until and now >= self.auto_until:
                self.microphone_anc(False)
                self.gate = StableNoiseGate()
                self.cooldown_until = now + 12
                self.last_trigger = 'Cooldown'
                return
            if self.auto_until:
                return
            if not d['automatic_anc_enabled'] or d['mode'] != 'smart' or self.amplifier is not True:
                self.last_trigger = 'Not armed'
                return
            if d['spl_offset_db'] is None:
                self.last_trigger = 'Calibration needed'
                return
            mic = self.ambient.status()
            if not mic.get('available'):
                self.last_trigger = mic.get('reason', 'Microphone unavailable')
                return
            peaks = mic.get('peaks') or []
            stable = bool(peaks and peaks[0].get('confidence', 0) >= .65)
            # The separate disturbance speaker is the intended reference. Only
            # playback from AuraBubble itself is a feedback risk while arming.
            own_sound = d['microphone_anc_enabled'] or self.engine.config()['anc_enabled']
            hit = self.gate.update(now, mic['rms_dbfs'] + d['spl_offset_db'], stable, own_sound,
                                   calibrated=True, threshold=d['spl_threshold_db'])
            if hit and now >= self.cooldown_until:
                self.microphone_anc(True)
                self.auto_until = now + 3
                self.last_trigger = 'Experimental anti-tone (3 s safety window)'
            else:
                self.last_trigger = 'Listening'

controller=Coordinator(engine,store,device_state,ambient)
prev.prior.coordinator = controller
prev.prior.legacy.coordinator = controller
store.mic_patch({'enabled': False})
controller.apply_custom_settings()
# Guarded boot: show persisted mode, but no playback until GPIO confirms ON.
engine.configure(volume=0,anc_enabled=False,strength=0)
engine.stop()
device_state.set(mode=runtime_settings.snapshot()['mode'],intensity=0,audio_on=False,
            test_on=False,automatic_anc_enabled=False,microphone_anc_enabled=False)
prev.gpio=GPIOPanelController(engine,store,controller,contact_settings=contact_settings, led_settings=led_settings,
                            enabled=prev.GPIO_ENABLED,
                            python=os.getenv('AURA_GPIO_PYTHON','/usr/bin/python3'))

_stop=threading.Event()
_thread=None

def auto_loop():
 while not _stop.wait(.4):
  try:controller.tick()
  except Exception as exc:controller.last_trigger=f'Paused: {exc}'[:140]

@app.on_event('startup')
def v15_startup():
 global _thread
 # Apply the saved internal microphone device before starting monitoring.
 controller.configure_microphone()
 if _thread is None or not _thread.is_alive():
  _stop.clear()
  _thread=threading.Thread(target=auto_loop,daemon=True,name='aura-v14-auto')
  _thread.start()

@app.on_event('shutdown')
def v15_shutdown():
 _stop.set()
 ambient.stop()
 engine.stop()

# Register device endpoints after constructing and guarding the audio runtime.
from api_routes import register_routes

register_routes(
    app=app,
    controller=controller,
    device_state=device_state,
    prev=prev,
    engine=engine,
    custom_settings=custom_settings,
    mode_noises=mode_noises,
    smart_settings=smart_settings,
    runtime_settings=runtime_settings,
    contact_settings=contact_settings,
    output_routing=output_routing,
    device_maintenance=device_maintenance,
    disturbance=disturbance,
    led_settings=led_settings,
)
