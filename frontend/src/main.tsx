import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { App } from './App';
import { ErrorBoundary } from './components/ErrorBoundary';
import './styles/app.css';
// Shell and working-screen layout; loaded LAST so it is the final word.
import './styles/workspace.css';
import './styles/admin.css';
// One look for every dropdown.
import './styles/controls.css';
// Breakpoint rules; loaded after every other sheet so no later rule defeats them.
import './styles/responsive.css';

const host = document.getElementById('root');
if (!host) throw new Error('#root is missing from index.html');

createRoot(host).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
);
