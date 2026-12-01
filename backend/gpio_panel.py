""" hardware controls: ANC standby, disturbance volume and source cycle."""
from __future__ import annotations
from pathlib import Path
import json, threading
from gpio_base import GPIOController, PINOUT

RAMP_RATE_PERCENT_PER_SECOND = 10.0
VOLUME_RAMP_RATE = 42.0
VOLUME_HOLD_SECONDS = 0.50


class GPIOPanelController(GPIOController):
    def __init__(self, engine, store, controller, contact_settings=None, led_settings=None, **kwargs):
        super().__init__(engine, store,
                         worker_path=Path(__file__).with_name('gpio_worker.py'),
                         **kwargs)
        self.coordinator = controller
        self.contact_settings = contact_settings
        self.led_settings = led_settings
        self._last_gpio_high = None
        self._flash = {}
        self._opto_active = None
        self._standby_ramp = None
        self._volume_ramp = {}

    def _apply_ramp(self, event):
        with self._lock:
            ramp = self._standby_ramp
        if not ramp or ramp['gesture'] != event.get('gesture'):
            return
        seconds = event.get('seconds')
        if type(seconds) not in (float, int) or not 0 <= seconds <= 30:
            return
        target = max(0, min(100, round(ramp['start'] + ramp['direction'] *
                                       RAMP_RATE_PERCENT_PER_SECOND * seconds)))
        if target != self.coordinator.state.snapshot()['intensity']:
            self.coordinator.set_intensity(target)

    def _handle_volume(self, name, action, event):
        """Use elapsed time, not the number of worker messages, for volume."""
        direction = 1 if name == 'up' else -1
        if action == 'press':
            value = self.coordinator.adjust_disturbance_volume(5 * direction)
            if value in (0, 100):
                self._flash[name] = 2
        elif action == 'hold_start':
            self._volume_ramp[name] = {'gesture': event.get('gesture'), 'applied': 0}
        elif action == 'hold_tick':
            ramp = self._volume_ramp.get(name)
            seconds = event.get('seconds')
            if (not ramp or ramp['gesture'] != event.get('gesture') or
                    type(seconds) not in (int, float) or not 0 <= seconds <= 86400):
                return
            target = min(100, round(max(0, seconds - VOLUME_HOLD_SECONDS) * VOLUME_RAMP_RATE))
            delta = target - ramp['applied']
            if delta > 0:
                self.coordinator.adjust_disturbance_volume(direction * delta)
                ramp['applied'] = target
        elif action == 'hold_end':
            ramp = self._volume_ramp.get(name)
            if ramp and ramp['gesture'] == event.get('gesture'):
                self._volume_ramp.pop(name, None)

    def handle(self, event):
        kind = event.get('type')
        if kind in ('ready', 'error'):
            result = super().handle(event)
            if kind == 'error':
                self.coordinator.set_amplifier(False)
            return result
        if kind == 'opto':
            raw_high=event.get('gpio_high')
            if type(raw_high) is bool:
                self._last_gpio_high=raw_high
                active=self.contact_settings.decode_high(raw_high) if self.contact_settings else raw_high
            else:
                # Legacy worker events have logical state only. Contact polarity
                # is configurable only when the raw GPIO level is available.
                active=event.get('active')
            if type(active) is not bool:
                return
            with self._lock:
                previous=self._opto_active
                self._opto_active=active
                if not active:self._standby_ramp=None
            if active != previous or previous is None or (active and getattr(self.coordinator,'_restore_pending',False)):
                self.coordinator.set_amplifier(active, previous)
            return
        if kind != 'button':
            return
        name = event.get('name')
        action = event.get('action')
        if name not in PINOUT['buttons'] or action not in ('press', 'hold', 'hold_start', 'hold_tick', 'hold_end'):
            return
        with self._lock:
            if action != 'hold_tick':
                self._last_button = name
                self._last_action = action
                self._last_action_error = None
        try:
            if name == 'standby':
                if action == 'press':
                    with self._lock:
                        self._standby_ramp = None
                    self.coordinator.toggle_anti_intensity()
                elif action == 'hold_start':
                    starting = int(self.coordinator.state.snapshot()['intensity'])
                    if starting == 0:
                        self.coordinator.assert_amplifier()
                    with self._lock:
                        self._standby_ramp = {
                            'gesture': event.get('gesture'),
                            'start': starting,
                            'direction': 1 if starting == 0 else -1,
                        }
                elif action == 'hold_tick':
                    self._apply_ramp(event)
                elif action == 'hold_end':
                    with self._lock:
                        self._standby_ramp = None
            elif name in ('up', 'down'):
                self._handle_volume(name, action, event)
            elif name == 'noise':
                if action == 'press':
                    self.coordinator.cycle_test_source()
                    self._flash['noise'] = 1
                elif action == 'hold':
                    self.coordinator.test_off()
                    self._flash['noise'] = 2
        except Exception as exc:
            with self._lock:
                self._last_action_error = str(exc)[:240]
                if name == 'standby':
                    self._standby_ramp = None

    def _read_loop(self):
        try:
            super()._read_loop()
        finally:
            # A lost hardware reader is not evidence that the amplifier is on.
            self.coordinator.set_amplifier(False)

    def led_snapshot(self):
        data = self.coordinator.state.snapshot()
        with self._lock:
            on = self._opto_active
        brightness = self.led_settings.snapshot()['brightness'] / 100 if self.led_settings else .8
        return {'standby': brightness if on and data['intensity'] > 0 else 0.0,
                'up': 0.0, 'down': 0.0,
                'noise': brightness if on and data['test_on'] else 0.0}

    def _led_loop(self):
        while self._alive:
            try:
                if self._proc and self._proc.poll() is not None:
                    break
                if self._ready:
                    with self._lock:
                        flashes, self._flash = self._flash, {}
                    settings = self.led_settings.snapshot() if self.led_settings else {
                        'brightness': 80, 'active_high': True}
                    packet = json.dumps({
                        'leds': self.led_snapshot(),
                        'flash': flashes,
                        'brightness': settings['brightness'] / 100,
                        'active_high': settings['active_high'],
                    }, separators=(',', ':')) + '\n'
                    self._proc.stdin.write(packet)
                    self._proc.stdin.flush()
            except (OSError, BrokenPipeError, ValueError) as exc:
                with self._lock:
                    self._error = str(exc)
                break
            threading.Event().wait(.15)

    def status(self):
        result = super().status()
        result['shutdown_on_switch_off'] = False
        result['button_volume_controls'] = 'GPIO22 louder / GPIO27 quieter: tap 5 pp; hold 0.5 s then 42 pp/s'
        result['button_gpio_bcm'] = {'standby':17,'up':22,'down':27,'noise':23}
        result['standby_action'] = 'Short press: 0/100; hold: +/- 10 percentage points/second'
        result['noise_hold_action'] = 'Short: next source (OFF -> ... -> OFF); hold >=2s: OFF'
        result['opto_logic'] = self.contact_settings.snapshot() if self.contact_settings else 'open=ON, closed=OFF'
        return result
