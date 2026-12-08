import {ApiError} from './agents.ts';
import {businessRequest,requireOwner,type BusinessIO} from './business-read.ts';
import {parseProspects} from '../features/prospects/model.ts';
export async function getProspects(io:BusinessIO={}){
  await requireOwner(io);
  const r=parseProspects(await businessRequest('/api/prospects',undefined,io));
  if(!r)throw new ApiError(502,'Contrat de prospection inattendu.');
  return r;
}
