import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClientProvider } from '@tanstack/react-query';
import { createAppQueryClient } from './providers/query-client.ts';
import { App } from './app/App.tsx';
import './styles.css';

const queryClient = createAppQueryClient();
const root = document.getElementById('root');
if (!root) throw new Error('Racine React introuvable');

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </StrictMode>
);
