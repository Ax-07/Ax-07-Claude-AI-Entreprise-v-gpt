import {ApiError} from './agents.ts';
import {UncertainWriteError} from './owner-write.ts';
import {businessRequest,type BusinessIO} from './business-read.ts';
import {record} from '../features/missions/model.ts';
import {parseBoard,parseCampaign,validateIntent,type Intent,type Command} from '../features/marketing/model.ts';
const path='/api/business/marketing';
export async function getMarketing(io:BusinessIO={}){
  const raw=await businessRequest(path,{action:'marketing_board'},io);
  if(record(raw)&&raw.mode!=='owner')throw new ApiError(403,'Marketing réel indisponible : démonstration isolée.');
  const b=parseBoard(raw);if(!b)throw new ApiError(502,'Contrat marketing inattendu.');return b;
}
export async function executeMarketing(i:Intent,io:BusinessIO={}){
  const options={fetcher:io.fetcher};
  const b=await getMarketing(options);
  let c:Command;try{c=validateIntent(b,i);}catch(e){throw new ApiError(409,e instanceof Error?e.message:'Commande invalide.');}
  const raw=await businessRequest(path,c,options,true),r=parseCampaign(raw);
  if(!r||(c.action==='campaign_create'?(r.state!=='draft'||r.revision!==1||r.name!==c.name):(r.id!==c.id||r.revision!==c.revision+1)))throw new UncertainWriteError();
  if(c.action==='campaign_update'&&(r.state!=='draft'||r.name!==c.name||r.subject!==c.subject||r.body!==c.body||r.brief!==c.brief))throw new UncertainWriteError();
  if(c.action==='campaign_ask_agent'&&(r.state!=='draft'||!r.task||r.task.id===i.reviewed?.task?.id))throw new UncertainWriteError();
  if(c.action==='campaign_prepare'){
    if(r.state!=='prepared'||!r.recipients.length)throw new UncertainWriteError();
    const expected=i.reviewed?.audience?.eligible??[];
    const changed=r.recipients.length!==expected.length||r.recipients.some(p=>!expected.some(e=>e.contact_id===p.contact_id&&e.email===p.email&&e.basis===p.basis));
    return {campaign:r,message:r.recipients.length+' demandes créées. Rien n’est envoyé par cette préparation.'+(changed?' Audience différente de l’aperçu : relis impérativement les destinataires dans le Centre de décisions.':' À valider individuellement dans le Centre de décisions.')};
  }
  if(c.action==='campaign_cancel'&&r.state!=='cancelled')throw new UncertainWriteError();
  return {campaign:r,message:'Campagne #'+r.id+' · '+(c.action==='campaign_ask_agent'?'tâche de rédaction créée (coût éventuel du moteur)':c.action==='campaign_cancel'?'annulation enregistrée ; vérifier les demandes restantes':'brouillon enregistré')};
}
