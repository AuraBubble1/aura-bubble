# Architecture

## Composition and ownership

`api_audio.py` creates the FastAPI application and optionally mounts the
compiled React frontend at `/app/`. The other API modules extend the same app.
`api_main.py` is the single composition root and sole owner of the live device
coordinator, amplifier status, and audio engine lifecycle.

`api_routes.py` registers validated HTTP operations against that coordinator.
It does not instantiate another audio renderer. The administrator HTTPS
`admin_gateway.py` is a reverse proxy to the same API process, so changing
Custom or Smart cannot create a competing ALSA output owner.

The DSP functions are separated into low-level signal generation, sample
processing, an output-stream owner and the stereo mixer. The stereo mixer
preserves synthetic disturbance on one channel and mixes the direct or Smart
anti-signal and optional soundscape into the AuraBubble channel. The global channel swap setting is
persisted in `output_routing.py`.

## Data and persistence

The Raspberry Pi is the authoritative owner of the selected mode, current
intensity, global disturbance, optional soundscape choices, LED settings, Smart configuration, amplifier contact polarity and
Custom profile. State is written to JSON files under `backend/data/` via
atomic file replacement. The frontend polls device status and never attempts
to synchronize page navigation or local appearance settings between phones.

A physical amplifier-OFF input suppresses audio regardless of the last saved
request. When ON is confirmed, ordinary saved mode/intensity values may be
restored. Timers and experimental Smart microphone playback require explicit
restarting after interruption.

## User-facing layout

`App.jsx` owns tabs, detail navigation and the live status subscription. The
visual controls, complete brand wordmark, confirmation dialog and hold-button
live in `components/`. The user microphone code is isolated in `hooks/`.
`admin/AdminPanel.jsx` contains the protected technical controls.

Only three navigation tabs exist: Home, Modes and More. The mode list uses
`minmax(0, 1fr)` for its text column, wrapping long mode descriptions without
horizontal overflow. Mode buttons are at least 93 px high on standard-sized
phones and at least 88 px high on small phones.

CSS is layered in import order: foundation, dark theme, light theme, general
interactions and final responsive containment. The administrator screen uses
the same browser-selected appearance as the user app.

## API compatibility

Some HTTP endpoints retain historical versioned route names. These names are
kept intentionally as an API compatibility contract, not as separate source
releases. API route paths should only be changed as part of a documented
client/server migration.

## Removed prototype paths

The current project has no camera, ArUco/face detection, ultrasonic distance
sensor, automatic position tracking, or separate live-labor HTTP endpoint.
The active audio engine still inherits its low-level DSP mathematics from
`dsp_core.py` and `dsp_adaptive.py`, so those files are **not** disposable
legacy modules. `gpio_base.py` implements only worker lifecycle and shared
pin definitions; the actual button behavior belongs to `gpio_panel.py`.
