"""AuraBubble  GPIO owner. Debounced gestures with non-blocking volume and intensity ramps.

Use monotonic timestamps. The application/engine, never this worker, decides
intensity and permissions. No DAC, GPIO or LED action is tested on real hardware.
"""
from __future__ import annotations
import json, os, select, sys, time

BUTTONS = {'standby': 17, 'up': 22, 'down': 27, 'noise': 23}
LEDS = {'standby': 5, 'up': 12, 'down': 6, 'noise': 13}
OPTO = 24
DEBOUNCE = .035
STANDBY_HOLD = .40
VOLUME_HOLD = .50
RAMP_BUTTONS = ('standby', 'up', 'down')
NOISE_HOLD = 2.0
RAMP_REPORT_INTERVAL = .10


def amplifier_on_from_gpio_high(high):
    """Open optocoupler contact/high GPIO24 = amplifier ON."""
    return bool(high)


def emit(msg):
    print(json.dumps(msg, separators=(',', ':')), flush=True)


class ButtonGestures:
    """Pure input gesture recognizer; test without a Raspberry Pi."""
    def __init__(self, names, now=0.0):
        self.buttons = {
            name: dict(raw=False, stable=False, changed=now, pressed=None,
                       long=False, seq=0, last_tick=now)
            for name in names
        }

    def update(self, name, raw, now):
        st = self.buttons[name]
        events = []
        if raw != st['raw']:
            st['raw'] = raw
            st['changed'] = now
        if st['raw'] != st['stable'] and now - st['changed'] >= DEBOUNCE:
            st['stable'] = st['raw']
            if st['stable']:
                st['pressed'] = now
                st['long'] = False
                st['last_tick'] = now
                st['seq'] += 1
            elif st['pressed'] is not None:
                elapsed = max(0., now - st['pressed'])
                if st['long']:
                    if name in RAMP_BUTTONS:
                        events.append(dict(type='button', name=name, action='hold_tick',
                                           gesture=st['seq'], seconds=elapsed))
                        events.append(dict(type='button', name=name, action='hold_end',
                                           gesture=st['seq']))
                elif name == 'noise' and elapsed >= NOISE_HOLD:
                    events.append(dict(type='button', name=name, action='hold'))
                elif name in RAMP_BUTTONS and elapsed >= (STANDBY_HOLD if name == 'standby' else VOLUME_HOLD):
                    # The sampling period can straddle the exact boundary.
                    events.extend((dict(type='button', name=name, action='hold_start',gesture=st['seq']),
                                   dict(type='button', name=name, action='hold_tick',gesture=st['seq'],seconds=elapsed),
                                   dict(type='button', name=name, action='hold_end',gesture=st['seq'])))
                else:
                    events.append(dict(type='button', name=name, action='press'))
                st['pressed'] = None
                st['long'] = False
        if st['stable'] and st['pressed'] is not None:
            elapsed = max(0., now - st['pressed'])
            threshold = (NOISE_HOLD if name == 'noise' else
                         STANDBY_HOLD if name == 'standby' else VOLUME_HOLD)
            if name in ('noise', *RAMP_BUTTONS) and not st['long'] and elapsed >= threshold:
                st['long'] = True
                if name == 'noise':
                    events.append(dict(type='button', name=name, action='hold'))
                else:
                    events.append(dict(type='button', name=name, action='hold_start',gesture=st['seq']))
                    st['last_tick'] = now - RAMP_REPORT_INTERVAL
            if name in RAMP_BUTTONS and st['long'] and now - st['last_tick'] >= RAMP_REPORT_INTERVAL - .002:
                events.append(dict(type='button', name=name, action='hold_tick',
                                   gesture=st['seq'], seconds=elapsed))
                st['last_tick'] = now
        return events


