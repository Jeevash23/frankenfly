import React from 'react';
import ReactDOM from 'react-dom/client';
// Instrument Sans, Instrument Serif and IBM Plex Mono, self-hosted (SIL Open Font License).
import './fonts/fonts.css';
import './style.css';
import App from './App';
import './responsive.css';
import {ErrorBoundary} from './shell/ErrorBoundary';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ErrorBoundary name="Connectarium">
      <App />
    </ErrorBoundary>
  </React.StrictMode>,
);
