"""AuraBubble  integration with the supplied reconstructed  code.

All  routes remain present. New rendering uses the SAME DSP.block stream.
The microphone estimates a reference signal, not ear-position cancellation.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import api_audio as legacy
from settings_store import DemoSessions, MODES, Store
from internal_microphone import MicrophoneMonitor

app = legacy.app
engine = legacy.engine
root = Path(__file__).resolve().parent
store = Store(root/'data')
sessions = DemoSessions()
monitor = MicrophoneMonitor(store)
COOKIE = 'aura_v12_admin'
SECURE_COOKIE = os.environ.get('AURA_ADMIN_ALLOW_HTTP', '0') != '1'


# Capture starts from api_main, after the saved Smart settings are applied.
coordinator = None


@app.on_event('shutdown')
def stop_capture():
    monitor.stop()


def authorized(request):
    if not sessions.valid(request.cookies.get(COOKIE)):
        raise HTTPException(status_code=401, detail='Administrator login required.')


@app.middleware('http')
async def protect_legacy_configuration(request: Request, call_next):
    """Allow basic UI controls but require admin for older expert endpoints.

    Only the supported audio and administrator endpoints remain enabled.
    Every advanced write requires an administrator session.
    """
    path = request.url.path
    verb = request.method
    if verb in ('POST', 'PATCH', 'PUT', 'DELETE') and path.startswith('/api/'):
        # The v12 routes implement their own permission checks. Basic start,
        # stop, intensity and mode changes are intentionally public controls.
        public = {'/api/audio/start', '/api/audio/stop', '/api/anc', '/api/mode',
                  '/api/v12/mode', '/api/v12/admin/login', '/api/v12/admin/logout'}
        if path not in public and not path.startswith(('/api/v12/admin/', '/api/v14/')):
            if not sessions.valid(request.cookies.get(COOKIE)):
                return JSONResponse(status_code=401, content={'detail':'Administrator login required.'})
    return await call_next(request)


class Login(BaseModel):
    password: str


@app.post('/api/v12/admin/login')
def admin_login(data: Login, request:Request, response: Response):
    client = request.client.host if request.client else 'unknown'
    try:
        token = sessions.login(data.password, client)
    except PermissionError as exc:
        raise HTTPException(status_code=429 if 'Too many' in str(exc) else 401, detail=str(exc))
    response.set_cookie(COOKIE, token, secure=SECURE_COOKIE, httponly=True, samesite='strict',
                        max_age=3600, path='/')
    return {'authenticated':True, 'expires_in_seconds':3600}


@app.post('/api/v12/admin/logout')
def admin_logout(response:Response):
    response.delete_cookie(COOKIE,path='/')
    return {'authenticated':False}


@app.get('/api/v12/admin/session')
def admin_session(request:Request):
    return {'authenticated':sessions.valid(request.cookies.get(COOKIE))}


@app.get('/api/v12/features')
def features():
    result = store.public()
    result['microphone'] = monitor.status()
    result['output'] = engine.status()
    result['anc_outcome'] = 'NOT_MEASURED'
    return result


class ChooseMode(BaseModel):
    mode: str


@app.post('/api/v12/mode')
def choose_mode(data:ChooseMode):
    raise HTTPException(status_code=409, detail='Use the current mode selection endpoint.')


@app.get('/api/v12/admin/config')
def admin_config(request:Request):
    authorized(request)
    data = store.admin()
    data['microphone'] = monitor.status()
    data['modes_info'] = MODES
    data['engine_status'] = engine.status()
    return data


@app.patch('/api/v12/admin/modes/{mode}')
def update_mode(mode:str, patch:dict, request:Request):
    authorized(request)
    try:
        # User selection, not administrator volume configuration, enables masking.
        if set(patch) - {'volume', 'tone_hz'}:
            raise ValueError('Configure soundscape level here; select sounds in the user mode.')
        result = store.mode_patch(mode, patch)
        if coordinator is not None and coordinator.state.snapshot()['mode'] == mode:
            coordinator.sync_output()
        return result
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.patch('/api/v12/admin/microphone')
def update_microphone(patch:dict, request:Request):
    authorized(request)
    raise HTTPException(status_code=409, detail='Use the Smart microphone configuration endpoint.')


class OutputGain(BaseModel):
    # Prototype admin-only margin over the original v10 +6 dB validator.
    # +9 dB can still be loud acoustically and is not a guarantee of SPL.
    anc_level_db: float = Field(ge=-30, le=9)


@app.patch('/api/v12/admin/output-gain')
def change_output_gain(data:OutputGain, request:Request):
    authorized(request)
    if coordinator is None:
        raise HTTPException(503, 'Device not ready.')
    from api_main import custom_settings
    custom_settings.patch({'anc_level_db': data.anc_level_db})
    coordinator.apply_custom_settings()
    return engine.config()


@app.get('/api/v12/admin/diagnostics')
def diagnostics(request:Request):
    authorized(request)
    try:
        dev = subprocess.run(['arecord','-l'],capture_output=True,text=True,timeout=4)
        devices = (dev.stdout+dev.stderr)[:2000]
    except (OSError,subprocess.TimeoutExpired) as exc:
        devices = str(exc)
    return {'capture_devices':devices, 
            'microphone':monitor.status(), 'render_file':str(store.render),
            'cancellation_measured_db':None}


@app.get('/api/v12/health')
def health():
    return {'addon':'v12','installed':True,'anc_measured':False}
