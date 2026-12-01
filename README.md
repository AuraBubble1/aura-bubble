# AuraBubble — Integrated Source Project

AuraBubble is an offline-first Raspberry Pi audio device with a browser-based
control interface, an independent administrator interface, a four-button GPIO
panel, an optocoupler amplifier-status input, stereo signal routing, and a
battery-powered operating mode.

This repository is the **single, consolidated source tree** intended for code
review in Visual Studio Code. It contains no sequence of upgrade archives.

> **Prototype limitation:** Generating a digitally inverted signal is not proof
> of acoustic cancellation at the listener. The internal-microphone Smart path
> is experimental and requires physical testing and calibration before any
> claimed reduction in sound pressure.

## Directory layout

```text
AuraBubble_Clean_Source_Project/
├── backend/
│   ├── api_audio.py            # FastAPI application, audio API, UI mount
│   ├── api_main.py             # Device services, state and audio coordination
│   ├── api_routes.py           # Validated HTTP endpoints and admin controls
│   ├── api_admin_modes.py      # Admin session and advanced audio settings
│   ├── admin_gateway.py       # HTTPS admin proxy; no second audio process
│   ├── device_state.py        # Consent, timers and public device state
│   ├── runtime_store.py       # Persistent intended mode/intensity and polarity
│   ├── custom_profile.py      # Saved administrator-defined profile
│   ├── smart_profile.py       # Internal-microphone Smart parameters
│   ├── noise_modes.py         # Optional masking choices per user mode
│   ├── output_routing.py      # Global stereo channel assignment
│   ├── gpio_panel.py          # Four-button hardware behavior
│   ├── gpio_worker.py         # GPIO events from the actual Raspberry Pi
│   ├── battery_monitor.py     # Optional UPS Plus I²C status
│   ├── internal_microphone.py # ALSA microphone capture and spectral estimates
│   ├── stereo_mixer.py        # Single output-stream disturbance/anti-signal mix
│   ├── dsp_core.py             # Synthesizer and audio DSP foundation
│   ├── dsp_adaptive.py         # Low-frequency DSP used by the stream
│   └── dsp_stream.py           # Single ALSA audio-stream owner
├── frontend/
│   ├── public/                # Original complete AuraBubble wordmark variants
│   └── src/
│       ├── App.jsx            # Navigation, mode selection and device status
│       ├── admin/             # Separate administrator control screen
│       ├── components/        # Dial, buttons, typography, logo, modal
│       ├── config/            # User-visible mode and preset metadata
│       ├── hooks/             # Phone-only microphone measurement
│       ├── services/          # Same-origin API client
│       ├── foundation.css     # General layout and controls
│       ├── theme-dark.css     # Dark appearance and amplifier OFF scene
│       ├── theme-light.css    # Light appearance and wordmark treatment
│       ├── interaction.css    # Transitions and interaction feedback
│       └── responsive.css     # Overflow prevention and admin appearance
├── scripts/                   # Checked deployment and rollback
├── tests/                     # Hardware-independent regression tests
└── docs/                      # Hardware, architecture and validation
```

The internal audio engine preserves compatible low-level processing behavior
while exposing a consistent entrypoint, `backend/api_main.py`. The active
application and administrator API paths remain compatible. Unused camera,
ultrasonic presence, tracking, legacy live-calibration and music-library routes
have been deliberately removed. See [`docs/CLEANUP_AUDIT.md`](docs/CLEANUP_AUDIT.md).

## Device behavior

| Control | Short press | Hold |
|---|---|---|
| GPIO17 — Anti-noise | Toggle 0% ↔ 100% | Ramp at approximately 10 percentage points per second; stop on release |
| GPIO22 — Disturbance volume + | Increase by 5 percentage points | After 0.5 s, ramp at 42 percentage points/second |
| GPIO27 — Disturbance volume − | Decrease by 5 percentage points | After 0.5 s, ramp at 42 percentage points/second |
| GPIO23 — Disturbance selection | OFF → Highway → Train → … → OFF | Hold for 2 seconds to turn disturbance OFF |
| GPIO24 — Amplifier optocoupler | Read-only physical status | Closed contact means OFF by default; configurable in Admin |

