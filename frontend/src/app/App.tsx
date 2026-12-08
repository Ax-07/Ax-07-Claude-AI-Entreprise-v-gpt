import { useEffect, useSyncExternalStore } from 'react';
import { AppShell } from '@/components/layout/AppShell';
import { pageInfo, resolvePreviewPage } from '@/components/layout/navigation';
import AgentsPage from '@/features/agents/AgentsPage';
import DashboardPage from '@/features/dashboard/DashboardPage';
import DecisionsPage from '@/features/decisions/DecisionsPage';

function subscribe(onChange: () => void) {
  window.addEventListener('hashchange', onChange);
  return () => window.removeEventListener('hashchange', onChange);
}
function getPage() { return resolvePreviewPage(window.location.hash); }

export function App() {
  const page = useSyncExternalStore(subscribe, getPage);
  useEffect(() => {
    document.title = pageInfo(page).label + ' — Command HQ';
    window.scrollTo(0, 0);
  }, [page]);
  return <AppShell page={page}>{page === 'agents' ? <AgentsPage /> : page === 'decisions' ? <DecisionsPage /> : <DashboardPage />}</AppShell>;
}
