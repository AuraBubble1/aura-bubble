import React, { useEffect, useRef } from 'react';
import { CONSENT } from '../config/options.js';

/** Explicit acknowledgement for experimental audio operations. */
export default function ConsentDialog({ type, onCancel, onUnderstood, busy }) {
  const c = CONSENT[type];
  const ref = useRef(null);
  useEffect(() => { ref.current?.focus(); const onKey = e => { if (e.key === 'Escape' && !busy) onCancel(); }; window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey); }, [busy, onCancel]);
  return <div className="abui-modal-backdrop" role="presentation"><section className="abui-modal" role="dialog" aria-modal="true" aria-labelledby="abui-modal-title" aria-describedby="abui-modal-body">
    <div className="abui-modal-icon">!</div><h2 id="abui-modal-title">{c.title}</h2><p id="abui-modal-body">{c.body}</p>
    <div className="abui-modal-actions"><button type="button" onClick={onCancel} disabled={busy} ref={ref}>Cancel</button><button type="button" className="primary" disabled={busy} onClick={onUnderstood}>{busy ? 'Enabling…' : 'Understood'}</button></div>
  </section></div>;
}
