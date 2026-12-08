import test from 'node:test';
import assert from 'node:assert/strict';
import {parseBoard,parseCampaign,createIntent,updateIntent,actionIntent,validateIntent,filterCampaigns} from '../src/features/marketing/model.ts';
import {getMarketing,executeMarketing} from '../src/api/marketing.ts';
import {marketingOptions,marketingMutationOptions} from '../src/features/marketing/queries.ts';
import {ApiError} from '../src/api/agents.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
const stamp='2026-12-08T10:00:00Z',p={contact_id:2,email:'fixture@example.invalid',name:'Fixture',basis:'consent'};
const counts={sent:0,pending:0,refused:0,failed:0,uncertain:0,bounced:0,opposed_since:0,replies:0};
const raw={id:1,revision:1,name:'École',tag:'clients',brief:'Fixture',subject:'Objet',body:'Texte',state:'draft',text_source:'owner',created_at:stamp,updated_at:stamp,prepared_at:null,task:null,counts,recipients:[],events:[],audience:{eligible:[p],excluded:[{contact_id:3,email:'stop@example.invalid',name:'STOP',why:'opposition (STOP)'}]}};
const board={mode:'owner',campaigns:[raw],tags:['clients']},c=parseCampaign(raw),b=parseBoard(board),res=(v,status=200)=>new Response(JSON.stringify(v),{status});
const recipient={id:1,contact_id:2,email:p.email,basis:p.basis,approval_id:4,status:'pending',state:'pending',decided_at:null,opposed:false,replied:false};
const prepared={...raw,state:'prepared',revision:2,prepared_at:stamp,recipients:[recipient],counts:{...counts,pending:1}};
test('contrat réel, audience serveur et données projetées',()=>{
  assert.equal(b.campaigns[0].audience.eligible.length,1);assert.equal(c.audience.excluded[0].why,'opposition (STOP)');assert.equal(parseBoard({...board,mode:'demo'}),null);
  assert.equal(parseCampaign({...raw,audience:{...raw.audience,eligible:[{...p,basis:'unknown'}]}}),null);
  assert.equal(parseCampaign({...raw,audience:{eligible:[p],excluded:[{...p,why:'STOP'}]}}),null);
  assert.equal(filterCampaigns(b.campaigns,'ecole','draft').length,1);assert.equal(parseCampaign({...raw,secret:'fixture'}).secret,undefined);
});
test('brouillon et révision, limites, pas de préparation avec agent actif',()=>{
  assert.equal(createIntent(' Test ','Clients','Brief').command.name,'Test');assert.throws(()=>createIntent('','clients',''));
  assert.throws(()=>updateIntent(c,{...c,body:'a'.repeat(8001)}));
  assert.equal(updateIntent(c,{...c,subject:'  Nouveau  texte '}).command.subject,'Nouveau texte');
  assert.equal(actionIntent(c,'campaign_prepare').command.confirm,true);
  assert.throws(()=>actionIntent({...c,task:{id:5,status:'running'}},'campaign_prepare'));
  assert.throws(()=>actionIntent({...c,audience:{eligible:[],excluded:[]}},'campaign_prepare'));
  assert.throws(()=>actionIntent(parseCampaign({...prepared,recipients:[{...recipient,status:'uncertain',state:'uncertain'}]}),'campaign_cancel'));
  assert.throws(()=>validateIntent(b,{command:{action:'campaign_send',id:1,confirm:true},reviewed:c}));
});
test('relecture exacte de l’audience, même sans révision modifiée',()=>{
  const i=actionIntent(c,'campaign_prepare');assert.deepEqual(validateIntent(b,i),i.command);
  assert.throws(()=>validateIntent(parseBoard({...board,campaigns:[{...raw,audience:{eligible:[],excluded:[]}}]}),i));
});
test('port marketing réel, création des demandes sans envoi et résultat exact',async()=>{
  let n=0;const i=actionIntent(c,'campaign_prepare');
  const r=await executeMarketing(i,{fetcher:async(url,opts)=>{assert.equal(url,'/api/business/marketing');assert.equal(opts.method,'POST');assert.equal(opts.headers['X-AI-Studio'],'1');assert.equal(opts.credentials,'same-origin');if(++n===1){assert.deepEqual(JSON.parse(opts.body),{action:'marketing_board'});return res(board);}assert.deepEqual(JSON.parse(opts.body),i.command);return res(prepared);}});
  assert.equal(n,2);assert.match(r.message,/Rien n’est envoyé/);
  n=0;const changed=await executeMarketing(i,{fetcher:async()=>++n===1?res(board):res({...prepared,recipients:[{...recipient,contact_id:9,email:'other@example.invalid'}]})});assert.match(changed.message,/Audience différente/);
  n=0;await assert.rejects(executeMarketing(i,{fetcher:async()=>{n++;return res({...board,campaigns:[{...raw,revision:2}]});}}),ApiError);assert.equal(n,1);
  await assert.rejects(getMarketing({fetcher:async()=>res({mode:'demo'})}),ApiError);
});
test('rédaction et annulation : réponses natives, pas de retry',async()=>{
  let n=0;assert.ok(await executeMarketing(actionIntent(c,'campaign_ask_agent'),{fetcher:async()=>++n===1?res(board):res({...raw,revision:2,task:{id:9,status:'pending'}})}));
  n=0;await assert.rejects(executeMarketing(actionIntent(c,'campaign_cancel'),{fetcher:async()=>++n===1?res(board):res({},500)}),UncertainWriteError);assert.equal(n,2);
  assert.equal(marketingMutationOptions().retry,false);assert.equal(marketingMutationOptions().networkMode,'always');assert.equal(marketingOptions().gcTime,0);assert.equal(marketingOptions().refetchInterval({state:{error:new ApiError(401,'session')}}),false);
});
