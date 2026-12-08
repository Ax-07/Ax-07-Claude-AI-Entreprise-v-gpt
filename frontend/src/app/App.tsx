import { useEffect, useSyncExternalStore } from 'react';
import { AppShell } from '@/components/layout/AppShell';
import { pageInfo, resolvePreviewPage, missionRefFromHash, orderRefFromHash, studioRefFromHash } from '@/components/layout/navigation';
import AgentsPage from '@/features/agents/AgentsPage';
import DashboardPage from '@/features/dashboard/DashboardPage';
import DecisionsPage from '@/features/decisions/DecisionsPage';
import MissionsPage from '@/features/missions/MissionsPage';
import ObjectivesPage from '@/features/objectives/ObjectivesPage';
import CrmPage from '@/features/crm/CrmPage';
import ProspectsPage from '@/features/prospects/ProspectsPage';
import PipelinePage from '@/features/pipeline/PipelinePage';
import CommercialPage from '@/features/commercial/CommercialPage';
import SalesPage from '@/features/sales/SalesPage';
import InboxPage from '@/features/inbox/InboxPage';
import SupportPage from '@/features/support/SupportPage';
import MarketingPage from '@/features/marketing/MarketingPage';
import FinancePage from '@/features/finances/FinancePage';
import DocumentsPage from '@/features/documents/DocumentsPage';
import JournalPage from '@/features/journal/JournalPage';
import IntegrationsPage from '@/features/system/IntegrationsPage';
import MaintenancePage from '@/features/system/MaintenancePage';
import SettingsPage from '@/features/settings/SettingsPage';
import AutomationPage from '@/features/automation/AutomationPage';
import CityPage from '@/features/city/CityPage';
import StudioPage from '@/features/studio/StudioPage';
import MontagePage from '@/features/studio/MontagePage';
import VoicesPage from '@/features/studio/VoicesPage';
import TemplatesPage from '@/features/studio/TemplatesPage';

function subscribe(onChange: () => void) {
  window.addEventListener('hashchange', onChange);
  return () => window.removeEventListener('hashchange', onChange);
}
function getHash() { return window.location.hash; }

export function App() {
  const hash = useSyncExternalStore(subscribe, getHash);
  const page = resolvePreviewPage(hash);
  const studioId = studioRefFromHash(hash);
  useEffect(() => {
    document.title = pageInfo(page).label + ' — Command HQ';
    window.scrollTo(0, 0);
  }, [page, hash]);
  return <AppShell page={page}>{page === 'agents' ? <AgentsPage /> : page === 'decisions' ? <DecisionsPage /> : page === 'missions' ? <MissionsPage selected={missionRefFromHash(hash)} /> : page === 'objectives' ? <ObjectivesPage /> : page === 'crm' ? <CrmPage /> : page === 'prospects' ? <ProspectsPage /> : page === 'pipeline' ? <PipelinePage /> : page === 'commercial' ? <CommercialPage /> : page === 'sales' ? <SalesPage selected={orderRefFromHash(hash)} /> : page === 'inbox' ? <InboxPage /> : page === 'support' ? <SupportPage /> : page === 'marketing' ? <MarketingPage /> : page === 'analyses' ? <FinancePage /> : page === 'files' ? <DocumentsPage /> : page === 'events' ? <JournalPage /> : page === 'integrations' ? <IntegrationsPage /> : page === 'maintenance' ? <MaintenancePage /> : page === 'settings' ? <SettingsPage /> : page === 'automation' ? <AutomationPage /> : page === 'city' ? <CityPage /> : page === 'studio' ? (hash === '#/studio/voices' ? <VoicesPage /> : hash === '#/studio/templates' ? <TemplatesPage /> : studioId ? <MontagePage key={studioId} id={studioId}/> : <StudioPage />) : <DashboardPage />}</AppShell>;
}
