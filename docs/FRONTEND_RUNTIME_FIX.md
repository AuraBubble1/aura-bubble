# Frontend runtime correction

The previous consolidated release passed the Vite build but the browser could
render an empty screen because two identifiers were not imported in App.jsx:

- useLayoutEffect from React (used during the initial application render)
- Switch from components/Controls.jsx (used in the Smart mode)

Both imports are corrected in this source archive. The supplied AuraBubble
favicon is represented as a real vector SVG and referenced with a cache-busting
query string in the HTML entrypoint. No backend, hardware, or persistent-state
logic is changed by this correction.

The Raspberry Pi build and browser rendering still require verification on the
target device.