The synthetic disturbance and experimental anti-noise signals are **separate
stereo channels**, with a saved left/right swap setting. The user's Intensity
dial controls requested digital anti-signal strength; it is not a calibrated
sound-pressure reading.

Normal modes are **Custom, Work, Focus, Privacy, Sleep, Smart**. The UI hides
noise choices when the mode offers only OFF. The phone microphone is used only
for local, relative level comparisons; the internal box microphone is the
separate input used by Smart.

## Independent audio paths

- **Disturbance:** one globally selected synthetic source on the separate
  disturbance speaker. Highway, train, construction, aircraft, ventilation,
  rain, wind, 100 Hz sine and multi-tone are generated locally. Environmental
  profiles emphasize 50–400 Hz and vary over time; they are not recordings.
- **Direct anti-noise:** the inverse of the same digital source, with independent
  gain, intensity, phase, low-pass filter and delay. It follows disturbance amplitude.
  All modes share this path unless the user activates Smart microphone control.
- **Soundscape:** optional mode-specific colored noise on the AuraBubble
  speaker, never the disturbance channel. Selection is OFF by default and
  independent of GPIO23. Sleep fading affects the soundscape only.
- **Smart:** one internal I²S capture owner estimates stable low-frequency tones.
  Manual Smart replaces the direct reference. When automatic Smart is armed,
  direct playback is muted while listening to avoid self-triggering. The
  automatic experiment is still a bounded three-second output with cooldown,
  not continuous validated adaptive cancellation or echo cancellation.

The migration deliberately starts the new disturbance and soundscape selections
OFF; ambiguous prior colored-noise settings cannot safely be interpreted as
consent to a different kind of playback. Previously stored zero soundscape
levels (formerly written on OFF) are initialized to 12% on this first migration.
New choices, source volume, LED settings and ordinary ANC intent are persisted.
Active Smart playback and timers still require explicit restarting after power loss.

Administrator → Global disturbance signal controls the global source and level.
Administrator → Direct ANC calibration defines the shared gain at 100% user
intensity, phase, relative delay and low-pass filter. Edits are applied and
persisted together using the Apply & save calibration button. Existing saved
gain, delay and filter values are retained; phase defaults to 180°. The digital
amplitude ratio is `10**(gain_db/20) * intensity/100` before filtering. A gain
of 0 dB means equal digital amplitudes, not equal acoustic pressure. Non-180°
phase settings are a finite-window Hilbert approximation in the intended
low-frequency band. See [Direct ANC calibration](docs/DIRECT_ANC_CALIBRATION.md).
Administrator → Button LEDs controls brightness and active-high/active-low
polarity. GPIO5/6/12/13 provide immediate press feedback; ANC and disturbance
LEDs also indicate their enabled state. The worker no longer independently gates
LEDs using a hard-coded optocoupler interpretation.

For I²S setup and diagnostic steps, see [Hardware](docs/HARDWARE.md).
The former MP3 upload path was removed because it could silently activate a
soundscape from the administrator configuration; existing media files on the
Pi are not deleted. The colored-noise and Custom tone controls remain.

## Web addresses on the AuraBubble hotspot

| Purpose | Address |
|---|---|
| Normal interface | `https://10.3.141.1:8443/app/` |
| Separate administrator interface | `https://10.3.141.1:8445/` |
| HTTP fallback (no phone microphone access) | `http://10.3.141.1:8000/app/` |
| SSH over hotspot | `ssh aura@10.3.141.1` |
| SSH over your static USB gadget connection | `ssh aura@192.168.250.2` |

