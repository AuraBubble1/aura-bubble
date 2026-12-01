import React from 'react';

/** Consistent, accessible SVG icon primitives. */
export default function Icon({ name, size = 20, ...props }) {
  const shapes = {
    home: <><path d="m3 10 9-7 9 7v10H3z" /><path d="M9 20v-6h6v6" /></>,
    modes: <><path d="M4 7h16M4 12h16M4 17h16" /><circle cx="8" cy="7" r="2" fill="currentColor" stroke="none" /><circle cx="16" cy="12" r="2" fill="currentColor" stroke="none" /><circle cx="11" cy="17" r="2" fill="currentColor" stroke="none" /></>,
    status: <><path d="M3 12h4l3-6 4 12 3-6h4" /></>,
    settings: <><circle cx="12" cy="12" r="3" /><path d="M12 2v3m0 14v3M2 12h3m14 0h3M4.9 4.9l2.1 2.1m10 10 2.1 2.1m0-14.2-2.1 2.1m-10 10-2.1 2.1" /></>,
    volume: <><path d="M4 10v4h4l5 4V6l-5 4z" /><path d="M17 9c2 2 2 4 0 6M20 6c4 4 4 8 0 12" /></>,
    play: <path d="M8 5v14l11-7z" fill="currentColor" stroke="none" />,
    stop: <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none" />,
    battery: <><rect x="3" y="7" width="17" height="10" rx="2" /><path d="M22 10v4" /></>,
    arrow: <><path d="m15 18-6-6 6-6" /></>,
    swap: <><path d="M3 8h17m-5-4 5 4-5 4M21 16H4m5-4-5 4 5 4" /></>,
    wifi: <><path d="M2 9a16 16 0 0 1 20 0M5 13a11 11 0 0 1 14 0M8.5 17a6 6 0 0 1 7 0" /><circle cx="12" cy="21" r="1" fill="currentColor" stroke="none" /></>,
    car: <><path d="M5 11 7 6h10l2 5M4 11h16v7H4z" /><circle cx="7.5" cy="18" r="1.5" /><circle cx="16.5" cy="18" r="1.5" /></>,
    hammer: <><path d="m14 4 6 6-3 3-6-6zM12 10 5 20M12 4l-3 3" /></>,
    train: <><rect x="6" y="3" width="12" height="15" rx="3" /><path d="M6 11h12M9 18l-3 3m9-3 3 3M9 6h.1M15 6h.1" /></>,
    cloud: <><path d="M7 17a5 5 0 0 1-.8-10A7 7 0 0 1 19 9a4 4 0 0 1-1 8H7zM9 20l-1 2m5-2-1 2m5-2-1 2" /></>,
    wind: <><path d="M3 9h13a3 3 0 1 0-3-3M2 13h18a2 2 0 1 1-2 2M5 17h7a3 3 0 1 1-3 3" /></>,
    desk: <><rect x="3" y="5" width="18" height="12" rx="2" /><path d="M2 21h20M7 17l-2 4m12-4 2 4" /></>,
    book: <><path d="M12 6c-3-2-6-2-9-1v14c3-1 6-1 9 1m0-14c3-2 6-2 9-1v14c-3-1-6-1-9 1zM12 6v14" /></>,
    moon: <path d="M20 15A8 8 0 0 1 9 4a8 8 0 1 0 11 11Z" />,
    user: <><circle cx="12" cy="8" r="4" /><path d="M4 21a8 8 0 0 1 16 0" /></>,
    check: <path d="m5 12 4 4L19 6" />,
    power: <><path d="M12 2v10M5.5 6.5a9 9 0 1 0 13 0" /></>,
    mic: <><rect x="9" y="2" width="6" height="13" rx="3" /><path d="M5 10a7 7 0 0 0 14 0M12 17v5M8 22h8" /></>,
    chevron: <path d="m9 18 6-6-6-6" />,
    more: <><circle cx="5" cy="12" r="1.8" fill="currentColor" stroke="none" /><circle cx="12" cy="12" r="1.8" fill="currentColor" stroke="none" /><circle cx="19" cy="12" r="1.8" fill="currentColor" stroke="none" /></>,
    circle: <><circle cx="12" cy="12" r="8" /><circle cx="12" cy="12" r="3" /></>,
    eye: <><path d="M3 12Q12 2 21 12Q12 22 3 12Z" /><circle cx="12" cy="12" r="3" /></>,
    shield: <><path d="M12 2L20 5V11Q20 17 12 22Q4 17 4 11V5Z" /></>,
    sparkles: <><path d="M12 2L14 10L22 12L14 14L12 22L10 14L2 12L10 10Z" /></>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.85" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>{shapes[name]}</svg>;
}
