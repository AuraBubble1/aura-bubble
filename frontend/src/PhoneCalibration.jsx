import React, { useEffect, useRef, useState } from 'react';

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
function median(values) { const s = [...values].sort((a, b) => a - b); return s[Math.floor(s.length / 2)]; }

/** Browser microphone meter with processing explicitly requested off.
 * DSP in the browser is a measurement FILTER ONLY; it never controls individual PCM samples.
 */
export default function PhoneCalibration({ api, config, onRefresh }) {
  const holder = useRef(null);
  const cancelling = useRef(false);
  const [active, setActive] = useState(false);
  const [working, setWorking] = useState(false);
  const [reading, setReading] = useState(null);
  const [target, setTarget] = useState(100);
  const [notice, setNotice] = useState('Place the phone at the intended listening position.');
  const [result, setResult] = useState(null);
  const [settings, setSettings] = useState(null);

  async function start() {
    if (holder.current) return;
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('Use HTTPS to access the phone microphone.');
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 }, video: false });
    const track = stream.getAudioTracks()[0];
    const actual = track.getSettings();
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const context = new Ctx();
    try {
      const source = context.createMediaStreamSource(stream);
      const hp = context.createBiquadFilter(); hp.type = 'highpass'; hp.frequency.value = 50;
      const lp = context.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = 400;
      const band = context.createBiquadFilter(); band.type = 'bandpass'; band.frequency.value = target; band.Q.value = Math.max(1, target / 30);
      const analyser = context.createAnalyser(); analyser.fftSize = 4096; analyser.smoothingTimeConstant = 0;
      const silence = context.createGain(); silence.gain.value = 0;
      source.connect(hp); hp.connect(lp); lp.connect(band); band.connect(analyser); analyser.connect(silence); silence.connect(context.destination);
      await context.resume();
      holder.current = { stream, context, track, analyser, band };
      setSettings(actual); setActive(true);
      if (['autoGainControl', 'echoCancellation', 'noiseSuppression'].some(k => actual[k] === true)) {
        setNotice('Warning: your browser still has audio processing enabled. Verified calibration is blocked.');
      } else if (['autoGainControl', 'echoCancellation', 'noiseSuppression'].some(k => actual[k] !== false)) {
        setNotice('Warning: some browser audio-processing settings are not reported. Verified calibration is blocked.');
      } else setNotice('Phone microphone active. Digital readings are dBFS, not calibrated dB SPL.');
    } catch (e) { track.stop(); await context.close(); throw e; }
  }
  async function stop() {
    cancelling.current = true;
    const entry = holder.current; holder.current = null;
    if (entry) { entry.stream.getTracks().forEach(t => t.stop()); await entry.context.close(); }
    setActive(false);
  }
  useEffect(() => () => { const v = holder.current; holder.current = null; if (v) { v.stream.getTracks().forEach(t => t.stop()); v.context.close(); } }, []);
  async function collect(frames = 9) {
    const obj = holder.current;
    if (!obj) throw new Error('Phone microphone is not active.');
    const signal = new Float32Array(obj.analyser.fftSize);
    const measurements = [];
    for (let i = 0; i < frames; i++) {
      if (cancelling.current || holder.current !== obj) throw new Error('Calibration cancelled.');
      await sleep(155);
      obj.analyser.getFloatTimeDomainData(signal);
      let energy = 0;
      for (const sample of signal) energy += sample * sample;
      measurements.push(20 * Math.log10(Math.max(1e-8, Math.sqrt(energy / signal.length))));
    }
    const measured = median(measurements);
    setReading(measured);
    return measured;
  }
  async function microphonePatch(patch) {
    await api('/api/v14/admin/smart', { method: 'PATCH', body: patch });
    // Allow capture, IPC loading, 80ms fade and phone browser buffering.
    await sleep(680);
  }
  async function calibrate() {
    setResult(null); setWorking(true); cancelling.current = false;
    const initial = { phase_deg: config?.mic?.phase_deg ?? 180, gain: config?.mic?.gain ?? 12 };
    let accepted = false;
    let changed = false;
    try {
      if (!holder.current) await start();
      if (['autoGainControl', 'echoCancellation', 'noiseSuppression'].some(k => holder.current.track.getSettings()[k] !== false)) {
        throw new Error('The browser does not confirm that AGC, echo cancellation and noise suppression are all disabled. Cannot verify a reduction.');
      }
      if (!config?.mic?.enabled) throw new Error('Start Smart ANC in the Smart mode first.');
      if (!config?.microphone?.available) throw new Error('Internal microphone has no valid recent capture.');
      if (!config?.engine_status?.running) throw new Error('Start the continuous audio output first.');
      if (config?.modes?.[config.selected_mode]?.sound !== 'off') throw new Error('Set this mode soundscape to Off before ANC calibration.');
      holder.current.band.frequency.value = target;
      await microphonePatch({ gain: 0 });
      changed = true;
      setNotice('Measuring reference level with anti-signal OFF…');
      const baseline = await collect();
      const trialGain = Math.max(4, Math.min(30, initial.gain || 12));
      let best = { db: Infinity, phase: initial.phase_deg, gain: trialGain };
      await microphonePatch({ gain: trialGain });
      for (const phase of [0, 45, 90, 135, 180, 225, 270, 315]) {
        setNotice(`Testing reference phase ${phase}°…`);
        await microphonePatch({ phase_deg: phase });
        const db = await collect(7);
        if (db < best.db) best = { db, phase, gain: trialGain };
      }
      for (const gain of [Math.max(3, trialGain / 2), Math.min(60, trialGain * 1.5), Math.min(80, trialGain * 2)]) {
        setNotice(`Checking output gain ${gain.toFixed(0)}×…`);
        await microphonePatch({ phase_deg: best.phase, gain });
        const db = await collect(7);
        if (db < best.db) best = { db, phase: best.phase, gain };
      }
      await microphonePatch({ gain: 0 });
      setNotice('Rechecking the disturbance baseline…');
      const baselineAgain = await collect();
      if (Math.abs(baselineAgain - baseline) > 1.2) throw new Error('Disturbance was unstable. No result was accepted.');
      await microphonePatch({ phase_deg: best.phase, gain: best.gain });
      setNotice('Confirming the best result at the fixed phone position…');
      const verification = await collect(12);
      // Holdout A/B repeat: the first winning candidate was selected from many
      // probes and must not be accepted on a single possibly lucky B window.
      await microphonePatch({ gain: 0 });
      setNotice('Second ANC-off verification (independent baseline)…');
      const baselineThird = await collect(12);
      if (Math.abs(baselineThird - baselineAgain) > 1.2 || Math.abs(baselineThird - baseline) > 1.2) {
        throw new Error('Baseline drifted between verification passes. Previous settings restored.');
      }
      await microphonePatch({ phase_deg: best.phase, gain: best.gain });
      setNotice('Second ANC-on verification at the same phone position…');
      const verificationAgain = await collect(12);
      const reduction = Math.min(baseline, baselineAgain, baselineThird) - Math.max(verification, verificationAgain);
      if (reduction < 1.5) throw new Error('Two repeat A/B checks did not confirm at least 1.5 dB reduction. Previous settings restored.');
      accepted = true;
      const item = {
        reduction: Math.round(reduction * 10) / 10, frequency: target,
        phase: best.phase, gain: best.gain, when: new Date().toLocaleString(), reference_dbfs: Math.round(Math.min(baseline, baselineAgain, baselineThird) * 10) / 10,
        anc_dbfs: Math.round(Math.max(verification, verificationAgain) * 10) / 10
      };
      setResult(item);
      setNotice('Measured improvement at this phone position only. Moving the phone or source invalidates this result.');
      await onRefresh();
    } catch (e) { setNotice(e.message || 'Calibration failed.'); }
    finally {
      if (changed && !accepted) { try { await microphonePatch(initial); } catch (e) { setNotice(`Settings could not be restored automatically: ${e.message}`); } }
      setWorking(false);
    }
  }
  return <section className="aura-calibrator">
    <h3>Phone-position ANC verification</h3>
    <p>The phone measures a narrow frequency band at the listening position. Samples are compared after every output change; this is not sample-synchronous FxLMS.</p>
    <label className="aura-admin-field">Target frequency (Hz)
      <input type="number" min="50" max="400" step="1" value={target} disabled={working} onChange={e => { setTarget(Math.max(50, Math.min(400, Number(e.target.value) || 100))); setResult(null); }} /></label>
    <div className="aura-calibration-controls"><button type="button" className="aura-secondary-button" disabled={working} onClick={() => start().catch(e => setNotice(e.message))}>{active ? 'Microphone ready' : 'Enable phone mic'}</button>
      <button type="button" className="aura-secondary-button" onClick={() => stop()} disabled={!active || working}>Disconnect</button></div>
    <button type="button" className="play-button" disabled={working} onClick={calibrate}>{working ? 'Calibrating…' : 'Measure and optimize'}</button>
    <p role="status">{notice}</p>
    <p className="aura-admin-reading">Phone reading: {reading === null ? '—' : `${reading.toFixed(1)} dBFS`} {settings?.sampleRate ? `· ${settings.sampleRate} Hz` : ''}</p>
    {result && <div className="aura-measured-result"><strong>{result.reduction.toFixed(1)} dB measured reduction</strong>
      <small>{result.frequency} Hz · {result.when}</small>
      <small>Conservative A/B: ANC off {result.reference_dbfs} dBFS / ANC on {result.anc_dbfs} dBFS</small></div>}
  </section>;
}
