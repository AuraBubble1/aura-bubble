"""HTTP API routes and request validation for the AuraBubble device.

All routes are registered against the existing FastAPI application. Dependencies
are supplied by the composition root instead of imported from its globals.
Public controls remain available to connected devices; expert settings require
an authenticated administrator session.
"""
from __future__ import annotations

import time
from urllib.parse import urlsplit
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from device_state import MODES, StableNoiseGate
from device_power import MaintenanceAuthorizationError, MaintenanceUnavailableError

class Intensity(BaseModel):
 value:int=Field(ge=0,le=100)

class SetAudio(BaseModel):
 enabled:bool

class ModeChange(BaseModel):
 mode:str
 permit:str|None=None

class AckRequest(BaseModel):
 kind:str
 version:str
 understood:bool

class TriggerPatch(BaseModel):
 spl_offset_db:float|None=Field(default=None,ge=0,le=140)
 spl_threshold_db:float=Field(default=40,ge=35,le=90)

class TimerStart(BaseModel):
 seconds:int=Field(ge=60,le=7200)

class TimerCommand(BaseModel):
 action:str

class FadeSettings(BaseModel):
 minutes:int=Field(ge=30,le=45)

class MicChange(BaseModel):
 enabled:bool
 permit:str|None=None

class ModeNoisePatch(BaseModel):
 mode:str
 sound:str

class SmartPatch(BaseModel):
 auto_enabled:bool|None=None
 threshold_db:float|None=Field(default=None,ge=35,le=90)
 phase_deg:float|None=Field(default=None,ge=0,le=360)
 gain:float|None=Field(default=None,ge=0,le=80)
 max_output:float|None=Field(default=None,ge=0,le=.6)
 offset_ms:float|None=Field(default=None,ge=-10,le=10)
 capture_device:str|None=None
 channel:int|None=Field(default=None,ge=0,le=1)

class SmartThresholdChange(BaseModel):
 threshold_db:int=Field(ge=35,le=90)

class ContactPolarityPatch(BaseModel):
 closed_means_off:bool

class RoutingPatch(BaseModel):
 swap_channels:bool

class MaintenanceRequest(BaseModel):
    """Confirmation from an already logged-in administrator."""
    password: str = Field(min_length=1, max_length=128)
    confirmed: bool


