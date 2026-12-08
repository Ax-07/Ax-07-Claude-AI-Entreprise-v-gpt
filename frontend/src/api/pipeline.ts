import {ApiError} from './agents.ts';
import {UncertainWriteError} from './owner-write.ts';
import {record,validId} from '../features/missions/model.ts';
import {businessRequest,requireOwner,type BusinessIO} from './business-read.ts';
import {parseBoard,validateCommand,type Command} from '../features/pipeline/model.ts';
export async function getPipeline(io:BusinessIO={}){
  const raw=await businessRequest('/api/business/pipeline',{action:'pipeline_board'},io);
  if(record(raw)&&raw.mode==='demo')throw new ApiError(403,'Pipeline fictif isolé : aperçu réel indisponible.');
  const b=parseBoard(raw);if(!b)throw new ApiError(502,'Contrat du pipeline inattendu.');return b;
}
export async function executePipeline(command:Command,io:BusinessIO={}){
  const options={fetcher:io.fetcher};
  const b=await getPipeline(options);
  let c:Command;try{c=validateCommand(b,command);}catch(e){throw new ApiError(409,e instanceof Error?e.message:'Commande invalide.');}
  let body:object=c;
  if(c.action==='pipeline_create'){
    await requireOwner(options);
    const r=await businessRequest('/api/business/crm',{action:'lookup',entity:'contact',key:c.email},options);
    if(!record(r)||!record(r.row)||!validId(r.row.id)||r.row.email!==c.email||!(r.row.archived===0||r.row.archived===false))throw new ApiError(409,'Contact actif introuvable.');
    body={action:c.action,contact_id:r.row.id,stage_id:c.stage_id,board_revision:c.board_revision,fields:c.fields};
  }
  const r=await businessRequest('/api/business/pipeline',body,options,true);
  if(!record(r))throw new UncertainWriteError();
  if(c.action==='pipeline_create'||c.action==='pipeline_reminder'){if(!validId(r.id))throw new UncertainWriteError();return 'Création enregistrée · #'+r.id;}
  if(r.revision!==c.revision+1)throw new UncertainWriteError();
  return 'Opération enregistrée · révision '+r.revision;
}
