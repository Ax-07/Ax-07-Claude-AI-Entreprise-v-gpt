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
export const previewPages = ['home', 'agents', 'decisions', 'missions', 'objectives', 'crm', 'prospects', 'pipeline', 'commercial', 'sales', 'inbox', 'support', 'marketing', 'analyses', 'files', 'events', 'integrations', 'maintenance', 'settings', 'automation', 'city', 'studio'] as const;
export type PreviewPage = typeof previewPages[number];
export type MissionRef = { kind: 'objectif' | 'commande'; id: number };
export function missionRefFromHash(hash: string): MissionRef | null {
  const match = /^#\/missions\/(objectif|commande)\/([1-9]\d*)$/.exec(hash);
  if (!match) return null;
  const id = Number(match[2]);
  return Number.isSafeInteger(id) ? { kind: match[1] as MissionRef['kind'], id } : null;
}
export function missionHref(ref: MissionRef): string {
  if (!['objectif','commande'].includes(ref.kind) || !Number.isSafeInteger(ref.id) || ref.id <= 0) throw new Error('Référence de mission invalide');
  return '/react-preview/index.html#/missions/' + ref.kind + '/' + ref.id;
}
export function orderRefFromHash(hash:string):number|null{
  const match=/^#\/sales\/([1-9]\d*)$/.exec(hash);
  if(!match)return null;
  const id=Number(match[1]);
  return Number.isSafeInteger(id)?id:null;
}
export function orderHref(id:number):string{
  if(!Number.isSafeInteger(id)||id<=0)throw new Error('Numéro de commande invalide.');
  return '/react-preview/index.html#/sales/'+id;
}
export function studioRefFromHash(hash:string):string|null {
  return /^#\/studio\/([a-f0-9]{32})$/.exec(hash)?.[1]??null;
}
export function studioHref(id:string):string {
  if(!/^[a-f0-9]{32}$/.test(id))throw Error('Projet invalide.');
  return '/react-preview/index.html#/studio/'+id;
}
export const previewPage: PreviewPage = 'home';
export function resolvePreviewPage(hash: string): PreviewPage {
  if (hash === '#/studio/voices' || hash === '#/studio/templates') return 'studio';
  if (studioRefFromHash(hash)) return 'studio';
  if (missionRefFromHash(hash)) return 'missions';
  if (orderRefFromHash(hash)!==null) return 'sales';
  return previewPages.find(page => hash === '#/' + page) ?? 'home';
}
export function pageInfo(page: PageId) {
  const group = navigation.find(group => groupContainsPage(group, page));
  return { group: group?.label ?? '', label: group?.items.find(item => item.id === page)?.label ?? '' };
}
export function pageHref(id: PageId): string {
  if (previewPages.some(page => page === id)) return '/react-preview/index.html#/' + id;
  return '/#' + id;
}
export function groupContainsPage(group: typeof navigation[number], page: PageId): boolean {
  return group.items.some(item => item.id === page);
}
