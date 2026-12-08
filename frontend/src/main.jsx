import React from 'react';
import { createRoot } from 'react-dom/client';
import AgentsPage from './features/agents/AgentsPage.jsx';
import './styles.css';

function App() {
  return (
    <div className="shell">
      <a className="skip" href="#main">Aller au contenu</a>
      <aside className="sidebar">
        <strong className="brand">Command HQ</strong>
        <span className="muted">Migration React · aperçu</span>
        <nav aria-label="Navigation principale">
          <a aria-current="page" href="/react-preview/index.html">Équipe IA</a>
          <a href="/">Cockpit existant</a>
        </nav>
        <p className="muted">Les autres modules restent dans le cockpit actuel.</p>
      </aside>
      <AgentsPage />
    </div>
  );
}

createRoot(document.getElementById('root')).render(<React.StrictMode><App /></React.StrictMode>);
