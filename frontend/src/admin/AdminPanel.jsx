import React, { useCallback, useEffect, useRef, useState } from 'react';
import PhoneCalibration from '../PhoneCalibration.jsx';
import DirectAncCalibration from './DirectAncCalibration.jsx';
import HardwareSignalPanel from './HardwareSignalPanel.jsx';
import MaintenancePanel from './MaintenancePanel.jsx';
import Icon from '../components/Icon.jsx';
import { Range } from '../components/Controls.jsx';
import { ADMIN_MODES as MODES, SOUND_OPTIONS } from '../config/options.js';

/** Administrator-only configuration and diagnostics. */
function SmartProfileAdmin({ api, showError }) {
  const [settings, setSettings] = useState(null);
  const [calibrated, setCalibrated] = useState(false);
  const [splOffset, setSplOffset] = useState('');
  const [status, setStatus] = useState('');
  useEffect(() => {
    let mounted = true;
    api('/api/v14/admin/smart').then(value => {
      if (mounted) { setSettings(value.settings); setCalibrated(value.calibrated); setSplOffset(value.spl_offset_db ?? ''); }
    }).catch(showError);
    return () => { mounted = false; };
  }, [api, showError]);
  const save = async patch => {
    setSettings(prev => ({ ...prev, ...patch })); setStatus('Saving…');
    try { const result = await api('/api/v14/admin/smart', { method: 'PATCH', body: patch }); setSettings(result.settings); setStatus('Saved'); }
    catch (e) { setStatus('Not saved'); showError(e); }
  };
  if (!settings) return <p className="abui-note">Loading Smart configuration…</p>;
  return <details className="surface aura-admin-card">
    <summary>Smart — microphone settings</summary>
    <p>This is an experimental microphone-referenced low-frequency output, not validated acoustic cancellation. Separate threshold and signal processing settings are below.</p>
    <p>Arm automatic activation in Modes → Smart.</p>
    <p className="abui-note">The activation threshold is set in Modes → Smart using the 1 dB controls.</p>
    <p className="abui-note">{calibrated ? 'A microphone calibration offset is configured.' : 'Calibration required: 40 dB SPL cannot be inferred from raw dBFS. Automatic output stays inactive without calibration.'}</p>
    <label className="aura-admin-field">Calibrated SPL offset (dB)
      <input type="number" min="0" max="140" step="0.1" value={splOffset} onChange={e => setSplOffset(e.target.value)} placeholder="Not calibrated" />
    </label>
    <p>Use a known sound-level reference: offset = reference SPL minus measured dBFS. Do not estimate this value.</p>
    <button type="button" className="aura-secondary-button" onClick={async () => {
      try {
        await api('/api/v14/developer/trigger', { method: 'PATCH', body: { spl_offset_db: splOffset === '' ? null : Number(splOffset), spl_threshold_db: settings.threshold_db } });
        setCalibrated(splOffset !== ''); setStatus('Calibration saved');
      } catch (error) { showError(error); }
    }}>Save calibration</button>
    <h3>Smart-only microphone signal</h3>
    <p>Values in this section are stored independently and applied when Smart is selected. They do not change the saved Custom profile.</p>
    <Range id="smart-phase" label="Reference phase" min={0} max={360} step={1} suffix="°" value={settings.phase_deg} onChange={v => save({ phase_deg: v })} />
    <Range id="smart-gain" label="Reference gain" min={0} max={80} step={1} suffix=" ×" value={settings.gain} onChange={v => save({ gain: v })} />
    <Range id="smart-output" label="Maximum experimental output" min={0} max={60} step={1} suffix=" % FS" value={Math.round(settings.max_output * 100)} onChange={v => save({ max_output: v / 100 })} />
    <Range id="smart-offset" label="Output timing offset" min={-10} max={10} step={.1} suffix=" ms" value={settings.offset_ms} onChange={v => save({ offset_ms: v })} />
    <label className="aura-admin-field">ALSA microphone capture device (auto = detect I²S)
      <input value={settings.capture_device} onChange={e => setSettings(prev => ({ ...prev, capture_device: e.target.value }))}
        onBlur={e => save({ capture_device: e.target.value })} />
    </label>
    <label className="aura-admin-field">I²S capture channel
      <select value={settings.channel} onChange={e => save({ channel: Number(e.target.value) })}>
        <option value="0">Left</option><option value="1">Right</option>
      </select>
    </label>
    <small role="status">{status}</small>
  </details>;
}

