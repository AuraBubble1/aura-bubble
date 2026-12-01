import React, { useEffect, useState } from 'react';
import { Range } from '../components/Controls.jsx';

/** Global calibration of the digitally known disturbance reference. */
export default function DirectAncCalibration({ api, showError }) {
    const [draft, setDraft] = useState(null);
    const [saved, setSaved] = useState(null);
    const [busy, setBusy] = useState(false);
    const [status, setStatus] = useState('');

    useEffect(() => {
        let active = true;
        api('/api/v15/admin/anc-calibration').then(value => {
            if (active) { setDraft(value); setSaved(value); }
        }).catch(showError);
        return () => { active = false; };
    }, [api, showError]);

    function change(key, value) {
        setDraft(previous => ({ ...previous, [key]: value }));
        setStatus('Unsaved changes');
    }

    async function apply() {
        if (busy || !draft) return;
        setBusy(true);
        try {
            const value = await api('/api/v15/admin/anc-calibration', {
                method: 'PATCH', body: draft,
            });
            setSaved(value);
            setDraft(value);
            setStatus('Calibration saved and applied.');
        } catch (error) {
            setStatus('Could not save calibration.');
            showError(error);
        } finally {
            setBusy(false);
        }
    }

    return <details className="surface aura-admin-card">
        <summary>Direct ANC calibration</summary>
        <p>Shared by all modes when the direct reference is active. User intensity scales from zero to the calibrated output at 100%. Smart microphone settings are independent.</p>
        {draft && <>
            <fieldset disabled={busy} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
                <Range id="direct-gain" label="ANC gain at 100% intensity" min={-30} max={9} step={0.5} suffix=" dB" value={draft.anc_level_db} onChange={value => change('anc_level_db', value)} />
                <p className="abui-note">Digital amplitude: {Math.round(100 * 10 ** (draft.anc_level_db / 20))}% of the disturbance reference at full intensity (before filtering).</p>
                <Range id="direct-phase" label="Reference phase" min={0} max={360} step={1} suffix="°" value={draft.anc_phase_deg} onChange={value => change('anc_phase_deg', value)} />
                <p className="abui-note">180° = inverted reference. Intermediate angles use a band-limited phase approximation.</p>
                <Range id="direct-offset" label="Relative delay (negative = lead)" min={-10} max={10} step={0.05} suffix=" ms" value={draft.offset_ms} onChange={value => change('offset_ms', value)} />
                <Range id="direct-filter" label="Low-pass filter (0 = off)" min={0} max={6000} step={100} suffix=" Hz" value={draft.filter_hz} onChange={value => change('filter_hz', value)} />
            </fieldset>
            <button type="button" className="aura-secondary-button" disabled={busy} onClick={apply}>Apply &amp; save calibration</button>
            <button type="button" className="aura-secondary-button" disabled={busy} onClick={() => { setDraft(saved); setStatus('Saved settings restored.'); }}>Discard changes</button>
            <p className="abui-note" role="status">{status}</p>
        </>}
        <p className="abui-note">Use low physical amplifier volume and a fixed measurement position. 100% is a calibrated output target, not a guarantee of complete acoustic cancellation.</p>
    </details>;
}