def run():
    try:
        from gpiozero import Button, PWMLED, DigitalInputDevice
    except ImportError as exc:
        emit({'type': 'error', 'message': f'GPIO library missing: {exc}'})
        return 2
    inputs = {}; lights = {}; opto = None
    try:
        for name, pin in BUTTONS.items():
            inputs[name] = Button(pin, pull_up=True, bounce_time=None)
        for name, pin in LEDS.items():
            lights[name] = PWMLED(pin, initial_value=0.0, frequency=170)
        opto = DigitalInputDevice(OPTO, pull_up=True)
        # With the pull-up on GPIO24, a CLOSED optocoupler contact pulls LOW.
        # On this box, CLOSED means amplifier OFF; OPEN/HIGH means ON.
        on_level = 'high'  # fixed for this AuraBubble wiring: closed=OFF
        if on_level not in ('low', 'high'):
            raise ValueError('AURA_OPTO_ON_LEVEL must be low or high')
        now = time.monotonic()
        gestures = ButtonGestures(inputs, now)
        targets = {k: 0.0 for k in lights}; pulses = {}
        active_high = True
        last_packet = now
        brightness = .8
        last_opto = None; last_report = -100.; pending = b''
        emit({'type': 'ready', 'gpio_mode': 'BCM', 'buttons': BUTTONS, 'leds': LEDS,
              'opto_on_level': on_level, 'closed_contact_means': 'OFF' if on_level == 'high' else 'ON'})
        while True:
            now = time.monotonic()
            for name, button in inputs.items():
                for event in gestures.update(name, bool(button.is_pressed), now):
                    emit(event)
            # Raw voltage, not gpiozero's active-low mapping.
            high = bool(opto.pin.state)
            active = amplifier_on_from_gpio_high(high)
            if active != last_opto or now - last_report >= 3:
                last_opto = active; last_report = now
                emit({'type': 'opto', 'active': active, 'gpio_high': high})
            ready, _, _ = select.select([sys.stdin], [], [], .02)
            if ready:
                data = os.read(sys.stdin.fileno(), 4096)
                if not data:
                    break
                pending += data
                if len(pending) > 8192:
                    pending = b''
                while b'\n' in pending:
                    line, pending = pending.split(b'\n', 1)
                    try:
                        payload = json.loads(line)
                    except (UnicodeError, ValueError):
                        continue
                    if payload.get('shutdown'):
                        return 0
                    last_packet = now
                    active_high = payload.get('active_high', True) is not False
                    brightness = min(1., max(.1, float(payload.get('brightness', .8))))
                    for key, value in payload.get('leds', {}).items():
                        if key in targets and isinstance(value, (int, float)) and type(value) is not bool:
                            targets[key] = min(1., max(0., float(value)))
                    for key, count in payload.get('flash', {}).items():
                        if key in targets and type(count) is int and 1 <= count <= 3:
                            pulses[key] = (now, count)
            for name, led in lights.items():
                # Immediate button feedback is independent of optocoupler polarity.
                target = targets[name] if now - last_packet < 1.0 else 0.0
                if inputs[name].is_pressed:
                    target = max(target, brightness)
                if name in pulses:
                    begun, count = pulses[name]
                    delta = now - begun
                    if delta >= .46 * count:
                        pulses.pop(name, None)
                    elif (delta % .46) < .21:
                        target = max(target, brightness)
                # The coordinator owns amplifier polarity; never gate LEDs with
                # the worker's raw optocoupler level a second time.
                if led.active_high != active_high:
                    led.active_high = active_high
                led.value = max(0., min(1., target))
        return 0
    except Exception as exc:
        emit({'type': 'error', 'message': f'{type(exc).__name__}: {exc}'})
        return 1
    finally:
        for led in lights.values():
            try: led.off(); led.close()
            except Exception: pass
        for button in inputs.values():
            try: button.close()
            except Exception: pass
        if opto:
            try: opto.close()
            except Exception: pass

if __name__ == '__main__':
    sys.exit(run())
