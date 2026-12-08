import test from 'node:test';
import assert from 'node:assert/strict';
import {parseInbox,filterMail,inboxMetrics} from '../src/features/inbox/model.ts';
import {parseBoard,parseTicket,prepareTicket,matches,activeReply,duration} from '../src/features/support/model.ts';
import {getInbox,getSupport,executeSupport} from '../src/api/customer.ts';
import {supportMutationOptions,supportOptions,inboxOptions} from '../src/features/support/queries.ts';
import {ApiError} from '../src/api/agents.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
const mail={id:1,from_addr:'fixture@example.invalid',from_name:'École',subject:'Question',received_at:null,body:'<script>fixture</script>',status:'queued',reason:null,task_id:null};
const stamp='2026-12-08T10:00:00Z';
const raw={id:1,revision:1,email:mail.from_addr,name:'École',subject:'Question',state:'open',opened_at:stamp,updated_at:stamp,first_response_at:null,closed_at:null,response_hours:null,pending_reply:false,contact:null,order:null,messages:[{...mail,task:null,replies:[]}],events:[{event:'opened',actor:'systeme',inbox_id:1,approval_id:null,detail:'',created_at:stamp}]};
const stats={open:1,oldest_open_hours:2,answered_30d:0,opened_30d:1,median_response_hours_30d:null,average_response_hours_30d:null,closed_without_reply_30d:0};
const board={mode:'owner',state:'open',tickets:[raw],stats};
const res=(r,status=200)=>new Response(JSON.stringify(r),{status});
test('messagerie : projection, texte brut, recherche et limite',()=>{
  const rows=parseInbox([{...mail,extra:'private'}]);assert.equal(rows[0].extra,undefined);assert.equal(rows[0].body,mail.body);assert.equal(filterMail(rows,'ecole','queued').length,1);assert.equal(inboxMetrics(rows).waiting,1);assert.equal(parseInbox([mail,mail]),null);assert.equal(parseInbox(Array.from({length:101},(_,i)=>({...mail,id:i+1}))),null);
});
test('support réel : contrats, statistiques et contenu des réponses',()=>{
  assert.equal(parseBoard(board,'open').stats.open,1);assert.equal(parseBoard({...board,mode:'demo'},'open'),null);assert.equal(parseBoard(board,'closed'),null);assert.equal(parseTicket({...raw,messages:[{...raw.messages[0],body:'a'.repeat(4001)}]}),null);assert.equal(duration(null),'—');assert.equal(duration(-1),'Horodatage incohérent');
  const uncertain=parseTicket({...raw,messages:[{...raw.messages[0],replies:[{approval_id:4,status:'uncertain',subject:'s',body:'b',decided_at:null}]}]});assert.equal(activeReply(uncertain),true);assert.throws(()=>prepareTicket(uncertain,'close','Motif'));
});
test('fermeture motivée, réouverture et modification sans nouvelle révision',()=>{
  const t=parseTicket(raw);assert.throws(()=>prepareTicket(t,'close',' '));assert.throws(()=>prepareTicket(t,'reopen'));const intent=prepareTicket(t,'close','  Simple   merci ');assert.equal(intent.command.reason,'Simple merci');assert.ok(matches(t,intent));assert.equal(matches(parseTicket({...raw,messages:[...raw.messages,{...raw.messages[0],id:2}]}),intent),false);assert.equal(matches({...t,revision:2},intent),false);assert.equal(prepareTicket({...t,state:'closed'},'reopen').command.reason,'');
});
test('lecture locale, isolation de la démo, CSRF et annulation',async()=>{
  let n=0;const signal=new AbortController().signal;
  assert.equal((await getInbox({signal,fetcher:async(url,opts)=>{assert.equal(opts.method,'GET');assert.equal(opts.signal,signal);assert.equal(opts.credentials,'same-origin');if(++n===1){assert.equal(url,'/api/business/crm');return res({mode:'owner'});}assert.equal(url,'/api/inbox');return res([mail]);}})).length,1);
  n=0;await assert.rejects(getInbox({fetcher:async()=>{n++;return res({mode:'demo'});}}),ApiError);assert.equal(n,1);
  assert.equal((await getSupport('open',{fetcher:async(url,opts)=>{assert.equal(url,'/api/business/support');assert.equal(opts.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(opts.body),{action:'support_board',state:'open'});return res(board);}})).tickets.length,1);
  await assert.rejects(getSupport('open',{fetcher:async()=>res({mode:'demo'})}),ApiError);
});
test('écriture : relecture exacte, transition serveur, issue incertaine sans retry',async()=>{
  const intent=prepareTicket(parseTicket(raw),'close','Merci');let n=0;
  assert.equal((await executeSupport(intent,{fetcher:async(url,opts)=>{if(++n===1)return res(board);assert.equal(opts.method,'POST');assert.equal(opts.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(opts.body),intent.command);return res({...raw,state:'closed',closed_at:stamp,revision:2});}})).state,'closed');assert.equal(n,2);
  n=0;await assert.rejects(executeSupport(intent,{fetcher:async()=>{n++;return res({...board,tickets:[{...raw,messages:[...raw.messages,{...raw.messages[0],id:2}]}]});}}),ApiError);assert.equal(n,1);
  n=0;await assert.rejects(executeSupport(intent,{fetcher:async()=>++n===1?res(board):res({},500)}),UncertainWriteError);assert.equal(n,2);
  assert.equal(supportMutationOptions().retry,false);assert.equal(supportMutationOptions().networkMode,'always');for(const opt of [inboxOptions(),supportOptions('open')]){assert.equal(opt.gcTime,0);assert.equal(opt.refetchInterval({state:{error:new ApiError(401,'session')}}),false);}
});
