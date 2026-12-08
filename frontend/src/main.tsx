import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClientProvider } from '@tanstack/react-query';
import { createAppQueryClient } from './providers/query-client.ts';
import { AppShell } from './components/layout/AppShell.tsx';
import AgentsPage from './features/agents/AgentsPage.tsx';
import './styles.css';

const queryClient = createAppQueryClient();
const root = document.getElementById('root');
if (!root) throw new Error('Racine React introuvable');

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <AppShell><AgentsPage /></AppShell>
    </QueryClientProvider>
  </StrictMode>
);
