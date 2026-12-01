import React from 'react';
import { createRoot } from 'react-dom/client';

import App from './App.jsx';
import './styles.css';
import './foundation.css';
import './theme-dark.css';
import './theme-light.css';
import './interaction.css';
import './responsive.css';

const root = document.getElementById('root');
if (!root) {
  throw new Error('Missing application root element.');
}

createRoot(root).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
