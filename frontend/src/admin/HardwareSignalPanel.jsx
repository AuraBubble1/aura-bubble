import React, { useEffect, useState } from 'react';
import { Switch } from '../components/Controls.jsx';
import { PRESETS } from '../config/options.js';

/** Independent global disturbance and electrical LED settings. */
export default function HardwareSignalPanel({ api, showError }) {
    const [disturbance, setDisturbance] = useState(null);
    const [leds, setLeds] = useState(null);
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        let active = true;
        async function load() {
            try {
                const [source, lights] = await Promise.all([
                    api('/api/v15/admin/disturbance'),
                    api('/api/v15/admin/leds'),
                ]);
                if (active) {
                    setDisturbance(source);
                    setLeds(lights);
                }
            } catch (error) {
                if (active) showError(error);
            }
        }
        load();
        return () => { active = false; };
    }, [api, showError]);

    async function save(kind, patch) {
        if (busy) return;
        setBusy(true);
        try {
            const result = await api(`/api/v15/admin/${kind}`, { method: 'PATCH', body: patch });
            if (kind === 'disturbance') setDisturbance(result);
            else setLeds(result);
        } catch (error) {
            showError(error);
        } finally {
            setBusy(false);
        }
    }

    return <>
        <details className="surface aura-admin-card">
            <summary>Global disturbance signal</summary>
            <p>Simulated external noise on the separate disturbance speaker. All modes share this source and its volume.</p>
            {disturbance && <>
                <Switch label="Disturbance playback" checked={disturbance.enabled} onChange={enabled => save('disturbance', { enabled })} />
                <label className="aura-admin-field">Disturbance preset
                    <select disabled={busy} value={disturbance.preset} onChange={event => save('disturbance', { preset: event.target.value })}>
                        {PRESETS.map(preset => <option key={preset.key} value={preset.key}>{preset.title}</option>)}
                    </select>
                </label>
                <label className="aura-admin-field">Disturbance volume (%)
                    <input type="number" min="0" max="100" step="5" value={disturbance.volume} disabled={busy}
                        onChange={event => save('disturbance', { volume: Math.max(0, Math.min(100, Number(event.target.value))) })} />
                </label>
                <p>GPIO22: louder; GPIO27: quieter. Tap for 5%, hold for a fast ramp. GPIO23: next source; hold for OFF.</p>
            </>}
        </details>
        <details className="surface aura-admin-card">
            <summary>Button LEDs</summary>
            <p>GPIO5, 6, 12 and 13. Change polarity only to match the actual LED wiring. Use current-limiting resistors.</p>
            {leds && <>
                <label className="aura-admin-field">Brightness (%)
                    <input type="number" min="10" max="100" step="10" value={leds.brightness} disabled={busy}
                        onChange={event => save('leds', { brightness: Math.max(10, Math.min(100, Number(event.target.value))) })} />
                </label>
                <Switch label="Active-high LEDs" desc="Off = active-low wiring" checked={leds.active_high} onChange={active_high => save('leds', { active_high })} />
            </>}
        </details>
    </>;
}
