import test from 'node:test';
import assert from 'node:assert/strict';
import {parseProspects,filterProspects,prospectMetrics,safeSource} from '../src/features/prospects/model.ts';
import {getProspects} from '../src/api/prospects.ts';
import {parseBoard,prepareMove,stageTargets,parseEuros,validateCommand} from '../src/features/pipeline/model.ts';
import {getPipeline,executePipeline} from '../src/api/pipeline.ts';
import {pipelineMutationOptions} from '../src/features/pipeline/queries.ts';
import {ApiError} from '../src/api/agents.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
const prospect={id:1,email:'fixture@example.invalid',company:'École',name:'',site:'',source:'https://example.invalid',offer:'',notes:'',status:'stop',objective_id:null,first_contact_at:null,last_contact_at:null,replied_at:null,next_action_at:null};
const p={prospects:[prospect],counts:{stop:1,nouveau:2}};
const res=(body,status=200)=>new Response(JSON.stringify(body),{status});
const fields={title:'Fixture',agent:'ventes',amount_cents:10000,close_on:'',priority:3,next_action:'',notes:''};
const opp={...fields,id:1,revision:1,stage_id:1,contact_id:2,email:prospect.email,opposed:false,contact_archived:0,loss_reason:'',reminders:[],quotes:[]};
const raw={mode:'owner',authorization:false,currency:'EUR',today:'2026-12-08',revision:1,agents:['ventes'],stages:[{id:1,name:'Nouveau',kind:'open',probability:5,archived:0},{id:2,name:'Qualifié',kind:'open',probability:15,archived:0},{id:3,name:'Gagné',kind:'won',probability:100,archived:0},{id:4,name:'Perdu',kind:'lost',probability:0,archived:0}],opportunities:[opp],stats:{open:1,won:0,lost:0,due:0,open_cents:10000,weighted_cents:500,won_cents:0},analytics:{horizons:[]},quotes:{pending_cents:0,accepted_rate_bps:null}};
const board=parseBoard(raw);
test('prospects : compteurs globaux, limite visible, recherche et STOP',()=>{
  const parsed=parseProspects(p);assert.equal(prospectMetrics(parsed).total,3);assert.equal(filterProspects(parsed.prospects,'active','','').length,0);assert.equal(filterProspects(parsed.prospects,'closed','ecole','stop').length,1);assert.equal(safeSource('javascript:alert(1)'),null);assert.equal(safeSource('https://user:pass@example.invalid'),null);assert.ok(safeSource(prospect.source));assert.equal(parseProspects({...p,prospects:[{...prospect,status:'unknown'}]}),null);
});
test('prospection : deux GET de lecture, démo exclue',async()=>{
  let n=0;assert.equal((await getProspects({fetcher:async(url,opts)=>{assert.equal(opts.method,'GET');assert.equal(opts.credentials,'same-origin');assert.equal(opts.redirect,'error');if(++n===1){assert.equal(url,'/api/business/crm');return res({mode:'owner'});}assert.equal(url,'/api/prospects');return res(p);}})).prospects.length,1);
  n=0;await assert.rejects(getProspects({fetcher:async()=>{n++;return res({mode:'demo'});}}),ApiError);assert.equal(n,1);
});
test('pipeline : modèle réel, centimes exacts et transitions interdites',()=>{
  assert.equal(board.opportunities.length,1);assert.equal(parseBoard({...raw,mode:'demo'}),null);assert.equal(parseBoard({...raw,opportunities:[{...opp,stage_id:999}]}),null);assert.equal(parseEuros('12,34'),1234);assert.throws(()=>parseEuros('1.001'));
  const o=board.opportunities[0];assert.deepEqual(stageTargets(board,o).map(s=>s.id),[2,4]);assert.throws(()=>prepareMove(board,o,3,''));assert.throws(()=>prepareMove(board,o,4,''));assert.equal(prepareMove(board,o,4,'Budget').loss_reason,'Budget');assert.throws(()=>prepareMove(board,{...o,reminders:[{id:1,state:'pending'}]},4,'Budget'));
  assert.throws(()=>validateCommand(board,{action:'pipeline_move',id:1,revision:2,stage_id:2,board_revision:1,loss_reason:''}));
});
test('pipeline : relecture, CSRF, révision, aucune victoire manuelle ou répétition',async()=>{
  const command=prepareMove(board,board.opportunities[0],2,'');let n=0;
  assert.ok(await executePipeline(command,{fetcher:async(url,opts)=>{assert.equal(url,'/api/business/pipeline');assert.equal(opts.method,'POST');assert.equal(opts.credentials,'same-origin');assert.equal(opts.headers['X-AI-Studio'],'1');if(++n===1){assert.deepEqual(JSON.parse(opts.body),{action:'pipeline_board'});return res(raw);}assert.deepEqual(JSON.parse(opts.body),command);return res({revision:2});}}));assert.equal(n,2);
  n=0;await assert.rejects(executePipeline({...command,stage_id:3},{fetcher:async()=>{n++;return res(raw);}}),ApiError);assert.equal(n,1);
  n=0;await assert.rejects(executePipeline(command,{fetcher:async()=>{n++;return res({...raw,revision:2});}}),ApiError);assert.equal(n,1);
  n=0;await assert.rejects(executePipeline(command,{fetcher:async()=>++n===1?res(raw):res({},500)}),UncertainWriteError);assert.equal(n,2);
  await assert.rejects(getPipeline({fetcher:async()=>res({...raw,mode:'demo'})}),ApiError);
  const opts=pipelineMutationOptions();assert.equal(opts.retry,false);assert.equal(opts.networkMode,'always');assert.equal(opts.gcTime,0);
});
test('création par identité CRM exacte, champs et révision serveur',async()=>{
  const command={action:'pipeline_create',email:opp.email,stage_id:1,board_revision:1,fields};let n=0;
  assert.ok(await executePipeline(command,{fetcher:async(url,opts)=>{n++;if(n===1)return res(raw);if(n===2){assert.equal(opts.method,'GET');return res({mode:'owner'});}if(n===3){assert.equal(url,'/api/business/crm');assert.deepEqual(JSON.parse(opts.body),{action:'lookup',entity:'contact',key:opp.email});return res({row:{id:2,email:opp.email,archived:0}});}assert.deepEqual(JSON.parse(opts.body),{action:'pipeline_create',contact_id:2,stage_id:1,board_revision:1,fields});return res({id:9});}}));assert.equal(n,4);
});
