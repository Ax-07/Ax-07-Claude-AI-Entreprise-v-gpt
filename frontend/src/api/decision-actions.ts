import {ApiError} from './agents.ts';
import {getApprovals} from './approvals.ts';
import {postOwnerCommand,UncertainWriteError} from './owner-write.ts';
import {decisionMatches,prepareDecision,type DecisionCommand} from '../features/decisions/actions-model.ts';
export type DecisionResult={status:string;message:string;confirmed:boolean};
export async function executeDecision(c:DecisionCommand,{fetcher=globalThis.fetch}:{fetcher?:typeof fetch}={}):Promise<DecisionResult>{
  if(!Number.isSafeInteger(c.id)||c.id<=0||!/^[a-f0-9]{64}$/.test(c.version)||c.body.expected_version!==c.version)throw new ApiError(400,'Commande invalide.');
  const current=(await getApprovals({fetcher})).find(a=>a.id===c.id);
  if(!current||!decisionMatches(current,c))throw new ApiError(409,'Demande modifiée ou déjà traitée. Relis les données.');
  let prepared:DecisionCommand;
  try{prepared=prepareDecision(current,c.mode,c.note,c.override,c.email);}
  catch(e){throw new ApiError(400,e instanceof Error?e.message:'Commande invalide.');}
  if(JSON.stringify(prepared.body)!==JSON.stringify(c.body))throw new ApiError(400,'La commande préparée a changé.');
  const resolving=c.mode==='done'||c.mode==='not-done';
  const r=await postOwnerCommand('/api/approvals/'+c.id+(resolving?'/resolve':''),prepared.body,fetcher);
  if(typeof r.message!=='string'||!r.message.trim()||typeof r.status!=='string'||!['pending','review','processing','uncertain','approved','rejected','executed','error'].includes(r.status))throw new UncertainWriteError();
  const confirmed=c.mode==='done'?r.status==='executed':c.mode==='not-done'?r.status==='pending':c.mode==='approve'?['approved','executed'].includes(r.status):r.status==='rejected';
  return {status:r.status,message:r.message,confirmed};
}
