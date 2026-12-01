/** Device API requests share the active HTTP or HTTPS origin. */
export async function api(path, { method = 'GET', body, signal } = {}) {
  // Relative URLs use exactly the same HTTPS origin as the page (no mixed content).
  const controller = signal ? null : new AbortController();
  const timeout = controller ? setTimeout(() => controller.abort(), 5500) : null;
  try {
    const res = await fetch(path, {
      method, cache: 'no-store', credentials: 'same-origin', signal: signal || controller.signal,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!res.ok) {
      let detail = '';
      try { const payload = await res.json(); detail = String(payload.detail || ''); } catch (_) { }
      const error = new Error(detail || `HTTP ${res.status}`);
      error.status = res.status;
      throw error;
    }
    return await res.json();
  } finally {
    if (timeout !== null) clearTimeout(timeout);
  }
}

export function userFacingError(error) {
  if (!error?.status || error.name === 'AbortError') return 'Reconnect your phone to AuraBubble.';
  if (error.status === 409) return error.message || 'Check the device state.';
  if (error.status === 403) return 'This action requires confirmation.';
  return 'This action could not be completed. Please try again.';
}

