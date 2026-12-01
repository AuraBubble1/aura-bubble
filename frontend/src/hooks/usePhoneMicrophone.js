import { useEffect, useRef, useState } from 'react';

/** Phone-only acoustic level and comparison hooks (not Smart ANC input). */
export function usePhoneLevel() {
  const [db, setDb] = useState(null);
  const [error, setError] = useState('');
  const [active, setActive] = useState(false);
  const worker = useRef(null);
  const stop = () => {
    if (worker.current) { cancelAnimationFrame(worker.current.raf); worker.current.stream.getTracks().forEach(t => t.stop()); worker.current.ctx.close().catch(() => { }); worker.current = null; }
    setActive(false); setDb(null);
  };
  useEffect(() => () => { if (worker.current) { cancelAnimationFrame(worker.current.raf); worker.current.stream.getTracks().forEach(t => t.stop()); worker.current.ctx.close().catch(() => { }); worker.current = null; } }, []);
  const toggle = async () => {
    if (worker.current) { stop(); return; }
    setError('');
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) { setError('Connect via trusted HTTPS to use the phone microphone.'); return; }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, autoGainControl: false, noiseSuppression: false } });
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const analyser = ctx.createAnalyser(); analyser.fftSize = 2048;
      ctx.createMediaStreamSource(stream).connect(analyser);
      const values = new Float32Array(analyser.fftSize);
      const job = { stream, ctx, raf: 0, last: 0 }; worker.current = job; setActive(true);
      const loop = (now) => {
        if (now - job.last > 220) {
          analyser.getFloatTimeDomainData(values);
          let sum = 0; for (let i = 0; i < values.length; i++)sum += values[i] * values[i];
          setDb(Math.round(10 * Math.log10(Math.max(1e-12, sum / values.length)) * 10) / 10);
          job.last = now;
        }
        job.raf = requestAnimationFrame(loop);
      };
      job.raf = requestAnimationFrame(loop);
    } catch (e) { setError(e.name === 'NotAllowedError' ? 'Microphone permission was not granted.' : 'Phone microphone unavailable.'); }
  };
  return { db, error, toggle, active };
}
export function usePhoneComparison(db, active) {
  const [phase, setPhase] = useState('idle');
  const [baseline, setBaseline] = useState(null);
  const [result, setResult] = useState(null);
  const [progress, setProgress] = useState(0);
  const samples = useRef([]);
  useEffect(() => {
    if (!active) { setPhase('idle'); setProgress(0); return; }
    if ((phase === 'baseline' || phase === 'with-anti') && typeof db === 'number' && Number.isFinite(db)) samples.current.push(db);
  }, [db, phase, active]);
  useEffect(() => {
    if (!active || !['baseline', 'with-anti'].includes(phase)) return;
    const start = Date.now();
    const id = setInterval(() => {
      const elapsed = Date.now() - start;
      setProgress(Math.min(100, elapsed / 50));
      if (elapsed >= 5000) {
        clearInterval(id);
        const readings = samples.current;
        const avg = readings.length ? readings.reduce((a, b) => a + b, 0) / readings.length : null;
        if (phase === 'baseline') {
          setBaseline(avg); setPhase('ready');
        } else {
          setResult(avg); setPhase('done');
        }
      }
    }, 100);
    return () => clearInterval(id);
  }, [phase, active]);
  const start = () => { samples.current = []; setResult(null); setBaseline(null); setProgress(0); setPhase('baseline'); };
  const next = () => { if (baseline === null) return; samples.current = []; setProgress(0); setPhase('with-anti'); };
  const difference = baseline === null || result === null ? null : Math.round((baseline - result) * 10) / 10;
  return { phase, baseline, result, progress, difference, start, next };
}