function CustomProfileAdmin({ api, showError }) {
  const [profile, setProfile] = useState(null);
  const [saveState, setSaveState] = useState('');
  const timer = useRef(null);
  const latest = useRef(null);
  useEffect(() => {
    let alive = true;
    api('/api/v14/admin/custom').then(s => { if (alive) setProfile(s.profile); }).catch(showError);
    return () => { alive = false; clearTimeout(timer.current); };
  }, [api, showError]);
  const change = (key, value) => {
    setProfile(p => ({ ...p, [key]: value }));
    latest.current = { ...(latest.current || {}), [key]: value };
    clearTimeout(timer.current);
    setSaveState('Saving…');
    timer.current = setTimeout(async () => {
      const patch = latest.current; latest.current = null;
      try { await api('/api/v14/admin/custom', { method: 'PATCH', body: patch }); setSaveState('Saved to Custom'); }
      catch (e) { setSaveState('Not saved'); showError(e); }
    }, 220);
  };
  if (!profile) return <p className="abui-note">Loading saved Custom settings…</p>;
  return <details className="surface aura-admin-card">
    <summary>Custom — saved profile</summary>
    <p>Configure the optional Custom soundscape. Direct ANC calibration is shared and configured separately. The user activates soundscapes in the normal app. The disturbance is configured separately.</p>
    <div className="aura-admin-field"><label htmlFor="custom-sound">Available Custom soundscape</label>
      <select id="custom-sound" value={profile.sound} onChange={e => change('sound', e.target.value)}>
        {SOUND_OPTIONS.filter(([key]) => key !== 'mp3').map(([key, name]) => <option key={key} value={key}>{name}</option>)}
      </select></div>
    <Range id="custom-volume" label="Soundscape level" value={profile.volume} min={0} max={100} suffix=" %" onChange={v => change('volume', v)} />
    <Range id="custom-tone" label="Tone frequency" value={profile.tone_hz} min={40} max={1000} suffix=" Hz" onChange={v => change('tone_hz', v)} />
    <p className="abui-note" role="status">{saveState || 'Changes are saved in the Raspberry Pi, not on this phone.'}</p>
  </details>;
}

