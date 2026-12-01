# Validation and acceptance checklist

## Automated checks completed on the source tree

| Check | Outcome |
|---|---|
| Python module compilation | Passed |
| Backend module import chain | Passed in an environment with GPIO disabled |
| HTTP `/api/v14/health` and `/api/v14/status` smoke tests | HTTP 200 |
| Mode choices and saved noise selections | Passed |
| Persistent Custom/Smart, normal state and optocoupler polarity | Passed |
| GPIO17/27/22/23 event logic | Passed with simulated events |
| Direct reference inversion, global disturbance / masking isolation, Smart reference and swap | Passed |
| React/JSX parsing | Passed with TypeScript parser |
| CSS | Existing styles retained; new rule reviewed |

A total of **44 Python regression tests** passed. The suite does not prove
behavior under real ALSA/I²S timing, hardware power failures or real acoustics.

## Required real-device checks before handover

- [ ] Full `npm run build` on the Raspberry Pi with its installed dependencies.
- [ ] Amp OFF forces the power screen, amp ON returns to the normal screen.
- [ ] Contact inversion changes only the GPIO24 amplifier interpretation.
- [ ] Short GPIO17 press toggles 0 ↔ 100 and a hold ramps at ~10%/second.
- [ ] GPIO22 (+) and GPIO27 (−) change only disturbance level and GPIO23 cycles/turns it off.
- [ ] Holding a volume button for approximately 3 seconds spans the entire range; release stops the ramp.
- [ ] Direct ANC calibration is saved, survives restart, and affects all direct-reference modes.
- [ ] Stereo swap never emits disturbance through the anti-signal channel.
- [ ] GPIO LEDs show press feedback; ANC/disturbance LEDs follow their states; brightness and polarity persist.
- [ ] Switching modes never changes the global disturbance source or volume.
- [ ] Pink/Brown/Green/White remain silent until selected; they never reach the disturbance speaker.
- [ ] Admin I²S diagnostics show a real changing left-channel signal with SEL grounded.
- [ ] Battery percentage and icon agree with a physically verified UPS reading.
- [ ] System/Light/Dark appearance and admin background match the browser setting.
- [ ] Mode buttons wrap long labels at Redmi Note 11S screen width.
- [ ] Modes/More never scroll horizontally, including while a keyboard is open.
- [ ] Home, Modes and More open independently on at least two phones while
      device state values match.
- [ ] The Smart threshold changes in 1-dB increments and holding repeats after
      ~0.5 seconds, stopping immediately on release.
- [ ] Custom settings are saved; after power loss, ordinary operation restores
      only once the amplifier status is safely confirmed.
- [ ] Sleep/Pomodoro timers and experimental microphone playback do **not**
      silently resume after an unexpected power loss.
- [ ] Trusted HTTPS works in Chrome; the phone grants microphone access.
- [ ] Actual acoustic cancellation is characterized with suitable microphones,
      stable geometry and measured sound-pressure comparisons.

**Build limitation:** The installed Vite/npm dependencies were not available in
the creation environment. JSX parsing and unresolved-name checks do not replace a
production build. The deploy script performs `npm run build` before activating
the new service and aborts if the build fails.
