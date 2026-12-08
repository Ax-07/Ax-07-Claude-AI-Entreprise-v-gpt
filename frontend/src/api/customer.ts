import {ApiError} from './agents.ts';
import {UncertainWriteError} from './owner-write.ts';
import {businessRequest,requireOwner,type BusinessIO} from './business-read.ts';
import {record} from '../features/missions/model.ts';
import {parseInbox} from '../features/inbox/model.ts';
import {parseBoard,parseTicket,matches,type Filter,type Intent} from '../features/support/model.ts';
export async function getInbox(io:BusinessIO={}){
  await requireOwner(io);
  const rows=parseInbox(await businessRequest('/api/inbox',undefined,io));
  if(!rows)throw new ApiError(502,'Contrat de messagerie inattendu.');return rows;
}
const path='/api/business/support';
export async function getSupport(state:Filter,io:BusinessIO={}){
  if(!['open','closed','all'].includes(state))throw new ApiError(400,'Filtre inconnu.');
  const r=await businessRequest(path,{action:'support_board',state},io);
  if(record(r)&&r.mode!=='owner')throw new ApiError(403,'Support réel indisponible : démonstration isolée.');
  const b=parseBoard(r,state);if(!b)throw new ApiError(502,'Contrat support inattendu.');return b;
}
export async function executeSupport(intent:Intent,io:BusinessIO={}){
  const c=intent.command,options={fetcher:io.fetcher};
  const b=await getSupport(c.decision==='close'?'open':'closed',options);
  const t=b.tickets.find(t=>t.id===c.id);
  if(!t||!matches(t,intent))throw new ApiError(409,'Ticket modifié ou indisponible. Relis le dossier.');
  const r=parseTicket(await businessRequest(path,c,options,true));
  if(!r||r.id!==c.id||r.revision!==c.revision+1||r.state!==(c.decision==='close'?'closed':'open'))throw new UncertainWriteError();
  return r;
}
