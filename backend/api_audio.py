"""Minimal HTTP compatibility layer for the active AuraBubble audio engine.

This module owns one FastAPI application and one streaming audio engine. It
exposes only the direct audio controls needed by the current user interface,
administrator UI, GPIO panel, and saved Custom settings.

Camera, ultrasonic presence, tracking, legacy lab sessions, and unfinished
music-browser endpoints are intentionally absent.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from dsp_stream import engine


app = FastAPI(title="AuraBubble API", version="1.0.0")

# A single audio engine owns the ALSA stream. No second worker is created for
# the administrator UI or the phone microphone measurement.
from disturbance import SOURCES
coordinator = None
PRESET_NAMES = SOURCES


class VolumeRequest(BaseModel):
    volume: int = Field(ge=0, le=100)


class IntensityRequest(BaseModel):
    strength: int = Field(ge=0, le=100)


class PresetSelection(BaseModel):
    preset: Literal[
        "street", "construction", "train", "rain", "wind", "bass_test", "tone_100", "aircraft", "ventilation"
    ]


class ConfigPatch(BaseModel):
    anc_enabled: bool | None = None
    offset_ms: float | None = Field(default=None, ge=-10, le=10)
    anc_level_db: float | None = Field(default=None, ge=-30, le=9)
    filter_hz: int | None = Field(default=None, ge=0, le=6000)
    swap_channels: bool | None = None


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/app/")


@app.get("/api/audio")
def audio_status():
    return engine.status()


@app.post("/api/audio/start")
def audio_start():
    return coordinator.set_audio(True)


@app.post("/api/audio/stop")
def audio_stop():
    return coordinator.set_audio(False)


@app.post("/api/audio/volume")
def audio_volume(data: VolumeRequest):
    coordinator.change_disturbance({"volume": data.volume})
    return engine.status()


@app.post("/api/anc")
def anc_strength(data: IntensityRequest):
    coordinator.set_intensity(data.strength)
    return {"success": True, "strength": data.strength}


@app.get("/api/config")
def config():
    return engine.config()


@app.patch("/api/config")
def patch_config(data: ConfigPatch, request: Request):
    # The compatibility route must not bypass the administrator calibration.
    from api_admin_modes import authorized
    authorized(request)
    from api_main import custom_settings
    values = data.model_dump(exclude_unset=True, exclude_none=True)
    if 'swap_channels' in values or 'anc_enabled' in values:
        raise HTTPException(409, 'Use the dedicated stereo and intensity controls.')
    if values:
        custom_settings.patch(values)
        coordinator.apply_custom_settings()
    return engine.config()


@app.post("/api/audio/preset")
def select_preset(data: PresetSelection):
    coordinator.source(data.preset)
    return {"audio": engine.status(), "config": engine.config()}


class ToneAntiNoiseRequest(BaseModel):
    enabled: bool


@app.post("/api/audio/tone100/anc")
def tone_anti_noise(data: ToneAntiNoiseRequest):
    coordinator.set_intensity(100 if data.enabled else 0)
    return {"audio": engine.status(), "config": engine.config()}


# Keep the compiled UI on the same origin as the local API. Vite's SPA build
# serves index.html as the fallback for client-side routes.
DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if DIST.is_dir():
    app.mount("/app", StaticFiles(directory=str(DIST), html=True), name="aurabubble-ui")
