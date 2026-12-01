# Source cleanup audit

This is the change record for the consolidated source release. The audit uses
source references, registered FastAPI routes, the React import graph, and the
existing hardware-independent regression tests. No Raspberry Pi hardware was
connected during this review.

## Removed inactive runtime components

The previous entrypoint reached the current engine through nine generations of
API modules. These modules registered camera, distance sensor, tracking, slow
live-calibration, and music-browser routes that the current user and admin
screens did not use. They have been replaced with one small compatibility
entrypoint, `backend/api_audio.py`.

Removed API modules:

- `api_base.py`, `api_foundation.py`, `api_sensing.py`, `api_presence.py`
- `api_audio_base.py`, `api_audio_adaptive.py`, `api_audio_live.py`
- `api_audio_tools.py`, `api_tone_presets.py`

Removed unsupported hardware and prototype workers:

- `camera_probe.py`, `camera_worker.py`, `camera_worker_extended.py`
- `proximity_worker.py`, `proximity_worker_extended.py`
- `hc_sr04_worker.py`, `sensing_services.py`, `fxlms_lab.py`
- `gpio_worker_base.py` (the active worker is `gpio_worker.py`)

Removed unused legacy DSP engine modules:

- `dsp_foundation.py`, `dsp_presence.py`, `dsp_sensing.py`

Total: **21 obsolete Python modules** removed. The active API route count fell
from **92 to 55**. Unsupported `/api/camera/*`, `/api/tracking`, `/api/sensors`,
`/api/lab/*`, `/api/live/*`, and `/api/music/library` routes are not registered.

## Simplified active components

- `api_audio.py` now provides the shared FastAPI instance and required direct
  audio controls. The administrator and user UI still share one ALSA stream.
- `api_hardware.py` now registers the actual button-panel lifecycle only;
  no old ultrasonic worker or contact-driven Pi shutdown is started.
- `gpio_base.py` now manages worker lifecycle and common pin definitions.
  All physical button behavior remains in `gpio_panel.py`.
- `api_admin_modes.py` uses `api_audio.py` without a chain of inherited
  prototype sessions. Administrator sessions remain required for expert writes.

## Removed unused frontend assets and styles

- `aurabubble-logo.png` and `aurabubble-mark.png`, which were not referenced by
  the UI. The complete dark/light AuraBubble wordmarks are **both preserved**.
- Unused `Mark` component, `tapTimes` reference, stale source description
  variables, and two exported strings with no consumers.
- **226 CSS rules** with selectors absent from the current React source,
  including obsolete card/dashboard and live-labor presentation styles.
  Rules potentially used by the current components were retained.

## Required code intentionally retained

- `dsp_core.py`, `dsp_adaptive.py`, `dsp_stream.py`, and `stereo_mixer.py` are
  still part of the active DSP inheritance and output path. Some internal
  laboratory branches inside these modules are inherited but not exposed as
  HTTP operations. Removing or replacing those math paths requires a new
  hardware-based audio regression campaign and is **not** part of this cleanup.
- `PhoneCalibration.jsx` is used in the administrator interface for optional
  phone-position verification; it is not a camera feature.
- `admin_gateway.py`, `tls_proxy.py`, the internal microphone monitor, the
  UPS reader, runtime persistence, GPIO buttons, and optocoupler input are
  active or explicitly supported and were preserved.
- Historical `/api/v12`, `/api/v13`, `/api/v14`, and `/api/v15` route names
  remain where the current app uses them. These are API paths, not separate
  bundled software releases.

## Verification and limitations

- **23** backend and source-cleanup tests passed.
- Direct API smoke checks passed for status, health, GPIO status, and admin
  session protection. The removed endpoint families returned HTTP 404.
- Python syntax compilation, JavaScript/JSX syntax parsing, and CSS parsing
  were performed. The complete Vite production build still requires npm
  dependencies on the target workstation or Raspberry Pi.
- This release has **not** been tested against real GPIO, ALSA hardware, UPS,
  smartphone/browser UI, or an acoustic cancellation setup.

The deployment script deliberately does **not** delete unexpected pre-existing
Python files from an installed Pi, because rollback must remain possible.
They are absent from this new source archive but may still exist in the older
installation directory. Back up the installation before manually removing any
files there.
