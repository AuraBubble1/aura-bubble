import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';

import AdminPanel from './admin/AdminPanel.jsx';
import { AuraWordmark, PowerOffScene } from './components/Brand.jsx';
import { BatteryLevel, NoiseChoices, IntensityDial, Switch } from './components/Controls.jsx';
import HoldStepButton from './components/HoldStepButton.jsx';
import ConsentDialog from './components/ConsentDialog.jsx';
import Icon from './components/Icon.jsx';
import { DEFAULT_AUDIO, DEFAULT_CONFIG, USER_MODES, CONSENT } from './config/options.js';
import { api, userFacingError } from './services/api.js';
import { usePhoneLevel, usePhoneComparison } from './hooks/usePhoneMicrophone.js';

/** Main application: independent navigation; shared, polled device status. */
export default function App() {
  const [themeSetting, setThemeSetting] = useState(() => {
    try { return ['auto', 'light', 'dark'].includes(localStorage.getItem('aura-theme')) ? localStorage.getItem('aura-theme') : 'auto'; }
    catch (_) { return 'auto'; }
  });
  const [browserDark, setBrowserDark] = useState(() => typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-color-scheme: dark)').matches : false);
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return;
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    const update = () => setBrowserDark(media.matches);
    media.addEventListener?.('change', update);
    update(); return () => media.removeEventListener?.('change', update);
  }, []);
  const dark = themeSetting === 'dark' || (themeSetting === 'auto' && browserDark);
  useEffect(() => {
    document.documentElement.classList.toggle('ab-theme-dark', dark);
    document.documentElement.classList.toggle('ab-theme-light', !dark);
    document.documentElement.style.colorScheme = dark ? 'dark' : 'light';
  }, [dark]);
  const chooseTheme = v => { setThemeSetting(v); try { localStorage.setItem('aura-theme', v); } catch (_) { } };
  const [tab, setTab] = useState(location.port === '8445' ? 'admin' : 'home');
  const [pageAnim, setPageAnim] = useState({ key: 0, direction: 'right' });
  const logoFlightPrev = useRef(null);
  const shellRef = useRef(null);
  const headerLogoRef = useRef(null);
  const offLogoRef = useRef(null);
  const [logoFlight, setLogoFlight] = useState(null);
  const navigate = (next) => {
    const order = ['home', 'modes', 'more'];
    if (next === tab) return;
    setPageAnim(p => ({ key: p.key + 1, direction: order.indexOf(next) > order.indexOf(tab) ? 'right' : 'left' }));
    setTab(next); setModeDetail(null);
  };
  const [modeDetail, setModeDetail] = useState(null);
  const [data, setData] = useState(null);
  const [intensity, setIntensity] = useState(0);
  const [pending, setPending] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [timerChoice, setTimerChoice] = useState(25);
  const [sleepChoice, setSleepChoice] = useState(30);
  const [smartThresholdBusy, setSmartThresholdBusy] = useState(false);
  const [smartThresholdValue, setSmartThresholdValue] = useState(40);
  const smartThresholdRef = useRef(40);
  const smartThresholdEditing = useRef(false);
  const [sleepStarted, setSleepStarted] = useState(false);
  const sleepChoiceInitialized = useRef(false);
  const [connection, setConnection] = useState('connecting');
  const [legacyConfig, setLegacyConfig] = useState(DEFAULT_CONFIG);
  const [legacyAudio, setLegacyAudio] = useState(DEFAULT_AUDIO);
  const lastEdit = useRef(0);
  const strengthTimeout = useRef(null);
  const requestBusy = useRef(false);
  const errorsInRow = useRef(0);
  const phone = usePhoneLevel();
  const comparison = usePhoneComparison(phone.db, phone.active);
  const flash = useCallback(value => { const text = typeof value === 'string' ? value : userFacingError(value); setMessage(/failed to fetch|networkerror|load failed/i.test(text) ? 'Reconnect your phone to AuraBubble.' : text); }, []);
  const refresh = useCallback(async () => {
    if (requestBusy.current) return null;
    requestBusy.current = true;
    try {
      // IMPORTANT: no Promise.all with /api/config; a temporary config/auth
      // failure must not invalidate a perfectly good live device status.
      const s = await api('/api/v14/status');
      errorsInRow.current = 0;
      setConnection('online');
      setData(s);
      if (Date.now() - lastEdit.current > 1100) setIntensity(s.intensity ?? 0);
      setLegacyAudio(a => ({ ...a, ...s.audio }));
      return s;
    } catch (e) {
      errorsInRow.current += 1;
      if (errorsInRow.current >= 2) setConnection('offline');
      throw e;
    } finally { requestBusy.current = false; }
  }, []);
  useEffect(() => {
    refresh().catch(() => { });
    const id = setInterval(() => refresh().catch(() => { }), 1200);
    const whenVisible = () => { if (document.visibilityState === 'visible') refresh().catch(() => { }); };
    document.addEventListener('visibilitychange', whenVisible);
    return () => { clearInterval(id); clearTimeout(strengthTimeout.current); document.removeEventListener('visibilitychange', whenVisible); };
  }, [refresh]);
  useEffect(() => {
    if (tab === 'admin') api('/api/config').then(setLegacyConfig).catch(() => { });
  }, [tab]);
  useEffect(() => {
    if (data?.sleep_fade_minutes && !sleepChoiceInitialized.current) {
      setSleepChoice(data.sleep_fade_minutes);
      sleepChoiceInitialized.current = true;
    }
    if (data?.timer_running && data?.mode === 'sleep') setSleepStarted(true);
  }, [data?.sleep_fade_minutes, data?.timer_running, data?.mode]);
  useEffect(() => {
    if (!message) return;
    const id = setTimeout(() => setMessage(''), 4800);
    return () => clearTimeout(id);
  }, [message]);
  useEffect(() => {
    if (!smartThresholdBusy && !smartThresholdEditing.current && Number.isFinite(Number(data?.smart?.threshold_db))) {
      const t = Math.round(Number(data.smart.threshold_db));
      smartThresholdRef.current = t; setSmartThresholdValue(t);
    }
  }, [data?.smart?.threshold_db, smartThresholdBusy]);
  const adjustSmartThreshold = (delta) => {
    if (smartThresholdBusy || connection === 'offline' || current !== 'smart') return;
    const value = Math.max(35, Math.min(90, smartThresholdRef.current + delta));
    if (value === smartThresholdRef.current) return;
    smartThresholdEditing.current = true;
    smartThresholdRef.current = value;
    setSmartThresholdValue(value);
  };
  const saveSmartThreshold = async () => {
    if (!smartThresholdEditing.current || smartThresholdBusy) return;
    const value = smartThresholdRef.current;
    setSmartThresholdBusy(true);
    try {
      // Store the final value persistently on the Raspberry Pi, once per press.
      const result = await api('/api/v15/smart/threshold', { method: 'POST', body: { threshold_db: value } });
      const saved = Math.round(result.threshold_db);
      smartThresholdRef.current = saved; setSmartThresholdValue(saved);
      await refresh().catch(() => { });
    } catch (e) {
      flash(userFacingError(e));
      await refresh().catch(() => { });
    } finally {
      smartThresholdEditing.current = false;
      setSmartThresholdBusy(false);
    }
  };
  const perform = async (path, body) => {
    try { const result = await api(path, { method: 'POST', body }); await refresh().catch(() => { }); return result; }
    catch (e) { flash(userFacingError(e)); await refresh().catch(() => { }); throw e; }
  };
  function ask(type, then) { setPending({ type, then }); }
  async function confirm() {
    if (!pending) return;
    setBusy(true);
    try {
      const { type, then } = pending;
      const ack = await api('/api/v14/consent/ack', { method: 'POST', body: { kind: type, version: CONSENT[type].version, understood: true } });
      await then(ack.permit); setPending(null);
    } catch (e) { flash(userFacingError(e)); setPending(null); }
    finally { setBusy(false); }
  }
  const closePending = useCallback(() => setPending(null), []);
  const selectMode = (key) => {
    const done = () => { setModeDetail(key); };
    if (key === 'smart') return ask('automatic', permit => perform('/api/v14/mode', { mode: key, permit }).then(done));
    if (key === 'privacy') return ask('privacy', permit => perform('/api/v14/mode', { mode: key, permit }).then(done));
    perform('/api/v14/mode', { mode: key }).then(done).catch(() => { });
  };
  function setValue(v) {
    if (!data || connection === 'offline' || data.amplifier_on === false || (data.amplifier_on === null && data.gpio?.enabled)) return;
    lastEdit.current = Date.now(); setIntensity(v); clearTimeout(strengthTimeout.current);
    strengthTimeout.current = setTimeout(() => perform('/api/v14/intensity', { value: v }).catch(() => { }), 120);
  }
  function toggleAnti() {
    if (!data || connection === 'offline' || data.amplifier_on === false || (data.amplifier_on === null && data.gpio?.enabled)) return;
    clearTimeout(strengthTimeout.current);
    lastEdit.current = 0;
    perform('/api/v14/anti/toggle').catch(() => { });
  }
  const current = (data?.mode === 'monitor' ? 'custom' : data?.mode) || 'custom';
  const activeMode = USER_MODES.find(v => v[0] === current);
  const gpio = data?.gpio || {};
  const battery = data?.battery;
  const batteryText = battery?.available && typeof battery.percentage === 'number' ? `${Math.round(battery.percentage)}%` : '—';
  const amplifierOff = data?.amplifier_on === false;
  const amplifierOn = data?.amplifier_on === true;
  const ampUnknown = !amplifierOff && !amplifierOn;
  const ampDisabled = !data || amplifierOff || (ampUnknown && gpio.enabled) || connection === 'offline';
  const remaining = data?.timer_remaining ?? 1500;
  const selectNoise = (sound) => perform('/api/v14/noise/select', { mode: current, sound }).catch(() => { });
  const meterSegments = phone.db === null ? 0 : Math.max(0, Math.min(10, Math.round((phone.db + 70) / 5.5)));
  const showPowerOverlay = amplifierOff && connection === 'online' && tab !== 'admin';
  useLayoutEffect(() => {
    // Both logos remain in the DOM. Measure actual positions rather than
    // guessing pixels: browser bars, desktop widths and mobile safe areas vary.
    if (logoFlightPrev.current === null) { logoFlightPrev.current = showPowerOverlay; return; }
    if (logoFlightPrev.current === showPowerOverlay) return;
    const from = logoFlightPrev.current ? offLogoRef.current : headerLogoRef.current;
    const to = showPowerOverlay ? offLogoRef.current : headerLogoRef.current;
    const shell = shellRef.current;
    logoFlightPrev.current = showPowerOverlay;
    if (!from || !to || !shell) return;
    const a = from.getBoundingClientRect(), b = to.getBoundingClientRect(), base = shell.getBoundingClientRect();
    if (!a.width || !b.width) return;
    setLogoFlight({
      left: a.left - base.left, top: a.top - base.top, width: a.width, height: a.height,
      dx: b.left - a.left, dy: b.top - a.top, sx: b.width / a.width, sy: b.height / a.height
    });
    const id = setTimeout(() => setLogoFlight(null), 590);
    return () => clearTimeout(id);
  }, [showPowerOverlay]);
  return <div ref={shellRef} className={'abui-shell' + (logoFlight ? ' ab-logo-moving' : '')} style={{ '--aura-depth': String(intensity / 100), '--aura-opacity': String(.35 + intensity / 100 * .65) }}>
    <header className="abui-header">
      <button type="button" className="abui-brand" title="AuraBubble" aria-label="AuraBubble" onClick={() => navigate('home')}>
        <AuraWordmark dark={dark} imgRef={headerLogoRef} />
      </button>
      <div className="ab-header-right">
        {amplifierOn && <span className="ab-connected" title="Amplifier on" aria-label="Amplifier on"><span /></span>}
        <div className="abui-battery" title={battery?.available ? 'Battery level' : 'Battery sensor unavailable'}><BatteryLevel percentage={battery?.available ? battery.percentage : null} />{battery?.available && <span>{batteryText}</span>}</div>
      </div>
    </header>
    <main className={'abui-main' + (tab === 'admin' ? ' abui-main-admin' : (tab === 'modes' || tab === 'more') ? ' abui-main-scrollable' : '')}>
      {connection === 'offline' && <div className="ab-connection-notice" role="status"><Icon name="wifi" size={19} /><span>Reconnect your phone to AuraBubble</span><button type="button" onClick={() => refresh().catch(() => { })}>Retry</button></div>}
      {tab === 'home' && <div key={pageAnim.key} className={'abui-page abui-boxpage ab-animated-page ab-slide-' + pageAnim.direction}>
        <div className="ab-home-heading"><span>Home</span><span className="ab-home-mode">{activeMode?.[1] || 'Monitor'}</span></div>
        {ampUnknown && gpio.enabled && <div className="ab-quiet-note" role="status">Power status unavailable</div>}
        <section className="abui-main-card" aria-label="Anti-noise intensity">
          <div className="abui-card-top"><span>ANTI-NOISE</span></div>
          <IntensityDial value={intensity} onChange={setValue} onToggle={toggleAnti} disabled={ampDisabled} />
        </section>
        <section className="abui-phone" aria-label="Phone microphone">
          <div className="abui-phone-header"><div className="abui-phone-icon"><Icon name="mic" size={21} /></div><div className="abui-phone-copy"><strong>Phone microphone</strong><small>{phone.active && phone.db !== null ? `${phone.db} dBFS` : 'Relative sound level'}</small></div>
            <button type="button" className={'abui-phone-switch ' + (phone.active ? 'active' : '')} onClick={phone.toggle} aria-pressed={phone.active}>{phone.active ? 'Stop' : 'Measure'}</button>
          </div>
          <div className="abui-levels" role="meter" aria-label="Relative microphone level" aria-valuemin={0} aria-valuemax={10} aria-valuenow={meterSegments}>
            {Array.from({ length: 10 }, (_, i) => <span key={i} className={i < meterSegments ? 'lit' : ''} />)}
          </div>
          {phone.error && <p className="abui-note" role="alert">{phone.error}</p>}
          {phone.active && <div className="ab-comparison">
            {comparison.phase === 'idle' && <button type="button" onClick={comparison.start}>Compare 5 s baseline</button>}
            {(comparison.phase === 'baseline' || comparison.phase === 'with-anti') && <div className="ab-comparison-progress"><span style={{ width: comparison.progress + '%' }} /></div>}
            {comparison.phase === 'baseline' && <small>Measuring baseline • keep anti-noise OFF</small>}
            {comparison.phase === 'ready' && <button type="button" onClick={comparison.next}>Turn anti-noise ON, then measure 5 s</button>}
            {comparison.phase === 'with-anti' && <small>Measuring with anti-noise • keep the phone still</small>}
            {comparison.phase === 'done' && <>
              <div className="ab-compare-result"><strong>{comparison.difference > 0 ? '+' : ''}{comparison.difference?.toFixed(1)} dB</strong><span>Relative phone-mic level difference</span></div>
              <div className="ab-compare-range" role="meter" aria-valuemin={0} aria-valuemax={5} aria-valuenow={Math.max(0, Math.min(5, comparison.difference || 0))}>
                <span style={{ width: Math.max(0, Math.min(100, (comparison.difference || 0) / 5 * 100)) + '%' }} /></div>
              <small>0–5 dB magnified. Not a calibrated ANC measurement.</small>
              <button type="button" onClick={comparison.start}>Repeat comparison</button>
            </>}
          </div>}
        </section>
        <NoiseChoices noise={data?.noise} onSelect={selectNoise} disabled={ampDisabled} />
        {data?.timer_running && ['sleep', 'work', 'focus'].includes(current) && <div className="ab-home-timer"><Icon name="circle" size={16} /><span>{current === 'sleep' ? 'Sleep' : 'Pomodoro'} · {String(Math.floor(remaining / 60)).padStart(2, '0')}:{String(remaining % 60).padStart(2, '0')} remaining</span></div>}
      </div>}
      {tab === 'modes' && <div key={pageAnim.key + '-' + (modeDetail || 'list')} className={'abui-page abui-modepage ab-animated-page ab-slide-' + pageAnim.direction + (modeDetail ? ' ab-mode-detail' : '')}>
        {!modeDetail && <><h1>Modes</h1><div className="abui-mode-list">{USER_MODES.map(([key, label, detail, icon]) => <button type="button" key={key} onClick={() => selectMode(key)} className={'abui-mode ' + (current === key ? 'selected' : '')}>
          <span className="abui-mode-icon"><Icon name={icon} size={21} /></span><span><strong>{label}</strong><small>{detail}</small></span><span className="abui-mode-check">{current === key ? <Icon name="check" size={20} /> : <Icon name="chevron" size={18} />}</span>
        </button>)}</div></>}
        {modeDetail && <>
          <button type="button" className="abui-subback" onClick={() => setModeDetail(null)}><Icon name="arrow" size={18} /> Modes</button>
          <h1>{USER_MODES.find(x => x[0] === modeDetail)?.[1] || modeDetail}</h1>
          <NoiseChoices noise={data?.noise} onSelect={selectNoise} disabled={ampDisabled} />
          {modeDetail === 'smart' && <section className="abui-extra ab-smart-mode">
            <div className="ab-smart-hero">
              <h2>Internal microphone</h2>
              <p className="abui-note">Smart estimates anti-noise from AuraBubble's own microphone, not the phone microphone.</p>
            </div>
            <div className="ab-smart-status-grid" aria-label="Smart status">
              <div><span>Reference</span><strong>{data?.microphone_anc_enabled ? 'Internal mic active' : 'Direct / standby'}</strong></div>
              <div><span>Automatic</span><strong>{data?.automatic_anc_enabled ? 'Armed' : 'Off'}</strong></div>
            </div>
            <button type="button" className="abui-action" disabled={ampDisabled} onClick={() => data?.microphone_anc_enabled ? perform('/api/v14/microphone-anc', { enabled: false }).catch(() => { }) : ask('automatic', permit => perform('/api/v14/microphone-anc', { enabled: true, permit }))}>
              {data?.microphone_anc_enabled ? 'Stop Smart ANC' : 'Start Smart ANC'}
            </button>
            <div className="ab-smart-card">
              <Switch checked={!!data?.automatic_anc_enabled} icon="mic" label="Automatic activation" desc="Start when the calibrated sound level reaches the threshold"
                onChange={enabled => enabled ? ask('automatic', permit => perform('/api/v14/smart/auto', { enabled: true, permit })) : perform('/api/v14/smart/auto', { enabled: false }).catch(() => { })} />
              <div className="ab-smart-threshold" role="group" aria-label="Smart automatic activation threshold">
                <span className="ab-smart-threshold-label">Activation threshold</span>
                <div className="ab-stepper">
                  <HoldStepButton direction={-1} onStep={adjustSmartThreshold} onCommit={saveSmartThreshold} disabled={smartThresholdBusy || connection === 'offline'} />
                  <output aria-label="Smart threshold in decibels">{smartThresholdValue}<small> dB</small></output>
                  <HoldStepButton direction={1} onStep={adjustSmartThreshold} onCommit={saveSmartThreshold} disabled={smartThresholdBusy || connection === 'offline'} />
                </div>
              </div>
              {!data?.smart?.calibrated && <p className="abui-note">Calibrate the internal microphone in Admin before automatic activation is effective.</p>}
            </div>
          </section>}
          {modeDetail === 'sleep' && <section className="abui-extra">
            <h2>Sleep fade-out</h2>
            <div className="abui-timer-choices" role="group" aria-label="Fade duration">{[30, 45].map(n => <button type="button" key={n} className={sleepChoice === n ? 'active' : ''} onClick={async () => {
              setSleepChoice(n);
              if (sleepStarted) {
                try { await perform('/api/v14/timer/control', { action: 'reset' }); setSleepStarted(false); } catch (_) { }
              }
            }}>{n} min</button>)}</div>
            <button className="abui-action" type="button" disabled={ampDisabled || connection === 'offline'} onClick={async () => {
              try {
                if (sleepStarted) { await perform('/api/v14/timer/control', { action: 'reset' }); setSleepStarted(false); }
                else { await perform('/api/v14/sleep-fade', { minutes: sleepChoice }); await perform('/api/v14/timer/start', { seconds: sleepChoice * 60 }); setSleepStarted(true); }
              } catch (_) { /* toast already shown by perform */ }
            }}>{sleepStarted ? 'Reset' : `Start ${sleepChoice}-minute timer`}</button>
            {data?.timer_running && <div className="abui-note">{Math.ceil(remaining / 60)} min remaining</div>}
          </section>}
          {(modeDetail === 'focus' || modeDetail === 'work') && <section className="abui-extra">
            <h2>Pomodoro</h2>
            <div className="abui-time">{String(Math.floor(remaining / 60)).padStart(2, '0')}:{String(remaining % 60).padStart(2, '0')}</div>
            <div className="abui-timer-choices">{[25, 50].map(n => <button type="button" key={n} className={timerChoice === n ? 'active' : ''} onClick={() => setTimerChoice(n)}>{n} min</button>)}</div>
            <div className="abui-timer-actions"><button onClick={() => perform('/api/v14/timer/start', { seconds: timerChoice * 60 }).catch(() => { })}>Start</button><button onClick={() => perform('/api/v14/timer/control', { action: data?.timer_running ? 'pause' : 'resume' }).catch(() => { })}>{data?.timer_running ? 'Pause' : 'Resume'}</button><button onClick={() => perform('/api/v14/timer/control', { action: 'extend' }).catch(() => { })}>+15 min</button><button onClick={() => perform('/api/v14/timer/control', { action: 'reset' }).catch(() => { })}>Reset</button></div>
          </section>}
        </>}
      </div>}
      {tab === 'more' && <div key={pageAnim.key} className={'abui-page abui-morepage ab-animated-page ab-slide-' + pageAnim.direction}><h1>More</h1>
        <section className="abui-info-card ab-theme-choice" aria-label="Appearance preferences">
          <h2>Appearance</h2>
          <div className="ab-theme-options" role="group" aria-label="App theme">
            {[['auto', 'System'], ['light', 'Light'], ['dark', 'Dark']].map(([v, label]) =>
              <button key={v} type="button" className={themeSetting === v ? 'active' : ''} aria-pressed={themeSetting === v} onClick={() => chooseTheme(v)}>{label}</button>)}
          </div>
        </section>
        <section className="abui-info-card"><h2>Device</h2>
          <div className="abui-data-row"><span>Amplifier</span><strong>{amplifierOn ? 'On' : amplifierOff ? 'Off' : 'Not detected'}</strong></div>
          <div className="abui-data-row"><span>Buttons</span><strong>{gpio.available ? 'Ready' : 'Unavailable'}</strong></div>
          <div className="abui-data-row"><span>Battery</span><strong>{battery?.available ? batteryText : 'Sensor unavailable'}</strong></div>
        </section>

      </div>}
      {tab === 'admin' && <div className="abui-admin-page"><button type="button" className="abui-back" onClick={() => setTab('home')}>← Home</button><AdminPanel api={api} audio={legacyAudio} config={legacyConfig} refresh={refresh} setAudio={setLegacyAudio} setConfig={setLegacyConfig} onExit={() => setTab('home')} showError={flash} /></div>}
    </main>
    {tab === 'home' && data?.disturbance?.active && <div className="ab-disturbance-status" role="status"><span>Disturbance</span><strong>{data.disturbance.label}</strong></div>}
    {tab !== 'admin' && <nav className="abui-nav" aria-label="Main navigation">{[['home', 'Home', 'home'], ['modes', 'Modes', 'modes'], ['more', 'More', 'more']].map(([key, label, icon]) => <button key={key} type="button" onClick={() => navigate(key)} className={tab === key ? 'active' : ''}><span className="abui-nav-icon"><Icon name={icon} size={22} /></span><small>{label}</small></button>)}</nav>}
    {logoFlight && <div className="ab-logo-flight is-moving" aria-hidden="true"
      style={{
        left: logoFlight.left, top: logoFlight.top, width: logoFlight.width, height: logoFlight.height,
        '--ab-flight-dx': `${logoFlight.dx}px`, '--ab-flight-dy': `${logoFlight.dy}px`,
        '--ab-flight-sx': logoFlight.sx, '--ab-flight-sy': logoFlight.sy
      }}>
      <AuraWordmark dark={dark} className="ab-logo-flight-wordmark" />
    </div>}
    <div className={'ab-power-overlay ' + (showPowerOverlay ? 'active' : '')} aria-hidden={!showPowerOverlay}>
      <PowerOffScene online={connection === 'online'} dark={dark} logoRef={offLogoRef} />
    </div>
    {pending && <ConsentDialog type={pending.type} onCancel={closePending} onUnderstood={confirm} busy={busy} />}
    {message && <button type="button" className="abui-message" role="alert" onClick={() => setMessage('')}>{message} <span>×</span></button>}
  </div>;
}
