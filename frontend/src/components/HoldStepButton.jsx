import React, { useEffect, useRef } from 'react';

/** Accessible hold-to-repeat threshold control; commit on release. */
export default function HoldStepButton({ direction, onStep, onCommit, disabled = false }) {
  const timers = useRef({ delay: null, repeat: null, active: false });
  const commitRef = useRef(onCommit);
  commitRef.current = onCommit;
  const clearTimers = () => {
    clearTimeout(timers.current.delay);
    clearInterval(timers.current.repeat);
    timers.current.delay = null;
    timers.current.repeat = null;
  };
  useEffect(() => () => {
    const wasActive = timers.current.active;
    timers.current.active = false;
    clearTimeout(timers.current.delay);
    clearInterval(timers.current.repeat);
    if (wasActive) commitRef.current();
  }, []);
  const start = event => {
    if (disabled || timers.current.active || (event.pointerType === 'mouse' && event.button !== 0)) return;
    event.preventDefault();
    try { event.currentTarget.setPointerCapture(event.pointerId); } catch (_) { }
    timers.current.active = true;
    onStep(direction);
    timers.current.delay = setTimeout(() => {
      onStep(direction);
      timers.current.repeat = setInterval(() => onStep(direction), 100);
    }, 500);
  };
  const stop = () => {
    if (!timers.current.active) return;
    timers.current.active = false;
    clearTimers();
    onCommit();
  };
  const stopRef = useRef(stop);
  stopRef.current = stop;
  useEffect(() => {
    const onBlur = () => stopRef.current();
    const onVisibility = () => { if (document.hidden) stopRef.current(); };
    window.addEventListener('blur', onBlur);
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      window.removeEventListener('blur', onBlur);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, []);
  return <button type="button" disabled={disabled}
    aria-label={direction > 0 ? 'Increase threshold by 1 decibel' : 'Decrease threshold by 1 decibel'}
    onPointerDown={start} onPointerUp={stop} onPointerCancel={stop}
    onLostPointerCapture={stop} onContextMenu={event => event.preventDefault()}
    onClick={event => {
      // Keyboard-generated clicks have detail=0; pointer presses were handled above.
      if (event.detail === 0 && !disabled) { onStep(direction); onCommit(); }
    }}>{direction > 0 ? '+' : '−'}</button>;
}
