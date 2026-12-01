# Hardware wiring and operating assumptions

## GPIO reference (BCM numbering)

| GPIO | Function |
|---|---|
| 17 | Anti-noise short toggle / held intensity ramp |
| 27 | Disturbance output volume down |
| 22 | Disturbance output volume up |
| 23 | Disturbance source cycle; hold for OFF |
| 24 | Optocoupler amplifier-status input |

The optocoupler interpretation defaults to **closed contact = amplifier OFF**.
This interpretation can be inverted under Administrator → Hardware contacts.
Changing the interpretation causes the current input level to be re-evaluated.
A disconnected input is not a reliable proof that the power amplifier is ON.
GPIO is 3.3 V logic only; never apply the amplifier supply voltage directly.

## Stereo channel assignment

The default digital channel mapping is left = anti-signal and right = synthetic
disturbance. Administrator → Stereo speaker outputs swaps both mappings as a
pair. Verify the real amplifier and speaker wiring at very low volume before
trusting the visual labels.

## UPS battery

`battery_monitor.py` provides read-only support for the 52Pi UPS Plus power
management board when its expected I²C interface is detected. Battery level
cannot be inferred merely from the Pi receiving power. Verify the actual UPS
model, I²C address, data connection and reported register values before using
percentage in operational decisions.

## Audio limits

The Smart path estimates a tonal reference from the internal box microphone.
The phone microphone is not the Smart input. A real ear-position error
microphone, known acquisition/playback delay, feedback management and careful
acoustic testing would be needed to validate effective cancellation.

Automatically enabling the Smart experiment at an absolute dB SPL threshold
requires a calibrated internal microphone level offset. Raw dBFS is not the
same as sound-pressure level. The software must not treat one as the other.


## Illuminated buttons

| Button | Input BCM | LED BCM | LED header pin |
|---|---:|---:|---:|
| ANC | 17 | 5 | 29 |
| Louder | 22 | 12 | 32 |
| Quieter | 27 | 6 | 31 |
| Disturbance | 23 | 13 | 33 |

Press feedback is independent of amplifier state. Brightness defaults to 80%
PWM; polarity defaults to active-high. Use current-limiting resistors and
verify the actual LED voltage/current rating. Higher-voltage illuminated
switches require suitable external driving circuitry, never direct connection
to a 3.3 V GPIO. Verify wiring before changing polarity in Admin.

## SPH0645 I²S microphone

| Breakout | Pi BCM | Physical header pin |
|---|---|---:|
| 3V | 3.3 V supply | 1 |
| GND | Ground | 39 |
| BCLK | GPIO18 | 12 |
| LRCL / WS | GPIO19 | 35 |
| DOUT | GPIO20 | 38 |
| SEL | Ground (left channel) | 39 |

The capture uses 48 kHz, stereo S32_LE, channel 0 for SEL grounded. `auto`
selects a unique known I²S capture card from `arecord -l`; `default` is migrated
to `auto`. A specific ALSA `plughw:CARD=...,DEV=0` can be entered in Smart
microphone settings. The Admin diagnostics show the detected device, selected
channel, both channel levels and ALSA errors. No boot configuration is modified
by deployment.

If capture is unavailable, inspect:

```bash
arecord -l
cat /proc/asound/cards
grep -nE 'i2s|audio|dtoverlay' /boot/firmware/config.txt
```

Adafruit documents `dtoverlay=googlevoicehat-soundcard` and stereo S32_LE
capture at 48000 Hz for this microphone. Verify the installed overlay first;
do not add a duplicate or conflicting overlay. See the [manufacturer guide](https://learn.adafruit.com/adafruit-i2s-mems-microphone-breakout/raspberry-pi-wiring-test).
For an independent recording, mute the amplifier and stop AuraBubble before
opening the same ALSA capture device. Substitute the actual card from `arecord -l`:

```bash
sudo systemctl stop aurabubble-api
arecord -D plughw:CARD=sndrpigooglevoi,DEV=0 -c2 -r 48000 -f S32_LE -d 5 -t wav -V stereo /tmp/aura-mic.wav
sudo systemctl start aurabubble-api
```

The exact ALSA card name and physical capture are not verified on the target Pi.
Do not play recorded microphone data back at high gain. Calibrate SPL with a
known sound-level reference before arming automatic Smart.
