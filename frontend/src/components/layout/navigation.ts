// Miroir de NAV dans outils/tableau/index_source.html.
// Creative simulation reste accessible via le Studio, pas de raccourci direct.
export const navigation = [
  { id: 'pilotage', label: 'Pilotage', items: [
    { id: 'home', label: 'Vue d’ensemble', icon: 'home' },
    { id: 'decisions', label: 'Centre de décisions', icon: 'shield' },
    { id: 'missions', label: 'Missions', icon: 'flag' },
    { id: 'objectives', label: 'Objectifs', icon: 'target' },
    { id: 'agents', label: 'Équipe IA', icon: 'bot' },
    { id: 'city', label: 'Ville de l’entreprise', icon: 'building' },
  ]},
  { id: 'ventes', label: 'Ventes', items: [
    { id: 'prospects', label: 'Prospection', icon: 'search' },
    { id: 'crm', label: 'Contacts (CRM)', icon: 'users' },
    { id: 'pipeline', label: 'Pipeline', icon: 'pipeline' },
    { id: 'commercial', label: 'Devis et factures', icon: 'receipt' },
    { id: 'sales', label: 'Commandes Stripe', icon: 'cart' },
  ]},
  { id: 'clients', label: 'Clients', items: [
    { id: 'inbox', label: 'Messagerie', icon: 'mail' },
    { id: 'support', label: 'Support client', icon: 'headset' },
  ]},
  { id: 'marketing', label: 'Marketing et contenus', items: [
    { id: 'marketing', label: 'Marketing', icon: 'megaphone' },
    { id: 'studio', label: 'Studio vidéo', icon: 'video' },
  ]},
  { id: 'finances', label: 'Finances', items: [
    { id: 'analyses', label: 'Finances', icon: 'wallet' },
  ]},
  { id: 'systeme', label: 'Système', items: [
    { id: 'automation', label: 'Automation', icon: 'workflow' },
    { id: 'files', label: 'Documents', icon: 'files' },
    { id: 'events', label: 'Journal d’activité', icon: 'history' },
    { id: 'integrations', label: 'Intégrations', icon: 'plug' },
    { id: 'maintenance', label: 'Maintenance', icon: 'wrench' },
    { id: 'settings', label: 'Paramètres', icon: 'settings' },
  ]},
] as const;
export type NavigationGroup = typeof navigation[number]['id'];
export type NavigationItem = typeof navigation[number]['items'][number];
export type PageId = NavigationItem['id'];
// Les fragments React sont distincts des liens du cockpit historique.
export type PreviewPage = 'home' | 'agents' | 'decisions';
export const previewPage: PreviewPage = 'home';
export function resolvePreviewPage(hash: string): PreviewPage {
  return hash === '#/agents' ? 'agents' : hash === '#/decisions' ? 'decisions' : 'home';
}
export function pageInfo(page: PageId) {
  const group = navigation.find(group => groupContainsPage(group, page));
  return { group: group?.label ?? '', label: group?.items.find(item => item.id === page)?.label ?? '' };
}
export function pageHref(id: PageId): string {
  if (id === 'home') return '/react-preview/index.html#/home';
  if (id === 'agents') return '/react-preview/index.html#/agents';
  if (id === 'decisions') return '/react-preview/index.html#/decisions';
  if (id === 'studio') return '/studio/index.html';
  return '/#' + id;
}
export function groupContainsPage(group: typeof navigation[number], page: PageId): boolean {
  return group.items.some(item => item.id === page);
}
