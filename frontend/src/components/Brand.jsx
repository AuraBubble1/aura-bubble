import React from 'react';
import Icon from './Icon.jsx';

/** The original, complete wordmark remains an indivisible asset. */
export function AuraWordmark({ dark = false, className = '', imgRef }) {
  return <img ref={imgRef} className={'ab-complete-wordmark ' + className}
    src={dark ? '/app/aurabubble-wordmark-dark.png' : '/app/aurabubble-wordmark-light.png'}
    alt="AuraBubble" draggable={false} />;
}

export function PowerOffScene({ online, dark, logoRef }) {
  return <div className={'ab-device-off ' + (dark ? 'ab-off-dark' : 'ab-off-light')} role="status"
    aria-label={online ? 'AuraBubble is off. Press the physical top switch.' : 'Reconnect your phone to AuraBubble.'}>
    <div className="ab-device-off-content">
      <AuraWordmark dark={dark} className="ab-off-wordmark" imgRef={logoRef} />
      {online ? <>
        <svg className="ab-device-drawing" viewBox="0 0 350 328" role="img" aria-label="Minimal square AuraBubble enclosure with a top power button">
          <defs><linearGradient id="ab-square-outline" x1="0" y1="0" x2="1" y2="1">
            <stop stopColor="currentColor" stopOpacity=".78" /><stop offset="1" stopColor="currentColor" stopOpacity=".4" />
          </linearGradient></defs>
          <rect x="77" y="111" width="196" height="190" rx="24" fill="none" stroke="url(#ab-square-outline)" strokeWidth="2.7" />
          <rect x="157" y="104" width="36" height="13" rx="6.5" fill="var(--off-bg)" stroke="currentColor" strokeWidth="2.5" />
          <circle className="ab-press-ring" cx="175" cy="108" r="27" fill="none" stroke="currentColor" strokeWidth="2.4" />
          <circle className="ab-press-ring ab-press-ring-second" cx="175" cy="108" r="27" fill="none" stroke="currentColor" strokeOpacity=".65" strokeWidth="1.6" />
          <path className="ab-press-arrow" d="M175 13 V61 M162 48 L175 61 L188 48" fill="none" stroke="currentColor" strokeWidth="3.3" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <span className="ab-off-caption">PRESS THE TOP BUTTON TO POWER ON</span>
      </> : <div className="ab-off-reconnect"><Icon name="wifi" size={31} /><span>Reconnect your phone to AuraBubble</span></div>}
    </div>
  </div>;
}