export default function AdminPanel({ api, audio, config, refresh, setAudio, setConfig, onExit, showError }) {
  const [pin, setPin] = useState('');
  const [logged, setLogged] = useState(false);
  const [data, setData] = useState(null);
  const [selected, setSelected] = useState('focus');
  const [diagnostics, setDiagnostics] = useState(null);
  const [message, setMessage] = useState('');
  const [routing, setRouting] = useState(null);
  const [routingBusy, setRoutingBusy] = useState(false);
  const [contacts, setContacts] = useState(null);
  const [contactBusy, setContactBusy] = useState(false);

  const load = useCallback(async () => {
    const status = await api('/api/v12/admin/session');
    setLogged(status.authenticated);
    if (status.authenticated) {
      const [config, output, input] = await Promise.all([
        api('/api/v12/admin/config'),
        api('/api/v15/admin/output-routing'),
        api('/api/v15/admin/contacts')
      ]);
      setData(config);
      setRouting(output);
      setContacts(input);
    }
  }, [api]);
  useEffect(() => { load().catch(showError); }, [load, showError]);
  async function login(e) {
    e.preventDefault();
    try {
      await api('/api/v12/admin/login', { method: 'POST', body: { password: pin } });
      setPin(''); await load();
    } catch (err) { setMessage(`Login failed: ${err.message}`); }
  }
  async function logout() {
    try { await api('/api/v12/admin/logout', { method: 'POST' }); } catch (_) { }
    setLogged(false); setData(null); onExit();
  }
  async function swapStereoOutputs() {
    if (!routing || routingBusy) return;
    setRoutingBusy(true);
    try {
      const next = await api('/api/v15/admin/output-routing', { method: 'PATCH', body: { swap_channels: !routing.swap_channels } });
      setRouting(next); setMessage('Stereo routing saved.');
    } catch (err) { showError(err); } finally { setRoutingBusy(false); }
  }
  async function changeOpto(closedMeansOff) {
    if (contactBusy || !contacts || closedMeansOff === contacts.closed_means_off) return;
    setContactBusy(true);
    try {
      const updated = await api('/api/v15/admin/contacts', { method: 'PATCH', body: { closed_means_off: closedMeansOff } });
      setContacts(updated); setMessage('Optocoupler contact setting saved on the Raspberry Pi.');
      await refresh().catch(() => { });
    } catch (err) { showError(err); } finally { setContactBusy(false); }
  }
  async function modeSetting(patch) {
    try {
      await api(`/api/v12/admin/modes/${selected}`, { method: 'PATCH', body: patch });
      await load(); setMessage('Soundscape level saved.');
    } catch (err) { showError(err); }
  }
  return <div className="page-content aura-admin-page">
    <div className="page-title"><div><span className="eyebrow">PROTOTYPE ACCESS</span><h1>Administrator</h1></div>
      <button type="button" className="subtle-icon-btn" onClick={onExit} aria-label="Close administrator settings">×</button></div>
    {!logged ? <section className="surface aura-admin-login">
      <h2>Admin access</h2><p>Enter the prototype access password.</p>
      <form onSubmit={login}><input type="password" value={pin} onChange={e => setPin(e.target.value)} aria-label="Administrator password" autoComplete="off" required />
        <button type="submit" className="play-button">Unlock</button></form>
      {message && <p role="alert" className="error-text">{message}</p>}
    </section> : <div className="aura-admin-scroll">
      <details className="surface aura-admin-card ab-admin-contacts" open>
        <summary>Hardware contacts</summary>
        <p>Amplifier optocoupler • GPIO24. Change this only if the real switch behaves in reverse. The output state updates immediately.</p>
        <div className="ab-contact-choice" role="group" aria-label="Optocoupler contact polarity">
          <button type="button" className={contacts?.closed_means_off === true ? 'selected' : ''}
            disabled={!contacts || contactBusy} onClick={() => changeOpto(true)}>Closed = OFF</button>
          <button type="button" className={contacts?.closed_means_off === false ? 'selected' : ''}
            disabled={!contacts || contactBusy} onClick={() => changeOpto(false)}>Closed = ON</button>
        </div>
        <p className="abui-note">GPIO17: anti-noise · GPIO22: louder · GPIO27: quieter · GPIO23: next/off. Button contact behavior remains unchanged.</p>
      </details>
      <details className="surface aura-admin-card ab-admin-routing">
        <summary>Stereo speaker outputs</summary>
        <div className="ab-routing-channels">
          <div><span>LEFT CHANNEL</span><strong>{routing?.left_channel === 'anti-noise' ? 'Anti-noise' : 'Disturbance'}</strong></div>
          <div><span>RIGHT CHANNEL</span><strong>{routing?.right_channel === 'anti-noise' ? 'Anti-noise' : 'Disturbance'}</strong></div>
        </div>
        <button type="button" className="aura-secondary-button ab-route-swap" disabled={!routing || routingBusy} onClick={swapStereoOutputs}>
          <Icon name="swap" size={17} /> {routingBusy ? 'Saving…' : 'Swap left / right outputs'}
        </button>
        <p className="abui-note">Disturbance and anti-noise remain on separate stereo channels. GPIO22 (+) and GPIO27 (−) adjust disturbance volume only; GPIO17 controls anti-noise intensity.</p>
      </details>
      <HardwareSignalPanel api={api} showError={showError} />
      <DirectAncCalibration api={api} showError={showError} />
      <details className="surface aura-admin-card">
        <summary>Mode soundscape levels</summary>
        <p>Optional sounds are OFF until selected by the user and play through AuraBubble only.</p>
        <div className="aura-admin-segment">{MODES.filter(m => m.key !== 'custom').map(m => <button key={m.key} type="button" className={selected === m.key ? 'selected' : ''} onClick={() => setSelected(m.key)}>{m.name}</button>)}</div>
        <Range label="Soundscape level" id="admin-sound-level" value={data?.modes?.[selected]?.volume ?? 15} min={0} max={100} suffix=" %" onChange={v => modeSetting({ volume: v })} />
      </details>
      <details className="surface aura-admin-card">
        <summary>Internal I²S microphone diagnostics</summary>
        <p>SPH0645, SEL grounded: left channel (0). Set the ALSA device in Smart settings.</p>
        <p className="aura-admin-reading">Capture: {data?.microphone?.available ? `${data.microphone.rms_dbfs} dBFS · ${data.microphone.device} · channel ${data.microphone.channel}` : (data?.microphone?.reason || 'Not available')}</p>
        {data?.microphone?.channel_dbfs && <p>Left / right: {data.microphone.channel_dbfs.join(' / ')} dBFS</p>}
        <button type="button" className="aura-secondary-button" onClick={async () => { try { await api('/api/v15/admin/microphone/retry', { method: 'POST' }); setDiagnostics(await api('/api/v12/admin/diagnostics')); await load(); } catch (e) { showError(e); } }}>Retry capture / refresh diagnostics</button>
        {diagnostics && <pre className="aura-device-list">{diagnostics.capture_devices}</pre>}
      </details>
      <CustomProfileAdmin api={api} showError={showError} />
      <SmartProfileAdmin api={api} showError={showError} />
      <details className="surface aura-admin-card"><summary>Phone-position ANC verification</summary><PhoneCalibration api={api} config={data} onRefresh={load} /></details>
      <MaintenancePanel api={api} showError={showError} />
      <details className="surface aura-admin-card"><summary>Safety and validation</summary>
        <p>Start amplifier volume low. Never infer cancellation from digital inverse phase, microphone spectral level, or the intensity dial. Compare ANC ON and OFF using a stationary error microphone at the intended listening position.</p>
        <button type="button" className="aura-secondary-button" onClick={logout}>Sign out</button>
      </details>
      {message && <p role="status" className="aura-admin-reading">{message}</p>}
    </div>}
  </div>;
}
