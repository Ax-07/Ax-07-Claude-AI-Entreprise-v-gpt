export const actionLabels = {
  send_email: "Envoi d’email", stripe_payment_link: "Lien de paiement Stripe",
  decision: "Décision demandée", publish_page: "Publication d’une page",
  offer: "Validation d’une offre", agent_rule: "Consigne permanente d’un agent",
  youtube_upload: "Publication d’une vidéo YouTube", media: "Image pour les vidéos",
  offer_sale: "Autorisation commerciale",
} as const;
export type DecisionState = 'uncertain' | 'pending' | 'review';
export const stateLabels: Record<DecisionState, string> = {
  uncertain: 'Issue incertaine', pending: 'À décider', review: 'Relecture juridique',
};
export type Approval = {
  id: number; action: string; agent: string; state: DecisionState;
  legalBlock: boolean; reviewPending: boolean; version: string | null; legalVerdict: string;
  reason: string; review: string; result: string;
  payload: Record<string, unknown>;
};
function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
function string(value: unknown): string { return typeof value === 'string' ? value : ''; }
function flag(value: unknown): boolean { return value === true || value === 1; }
function validFlag(value: unknown): boolean {
  return value == null || value === false || value === true || value === 0 || value === 1;
}
export function actionLabel(action: string): string {
  return Object.hasOwn(actionLabels, action) ? actionLabels[action as keyof typeof actionLabels] : action;
}
// Projection explicite : aucun reçu d'autorisation, clé d'exécution ou HTML dans le cache.
const payloadFields = [
  'to','subject','body','in_reply_to','attachment','qa','review','url','title','file','size','name',
  'channel','video_id','duration','size_mb','privacy','publish_at','description','tags','narration',
  'montage_export','montage_revision','product_name','amount_eur','recurring','agent','rule','evidence',
  'current','kind','changes','margin_text','question','context','offer_id','snapshot','terms','offer_snapshot',
] as const;
export function parseApprovals(value: unknown): Approval[] | null {
  if (!Array.isArray(value)) return null;
  const rows: Approval[] = [];
  const ids = new Set<number>();
  for (const raw of value) {
    if (!record(raw) || typeof raw.id !== 'number' || !Number.isSafeInteger(raw.id) || raw.id <= 0 ||
        ids.has(raw.id) || typeof raw.action !== 'string' || typeof raw.agent !== 'string') return null;
    ids.add(raw.id);
    // Le port des autorisations financières fictives reste séparé.
    if (raw.action === 'module_finance_simulation') continue;
    if (!record(raw.payload) || !['pending','review','uncertain'].includes(String(raw.status)) ||
        !['uncertain','in_review','review_pending','legal_block'].every(key => validFlag(raw[key]))) return null;
    const state = raw.status === 'uncertain' || flag(raw.uncertain) ? 'uncertain'
      : raw.status === 'review' || flag(raw.in_review) ? 'review' : 'pending';
    const payload = Object.fromEntries(payloadFields.filter(key => Object.hasOwn(raw.payload as object,key))
      .map(key => [key, (raw.payload as Record<string, unknown>)[key]]));
    rows.push({ id: raw.id, action: raw.action, agent: raw.agent, state,
      legalBlock: flag(raw.legal_block), reviewPending: flag(raw.review_pending),
      version: typeof raw.decision_version==='string' && /^[a-f0-9]{64}$/.test(raw.decision_version) ? raw.decision_version : null,
      legalVerdict: string(raw.legal_verdict),
      reason: string(raw.reason), review: string(raw.review), result: string(raw.result), payload });
  }
  const order = { uncertain: 0, pending: 1, review: 2 };
  return rows.sort((a,b) => order[a.state] - order[b.state] || a.id-b.id);
}
export function decisionCounts(rows: Approval[]) {
  return { uncertain: rows.filter(a => a.state === 'uncertain').length,
    pending: rows.filter(a => a.state === 'pending').length,
    review: rows.filter(a => a.state === 'review').length,
    blocked: rows.filter(a => a.state === 'pending' && a.legalBlock).length };
}
function normalize(value: string) { return value.normalize('NFD').replace(/\p{Diacritic}/gu,'').toLocaleLowerCase('fr'); }
export function filterApprovals(rows: Approval[], query: string, state: DecisionState | 'all', action: string) {
  const term = normalize(query.trim());
  return rows.filter(a => (state === 'all' || a.state === state) && (action === 'all' || a.action === action) &&
    normalize([String(a.id), a.agent, actionLabel(a.action), a.reason, string(a.payload.subject), string(a.payload.title), string(a.payload.question)].join(' ')).includes(term));
}
export type DetailField = { label: string; value: string };
const fieldLabels: Record<string,string> = {
  to:'Destinataire',subject:'Objet',body:'Texte de l’email',in_reply_to:'En réponse au message',attachment:'Pièce jointe',
  qa:'Contrôle qualité',review:'Relecture du fond',url:'Adresse',title:'Titre',file:'Fichier',size:'Taille (octets)',
  name:'Nom',channel:'Chaîne',video_id:'Vidéo',duration:'Durée (s)',size_mb:'Taille (Mo)',privacy:'Visibilité demandée',
  publish_at:'Publication programmée',description:'Description',tags:'Tags',narration:'Voix off',
  montage_export:'Export montage',montage_revision:'Révision montage',product_name:'Produit',amount_eur:'Montant (€)',
  recurring:'Récurrence',agent:'Agent',rule:'Consigne proposée',evidence:'Preuve',current:'Consignes en vigueur',
  kind:'Type',changes:'Modifications proposées',margin_text:'Marge (contrôle Finance)',question:'Question',context:'Contexte',offer_id:'Offre',snapshot:'Version exacte de l’offre',terms:'Conditions commerciales',offer_snapshot:'Version de l’offre',
};
function format(value: unknown): string {
  if (typeof value === 'string') return value;
  if (value === null || value === undefined) return '';
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return JSON.stringify(value, null, 2) ?? '';
}
export function detailFields(a: Approval): DetailField[] {
  return payloadFields.filter(key => Object.hasOwn(a.payload,key))
    .map(key => ({ label: fieldLabels[key] ?? key, value: format(a.payload[key]) }))
    .filter(field => field.value.length > 0);
}
export function previewLinks(a: Approval): { href:string; label:string }[] {
  const base = '/api/approvals/' + a.id;
  const links: { href:string; label:string }[] = [];
  if (a.action === 'publish_page') links.push({href:base+'/preview',label:'Aperçu de la page'});
  if (a.action === 'media') links.push({href:base+'/media',label:'Aperçu de l’image'});
  if (a.action === 'youtube_upload') links.push({href:base+'/video',label:'Aperçu de la vidéo'});
  const attachment = string(a.payload.attachment);
  if (a.action === 'send_email' && /\.(zip|html?|md|txt|pdf)$/i.test(attachment))
    links.push({href:base+'/livrable'+(/\.zip$/i.test(attachment)?'/index.html':''),label:'Aperçu du livrable'});
  return links;
}
export const legacyDecisionsHref = '/#decisions';