def register_routes(
    app,
    controller,
    device_state,
    prev,
    engine,
    custom_settings,
    mode_noises,
    smart_settings,
    runtime_settings,
    contact_settings,
    output_routing,
    device_maintenance,
    disturbance,
    led_settings,
):
    """Attach user controls, administrative controls and the health endpoint."""
    @app.middleware('http')
    async def v15_legacy_guard(request:Request,call_next):
     if request.method in ('POST','PATCH','PUT','DELETE'):
      origin=request.headers.get('origin')
      if origin:
       from urllib.parse import urlsplit
       if urlsplit(origin).netloc!=request.headers.get('host',''):
        return JSONResponse(status_code=403,content={'detail':'Cross-origin changes are not allowed.'})
      if request.url.path in ('/api/audio/start','/api/audio/preset','/api/audio/tone100/anc','/api/v12/mode'):
       if prev.GPIO_ENABLED and controller.amplifier is not True:
        return JSONResponse(status_code=409,content={'detail':'Amplifier switch is OFF.'})
     return await call_next(request)



    @app.post('/api/v1/admin/maintenance/{action}')
    def request_device_maintenance(action: str, body: MaintenanceRequest, request: Request):
        """Require an admin session, explicit consent and password re-entry.

        The password is checked by the same rate-limited validator used for
        administrator login. No client-provided shell command is executed.
        """
        prev.prior.authorized(request)
        if body.confirmed is not True:
            raise HTTPException(status_code=422, detail='Confirm the action first.')

        client = request.client.host if request.client else 'unknown'
        try:
            prev.prior.sessions.verify_password(body.password, client)
        except PermissionError as exc:
            status = 429 if 'Too many' in str(exc) else 403
            raise HTTPException(status_code=status, detail=str(exc)) from exc

        try:
            return device_maintenance.request(action)
        except MaintenanceAuthorizationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except MaintenanceUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    def client_of(request):return request.client.host if request.client else 'unknown'

    # The existing persistent profile already stores the global direct-path
    # gain, filter and delay. Keep those values on upgrade, without maintaining
    # a second competing calibration store.
    calibration_fields = {'anc_level_db', 'anc_phase_deg', 'offset_ms', 'filter_hz'}

    def calibration_snapshot():
        profile = custom_settings.snapshot()
        return {key: profile[key] for key in sorted(calibration_fields)}

    @app.get('/api/v15/admin/anc-calibration')
    def get_anc_calibration(request: Request):
        prev.prior.authorized(request)
        return calibration_snapshot()

    @app.patch('/api/v15/admin/anc-calibration')
    def update_anc_calibration(patch: dict, request: Request):
        prev.prior.authorized(request)
        if not patch or not patch.keys() <= calibration_fields:
            raise HTTPException(422, 'Unknown or empty direct ANC calibration.')
        try:
            with controller.lock:
                custom_settings.patch(patch)
                controller.apply_custom_settings()
                return calibration_snapshot()
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get('/api/v15/admin/disturbance')
    def get_disturbance(request: Request):
        prev.prior.authorized(request)
        return disturbance.snapshot()

    @app.patch('/api/v15/admin/disturbance')
    def update_disturbance(patch: dict, request: Request):
        prev.prior.authorized(request)
        try:
            return controller.change_disturbance(patch)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post('/api/v15/admin/microphone/retry')
    def retry_microphone(request: Request):
        prev.prior.authorized(request)
        with controller.lock:
            controller.configure_microphone()
        return {'requested': True}

    @app.get('/api/v15/admin/leds')
    def get_leds(request: Request):
        prev.prior.authorized(request)
        return led_settings.snapshot()

    @app.patch('/api/v15/admin/leds')
    def update_leds(patch: dict, request: Request):
        prev.prior.authorized(request)
        try:
            return led_settings.patch(patch)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get('/api/v14/status')
    def v15_status():return controller.status()

    @app.post('/api/v14/consent/ack')
    def consent_ack(body:AckRequest,request:Request):
     if not body.understood:raise HTTPException(422,'Explicit acknowledgement required.')
     try:permit=device_state.acknowledge(body.kind,body.version,client_of(request))
     except ValueError as exc:raise HTTPException(422,str(exc))
     return {'permit':permit,'expires_in_seconds':90,'kind':body.kind,'version':body.version}

    @app.post('/api/v14/mode')
    def v15_mode(body:ModeChange,request:Request):
     if body.mode not in MODES:raise HTTPException(422,'Unknown mode')
     kind='automatic' if body.mode=='smart' else 'privacy' if body.mode=='privacy' else None
     if kind and not device_state.consume(kind,body.permit,client_of(request)):
      raise HTTPException(403,'Read and acknowledge the notice before activation.')
     try:return controller.apply_mode(body.mode)
     except ValueError as exc:raise HTTPException(409,str(exc))

    @app.post('/api/v14/intensity')
    def v15_intensity(body:Intensity):
     try:return {'intensity':controller.set_intensity(body.value)}
     except ValueError as exc:raise HTTPException(409,str(exc))

    @app.post('/api/v14/anti/toggle')
    def v15_anti_toggle():
     try:return {'intensity':controller.toggle_anti_intensity()}
     except ValueError as exc:raise HTTPException(409,str(exc))

    @app.post('/api/v14/audio')
    def v15_audio(body:SetAudio):
     try:return controller.set_audio(body.enabled)
     except ValueError as exc:raise HTTPException(409,str(exc))

    @app.post('/api/v14/test/toggle')
    def v15_test_toggle():
     try:return controller.toggle_test()
     except ValueError as exc:raise HTTPException(409,str(exc))

    @app.post('/api/v14/test/next')
    def v15_test_next():
     try:return controller.cycle_test_source()
     except ValueError as exc:raise HTTPException(409,str(exc))

    @app.post('/api/v14/test/{source}')
    def v15_test_source(source:str):
     try:return {'source':controller.source(source)}
     except ValueError as exc:raise HTTPException(422,str(exc))

    @app.post('/api/v14/microphone-anc')
    def v15_mic_mode(body:MicChange,request:Request):
     if body.enabled and not device_state.consume('automatic',body.permit,client_of(request)):
      raise HTTPException(403,'Prototype notice acknowledgement required.')
     try:
      if not body.enabled:
       smart_settings.patch({'auto_enabled':False})
       device_state.set(automatic_anc_enabled=False)
      return controller.microphone_anc(body.enabled)
     except ValueError as exc:raise HTTPException(409,str(exc))

    @app.post('/api/v14/sleep-fade')
    def sleep_fade(body:FadeSettings):
     if body.minutes not in (30,45):raise HTTPException(422,'Choose 30 or 45 minutes')
     return device_state.set(sleep_fade_minutes=body.minutes)

    @app.post('/api/v14/timer/start')
    def v15_timer_start(body:TimerStart):
     with controller.lock:
      result=device_state.start_timer(body.seconds)
      if controller.state.snapshot()['mode']=='sleep':
       controller.sleep_started=time.monotonic()
       controller.sleep_base_volume=controller.store.admin()['modes']['sleep']['volume']
       controller.last_sleep_volume=controller.sleep_base_volume
      return result
    @app.post('/api/v14/timer/control')
    def v15_timer_ctrl(body:TimerCommand):
     try:
      with controller.lock:
       result=device_state.timer_command(body.action)
       if body.action=='reset' and controller.state.snapshot()['mode']=='sleep':
        controller.sleep_started=None
        controller.last_sleep_volume=None
        sound=mode_noises.snapshot().get('sleep','off')
        controller._apply_noise('sleep', sound)
       return result
     except ValueError as exc:raise HTTPException(422,str(exc))

    @app.patch('/api/v14/developer/trigger')
    def v15_trigger_settings(body:TriggerPatch,request:Request):
     prev.prior.authorized(request)
     smart_settings.patch({'threshold_db':body.spl_threshold_db})
     return device_state.set(spl_offset_db=body.spl_offset_db,spl_threshold_db=body.spl_threshold_db)


    @app.get('/api/v14/admin/custom')
    def v152_admin_custom(request:Request):
     prev.prior.authorized(request)
     return {'profile':custom_settings.snapshot(), 'active':controller.state.snapshot()['mode']=='custom'}

    @app.patch('/api/v14/admin/custom')
    def v152_admin_custom_patch(patch:dict,request:Request):
     prev.prior.authorized(request)
     try:
      with controller.lock:
       result=custom_settings.patch(patch)
       # Admin configures the available Custom sound; the user activates it.
       if 'sound' in patch:
        mode_noises.configure_custom(result['sound'])
       controller.apply_custom_settings()
       if controller.state.snapshot()['mode']=='custom':
        controller._apply_noise('custom',mode_noises.snapshot()['custom'])
      return {'profile':result,'active':controller.state.snapshot()['mode']=='custom'}
     except ValueError as exc:
      raise HTTPException(422,str(exc))

    @app.get('/api/v14/health')
    def v15_health():return {'version':'1.0.0','integration':'direct-anc-calibration-release','hardware_verified':False,
                                    'physical_anc_verified':False}




    @app.post('/api/v14/noise/select')
    def v153_noise_select(body:ModeNoisePatch):
     try:return controller.select_mode_noise(body.mode,body.sound)
     except ValueError as exc:raise HTTPException(409,str(exc))


    @app.post('/api/v15/smart/threshold')
    def v156_smart_threshold(body:SmartThresholdChange):
     if controller.state.snapshot()['mode']!='smart':
      raise HTTPException(409,'Select Smart mode before adjusting the threshold.')
     with controller.lock:
      saved=smart_settings.patch({'threshold_db':float(body.threshold_db)})
      device_state.set(spl_threshold_db=saved['threshold_db'])
      return {'threshold_db':saved['threshold_db'],'saved':True,
              'calibrated':device_state.snapshot()['spl_offset_db'] is not None}

    @app.get('/api/v14/admin/smart')
    def v153_admin_smart(request:Request):
     prev.prior.authorized(request)
     return {'settings':smart_settings.snapshot(),'calibrated':device_state.snapshot()['spl_offset_db'] is not None,'spl_offset_db':device_state.snapshot()['spl_offset_db']}

    @app.patch('/api/v14/admin/smart')
    def v153_admin_smart_update(body:SmartPatch,request:Request):
     prev.prior.authorized(request)
     patch=body.model_dump(exclude_none=True) if hasattr(body,'model_dump') else body.dict(exclude_none=True)
     if not patch:raise HTTPException(422,'No setting supplied')
     try:
      with controller.lock:
       settings=smart_settings.patch(patch)
       device_state.set(spl_threshold_db=settings['threshold_db'])
       controller.configure_microphone()
       if not settings['auto_enabled']:
        controller.state.set(automatic_anc_enabled=False)
        controller.sync_output()
      return {'settings':settings}
     except ValueError as exc:raise HTTPException(422,str(exc))

    @app.post('/api/v14/smart/auto')
    def v153_toggle_smart(body:MicChange,request:Request):
     if controller.state.snapshot()['mode']!='smart':raise HTTPException(409,'Select Smart mode first')
     if body.enabled and not device_state.consume('automatic',body.permit,client_of(request)):
      raise HTTPException(403,'Read and acknowledge the Smart prototype notice first.')
     with controller.lock:
      controller.gate = StableNoiseGate()
      smart_settings.patch({'auto_enabled':body.enabled})
      controller.state.set(automatic_anc_enabled=body.enabled)
      if not body.enabled and controller.auto_until:
       controller.microphone_anc(False)
      controller.sync_output()
     return {'enabled':body.enabled,'calibrated':device_state.snapshot()['spl_offset_db'] is not None}


    @app.get('/api/v15/admin/contacts')
    def v156_contacts(request:Request):
     prev.prior.authorized(request)
     return {**contact_settings.snapshot(), 'gpio':24}

    @app.patch('/api/v15/admin/contacts')
    def v156_contacts_patch(body:ContactPolarityPatch,request:Request):
     prev.prior.authorized(request)
     with controller.lock:
      result=contact_settings.patch(body.closed_means_off)
      # Update the current live state without waiting for a new physical edge.
      if getattr(prev.gpio,'_last_gpio_high',None) is not None:
       prev.gpio.handle({'type':'opto','gpio_high':prev.gpio._last_gpio_high,
                         'active':contact_settings.decode_high(prev.gpio._last_gpio_high)})
      return {**result,'gpio':24,'amplifier_on':controller.amplifier}


    @app.get('/api/v15/admin/output-routing')
    def v155_get_output_routing(request:Request):
     prev.prior.authorized(request)
     return output_routing.snapshot()

    @app.patch('/api/v15/admin/output-routing')
    def v155_set_output_routing(body:RoutingPatch,request:Request):
     prev.prior.authorized(request)
     with controller.lock:
      # Route BOTH outputs as one crossfaded stereo pair. Do not mix them.
      previous=output_routing.snapshot()['swap_channels']
      saved=output_routing.set_swap(body.swap_channels)
      try:engine.configure(swap_channels=body.swap_channels)
      except Exception:
       output_routing.set_swap(previous)
       raise
      return saved