**HTTPS requires a certificate that the phone explicitly trusts.** A local
self-signed HTTPS endpoint is not automatically a trusted browser context.
The administrator's current local prototype password is `fish`. It is only a
convenience guard and must not be treated as secure remote authentication.
Never expose these ports outside the trusted local network.

## Build and run on a development computer

Python dependencies are specified in `backend/requirements.txt`, and the React
build is configured in `frontend/package.json`.

```bash
# Python lint/syntax and regression tests; no physical GPIO is needed.
python3 -m compileall -q backend
python3 -m unittest discover -s tests -p 'test_*.py' -v

# On a workstation with npm registry access, or existing node_modules:
cd frontend
npm install
npm run build
```

For a local API instance, after installing the dependencies:

```bash
cd backend
AURA_GPIO_ENABLED=0 python3 -m uvicorn api_main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/app/`. A development computer without the real
GPIO panel, I²S microphone and UPS cannot verify physical audio behavior.
The UI is not intended to claim a measured ANC effect.

## Apply to the currently installed Raspberry Pi

This is **not** a fresh SD-card installer. For the previously installed device,
with its Python environment and offline npm dependencies already present:

```bash
bash scripts/deploy.sh --check
```

If `CHECK PASSED` is printed, turn down or switch off the physical amplifier
before restarting the API stream:

```bash
bash scripts/deploy.sh --install
```

The script requires the known installed API state and a recognizable systemd
entrypoint. It creates a timestamped backup of all files it changes, preserves
user data except for the explicitly documented one-time soundscape migration, and does not touch Wi-Fi, USB gadget, RaspAP, DHCP, or HTTPS. A failed
frontend build or API health check triggers rollback. The affected JSON settings are snapshotted before the service starts; rollback restores their pre-installation values. See
[`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for more detail.

## Validation status

- Python import and endpoint smoke tests: completed in a non-GPIO environment.
- Automated backend regressions: 44 tests passed, including a mocked coordinator integration test.
- JavaScript/JSX: parsed successfully using TypeScript.
- CSS: prior theme and containment rules retained; new disturbance status styling added.
- Full React/Vite production build on the physical Raspberry Pi: **not verified**.
- Physical switch contact polarity, actual speaker assignment, battery readings,
  microphone calibration, browser TLS trust and acoustic attenuation:
  **must be verified on the target hardware**.

See [`docs/VALIDATION.md`](docs/VALIDATION.md) for the acceptance checklist.

## Administrator-only power and maintenance

The administrator web interface provides **Power & Maintenance** with:

- **Restart AuraBubble**: restarts only `aurabubble-api.service`, not Linux.
- **Shut down Raspberry Pi**: requests an orderly Linux shutdown. The UPS may
  continue supplying power; an OS shutdown does not guarantee electrical cut-off.

These buttons are rendered only after the administrator session is validated.
The API additionally requires **re-entering the existing administrator password**
and clicking the confirmation button for the selected action. There is no
additional maintenance key and no typed confirmation phrase. Incorrect password
attempts share the rate limiter used for administrator login.

The web API may start only two root-owned systemd maintenance units, using
exact sudoers rules for the API service account. Arbitrary shell commands and
user-supplied unit names are never accepted. The maintenance services pause
for two seconds before acting, allowing the HTTP request to finish.

Install with the standard `bash scripts/deploy.sh --check` followed by
`bash scripts/deploy.sh --install`. No Wi-Fi, USB, RaspAP or TLS configuration
is changed. Deployment backs up the previous root-owned maintenance rules
and units and restores them on rollback.

**Security:** The historical demo administrator password (`fish`) is weak.
Keep the hotspot private and do not expose ports 8000, 8443 or 8445 to the
Internet. Re-entering this password is a usability safeguard, not protection
against someone who already knows it. If an earlier release generated a
maintenance code, the installer retires that file after a successful update,
keeping a private copy in the rollback backup.
