import React, { useRef } from 'react';
import Icon from './Icon.jsx';

/** Shared device controls. All hardware changes are sent by the parent. */
export function BatteryLevel({ percentage }) {
  const valid = typeof percentage === 'number' && Number.isFinite(percentage);
  const p = valid ? Math.max(0, Math.min(100, percentage)) : 0;
  return <svg viewBox="0 0 27 16" width="26" height="17" aria-hidden="true" className="ab-battery-graphic">
    <rect x="1" y="2" width="22" height="12" rx="2.7" fill="none" stroke="currentColor" strokeWidth="1.55" />
    <rect x="24.1" y="5.8" width="2" height="4.4" rx=".8" fill="currentColor" opacity=".75" />
    <rect x="3.3" y="4.2" width={17.4 * p / 100} height="7.6" rx="1.3" fill="currentColor" className="ab-battery-fill" />
  </svg>;
}

export function NoiseChoices({ noise, onSelect, disabled = false, compact = false }) {
  const options = noise?.options || [];
  if (options.length <= 1) return null;
  return <div className={'ab-noise-section ' + (compact ? 'compact' : '')}>
    <div className="ab-noise-heading">NOISE <span>{noise?.selected === 'off' || !noise?.selected ? 'Off' : options.find(o => o.key === noise.selected)?.label || 'Off'}</span></div>
    <div className="ab-noise-options" role="group" aria-label="Sound options">
      {options.map(item => <button key={item.key} type="button" disabled={disabled} className={noise?.selected === item.key ? 'active' : ''}
        aria-pressed={noise?.selected === item.key} onClick={() => onSelect(item.key)}>
        <strong>{item.key === 'off' ? 'OFF' : item.label.replace(' Noise', '')}</strong>
        {item.key !== 'off' && <small>{item.frequency}</small>}
      </button>)}
    </div>
  </div>;
}

export function Range({ label, value, min, max, step = 1, suffix = '', onChange, id, ariaLabel }) {
  const pct = ((value - min) / (max - min)) * 100;
  return <div className="range-group">
    <div className="range-label"><label htmlFor={id}>{label}</label><output htmlFor={id}>{value}{suffix}</output></div>
    <input id={id} aria-label={ariaLabel || label} type="range" min={min} max={max} step={step}
      value={value} onChange={e => onChange(Number(e.target.value))}
      style={{ '--fill': `${Math.max(0, Math.min(100, pct))}%` }} />
  </div>;
}

export function Switch({ checked, onChange, label, desc, icon }) {
  return <button type="button" role="switch" aria-checked={checked} className="switch-row" onClick={() => onChange(!checked)}>
    <span className="switch-label"><span className="switch-icon"><Icon name={icon || 'power'} size={19} /></span>
      <span><strong>{label}</strong>{desc && <small>{desc}</small>}</span></span>
    <span className={`switch ${checked ? 'on' : ''}`}><span /></span>
  </button>;
}

export function IntensityDial({ value, onChange, onToggle, disabled }) {
  const ref = useRef(null);
  const update = (e) => {
    const r = ref.current?.getBoundingClientRect(); if (!r) return;
    const x = e.clientX - (r.left + r.width / 2), y = e.clientY - (r.top + r.height / 2);
    if (Math.hypot(x, y) < r.width * .32) return;
    const angle = (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
    const angleFromStart = (angle - 135 + 360) % 360;
    let pct;
    if (angleFromStart > 270) {
      // Avoid a value jump in the deliberate bottom gap of the ring.
      pct = (angleFromStart - 270) < 45 ? 100 : 0;
    } else pct = angleFromStart / 270 * 100;
    onChange(Math.round(Math.max(0, Math.min(100, pct))));
  };
  const onDialKey = (e) => {
    if (disabled) return;
    const step = e.shiftKey ? 1 : 5;
    if (['ArrowRight', 'ArrowUp'].includes(e.key)) { e.preventDefault(); onChange(Math.min(100, value + step)); }
    if (['ArrowLeft', 'ArrowDown'].includes(e.key)) { e.preventDefault(); onChange(Math.max(0, value - step)); }
    if (e.key === 'Home') { e.preventDefault(); onChange(0); }
    if (e.key === 'End') { e.preventDefault(); onChange(100); }
  };
  return <div className="abui-dial-wrap">
    <div className={'abui-dial ' + (disabled ? 'disabled' : '')} ref={ref} tabIndex={disabled ? -1 : 0} role="slider" aria-label="Anti-noise intensity" aria-valuemin={0} aria-valuemax={100} aria-valuenow={value} aria-disabled={disabled}
      onPointerDown={e => { if (disabled || e.target.closest('button')) return; e.currentTarget.setPointerCapture(e.pointerId); update(e); }}
      onPointerMove={e => { if (!disabled && e.currentTarget.hasPointerCapture(e.pointerId)) update(e); }}
      onKeyDown={onDialKey}>
      <svg viewBox="0 0 260 260" className="abui-dial-svg" aria-hidden="true">
        <defs>
          <linearGradient id="aurabubble-ring" x1="0%" y1="10%" x2="100%" y2="95%">
            <stop offset="0%" stopColor="#9fe5d2" /><stop offset="40%" stopColor="#69baac" /><stop offset="76%" stopColor="#4888b8" /><stop offset="100%" stopColor="#2c5c9d" />
          </linearGradient>
          <linearGradient id="aurabubble-glint" x1="0" y1="0" x2="1" y2="1"><stop stopColor="#ffffff" stopOpacity=".86" /><stop offset="1" stopColor="#ffffff" stopOpacity=".06" /></linearGradient>
        </defs>
        <circle cx="130" cy="130" r="103" fill="none" stroke="rgba(48,85,103,.075)" strokeWidth="16" strokeDasharray="485.4 647.2" strokeLinecap="round" transform="rotate(135 130 130)" />
        <circle cx="130" cy="130" r="103" fill="none" stroke="url(#aurabubble-ring)" strokeWidth="14" strokeDasharray={`${485.4 * value / 100} 647.2`} strokeLinecap="round" transform="rotate(135 130 130)" className="abui-progress-arc" />
        <circle cx="130" cy="130" r="82" fill="none" stroke="url(#aurabubble-glint)" strokeWidth="1.5" />
      </svg>
      <div className="abui-dial-inner"><small>INTENSITY</small><strong>{value}<span>%</span></strong>
        <button type="button" aria-label={value > 0 ? 'Turn anti-noise off' : 'Turn anti-noise to 100 percent'} aria-pressed={value > 0} disabled={disabled} className={'abui-toggle ' + (value > 0 ? 'on' : '')} onPointerDown={e => e.stopPropagation()} onClick={e => { e.stopPropagation(); onToggle(); }}><Icon name="power" size={17} /><span>{value > 0 ? 'ON' : 'OFF'}</span></button>
      </div>
    </div>
  </div>;
}
