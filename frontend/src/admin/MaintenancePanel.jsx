import React, { useState } from 'react';

/**
 * Administrator-only device maintenance.
 *
 * This component is mounted by the authenticated AdminPanel only. The API
 * independently validates the session and rechecks the administrator password
 * before queuing one of the two fixed operating-system actions.
 */
const ACTIONS = {
  restart: {
    label: 'Restart AuraBubble',
    description: 'Restart the application service without rebooting Linux.',
  },
  shutdown: {
    label: 'Shut down Raspberry Pi',
    description: 'Shut down Linux safely before disconnecting external power.',
  },
};

export default function MaintenancePanel({ api, showError }) {
  const [action, setAction] = useState(null);
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState('');
  const [errorMessage, setErrorMessage] = useState('');

  const close = () => {
    if (busy) return;
    setAction(null);
    setPassword('');
    setErrorMessage('');
  };

  const open = (nextAction) => {
    setResult('');
    setAction(nextAction);
    setPassword('');
    setErrorMessage('');
    setErrorMessage('');
  };

  const execute = async (event) => {
    event.preventDefault();
    if (!action || busy || !password) return;

    setBusy(true);
    try {
      const response = await api(`/api/v1/admin/maintenance/${action}`, {
        method: 'POST',
        body: { password, confirmed: true },
      });
      if (!response.accepted) {
        throw new Error('The system did not accept the request.');
      }
      setResult(action === 'shutdown'
        ? 'Shutdown requested. The connection will close shortly.'
        : 'AuraBubble service restart requested. The app may briefly disconnect.');
      setAction(null);
      setPassword('');
    } catch (error) {
      if (error.status === 403) {
        setErrorMessage('Incorrect administrator password.');
      } else if (error.status === 429) {
        setErrorMessage('Too many attempts. Try again in five minutes.');
      } else if (error.status === 401) {
        setErrorMessage('Administrator session expired. Sign in again.');
      } else {
        setErrorMessage('The maintenance action could not be scheduled.');
        showError(error);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <details className="surface aura-admin-card ab-maintenance-card">
      <summary>Power &amp; Maintenance</summary>
      <p>These actions affect the Raspberry Pi. Confirm with your administrator password.</p>
      <div className="ab-maintenance-actions">
        <button type="button" className="aura-secondary-button" onClick={() => open('restart')}>
          Restart AuraBubble
        </button>
        <button type="button" className="aura-secondary-button ab-maintenance-danger" onClick={() => open('shutdown')}>
          Shut down Raspberry Pi
        </button>
      </div>
      {result && <p className="ab-maintenance-result" role="status">{result}</p>}

      {action && (
        <div className="ab-maintenance-backdrop" role="presentation">
          <form className="ab-maintenance-dialog" role="dialog" aria-modal="true"
            aria-labelledby="ab-maintenance-title" onSubmit={execute}>
            <h3 id="ab-maintenance-title">{ACTIONS[action].label}</h3>
            <p>{ACTIONS[action].description}</p>
            <label htmlFor="ab-maintenance-password">Administrator password</label>
            <input id="ab-maintenance-password" type="password" value={password}
              onChange={event => setPassword(event.target.value)}
              autoComplete="current-password" autoFocus required disabled={busy} />
            {errorMessage && <p className="ab-maintenance-error" role="alert">{errorMessage}</p>}
            <div className="ab-maintenance-dialog-actions">
              <button type="button" className="aura-secondary-button" onClick={close} disabled={busy}>
                Cancel
              </button>
              <button type="submit" className="aura-secondary-button ab-maintenance-danger"
                disabled={busy || !password}>
                {busy ? 'Sending request…' : 'Confirm action'}
              </button>
            </div>
          </form>
        </div>
      )}
    </details>
  );
}
