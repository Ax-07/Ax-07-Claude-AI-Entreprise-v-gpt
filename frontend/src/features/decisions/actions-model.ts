import {actionLabels,type Approval} from './model.ts';
export type DecisionMode='approve'|'reject'|'change'|'done'|'not-done';
export type EmailEdits={to:string;subject:string;body:string};
export type DecisionBody={decision:'approve'|'reject';note:string;expected_version:string;edits?:Partial<EmailEdits>;override_legal?:true};
export type ResolveBody={done:boolean;expected_version:string};
export type DecisionCommand={id:number;mode:DecisionMode;action:string;version:string;note:string;override:boolean;email?:EmailEdits;body:DecisionBody|ResolveBody};
export const changePrefix='MODIFICATION DEMANDÉE — refais une nouvelle demande en tenant compte de ceci : ';
export const modeLabels:Record<DecisionMode,string>={approve:'Valider',reject:'Refuser',change:'Demander une modification',done:'Action effectuée','not-done':'Action non effectuée'};
export function emailDraft(a:Approval):EmailEdits{
  const str=(v:unknown)=>typeof v==='string'?v:'';
  return {to:str(a.payload.to),subject:str(a.payload.subject),body:str(a.payload.body)};
}
export function allowedModes(a:Approval):DecisionMode[]{
  if(!a.version||!Object.hasOwn(actionLabels,a.action))return [];
  if(a.state==='uncertain')return ['send_email','stripe_payment_link','publish_page','youtube_upload'].includes(a.action)?['done','not-done']:[];
  const modes:DecisionMode[]=['reject'];
  if(a.action!=='decision')modes.push('change');
  if(a.state==='pending'&&!a.reviewPending&&(a.action!=='offer_sale'||(!a.legalBlock&&a.legalVerdict==='ok')))modes.unshift('approve');
  return modes;
}
export function prepareDecision(a:Approval,mode:DecisionMode,note:string,override:boolean,email?:EmailEdits):DecisionCommand{
  if(!a.version||!allowedModes(a).includes(mode))throw new Error('Action non disponible pour cette demande.');
  const base={id:a.id,mode,action:a.action,version:a.version,note,override,email};
  if(mode==='done'||mode==='not-done')return {...base,body:{done:mode==='done',expected_version:a.version}};
  const clean=note.trim();
  if((mode==='change'||(mode==='approve'&&a.action==='decision'))&&!clean)throw new Error('Une réponse ou remarque est obligatoire.');
  const full=mode==='change'?changePrefix+clean:clean;
  if([...full].length>1000)throw new Error('Note trop longue (1 000 caractères, préfixe compris).');
  const body:DecisionBody={decision:mode==='approve'?'approve':'reject',note:full,expected_version:a.version};
  if(mode==='approve'&&a.legalBlock){if(!override||a.action==='offer_sale')throw new Error('Dérogation juridique explicite requise ou interdite.');body.override_legal=true;}
  if(mode==='approve'&&a.action==='send_email'){
    const original=emailDraft(a),draft=email??original;
    const normalized={to:draft.to.trim(),subject:draft.subject.trim().split(/\s+/).join(' '),body:draft.body.trim()};
    if(!/^[^@\s,;<>]+@[^@\s,;<>]+\.[a-zA-Z]{2,}$/.test(normalized.to)||!normalized.subject||!normalized.body||[...normalized.subject].length>200)throw new Error('Destinataire, objet (200 caractères maximum) et texte valides requis.');
    const edits:Partial<EmailEdits>={};
    for(const key of ['to','subject','body'] as const)if(draft[key].trim()!==original[key].trim())edits[key]=normalized[key];
    if(Object.keys(edits).length)body.edits=edits;
  }
  return {...base,body};
}
export function decisionMatches(a:Approval,c:DecisionCommand):boolean{
  return a.id===c.id&&a.action===c.action&&a.version===c.version&&allowedModes(a).includes(c.mode);
}
export const decisionAffectedKeys=[['approvals'],['status'],['missions'],['mission'],['objectives'],['agents'],['insights'],['activities'],['inbox'],['support'],['sales'],['crm'],['pipeline'],['marketing'],['commercial'],['files']] as const;
