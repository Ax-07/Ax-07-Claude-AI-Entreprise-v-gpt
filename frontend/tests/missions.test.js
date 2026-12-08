import assert from 'node:assert/strict';
import test from 'node:test';
import {parseMissions,parseMissionDetail,parseObjectives,parseActivities,filterMissions,filterObjectives,taskTree} from '../src/features/missions/model.ts';
import {getMissions,getMission,getObjectives,getActivities} from '../src/api/missions.ts';
import {ApiError} from '../src/api/agents.ts';
const m={kind:'objectif',id:1,title:'Été',text:'Préparer été',activity:null,state:'En cours',status:'active',declared_done:false,archived:false,to_check:false,pm:true,counts:{pending:1,running:0,blocked:0,done:1,failed:0},total:2,progress:50,cost_usd:.04,issues:[],waiting:[],owner_check:null,owner_note:null,checked_at:null,last_activity:null,pm_summary:null};
const task={id:1,parent_id:null,title:'Test',agent:'pdg',status:'done',outcome:null,result:'<script>texte</script>',cost_usd:.04};
const detail={...m,tasks:[task],decisions:[],events:[]};
const objective={id:1,text:'Préparer été',status:'active',activity:null,tasks_total:2,tasks_done:1,owner_check:null};
const activities=[{id:null,name:'Transverse'},{id:'services',name:'Services'}];
test('missions : identité composée, filtres historiques, distinction essai/réel',()=>{
  const rows=parseMissions([m,{...m,kind:'commande',test:true},{...m,id:2,archived:true,status:'archived'},{...m,id:3,to_check:true,issues:['anomalie']}]);
  assert.equal(rows.length,4);assert.equal(filterMissions(rows,'open','ete','all').length,3);assert.equal(filterMissions(rows,'todo','','all').length,1);assert.equal(filterMissions(rows,'archived','','all').length,1);assert.equal(filterMissions(rows,'issues','','all').length,1);assert.equal(filterMissions(rows,'all','','commande')[0].test,true);
  assert.equal(parseMissions([m,m]),null);assert.equal(parseMissions([{...m,progress:101}]),null);
});
test('dossier : refuse mauvaise identité, garde orphelins et cycles sans répétition',()=>{
  const d=parseMissionDetail(detail,{kind:'objectif',id:1});assert.equal(d.tasks[0].result,'<script>texte</script>');
  assert.equal(parseMissionDetail(detail,{kind:'commande',id:1}),null);
  assert.equal(parseMissionDetail({...detail,tasks:[task,task]},{kind:'objectif',id:1}),null);
  const tree=taskTree([task,{...task,id:2,parent_id:1},{...task,id:3,parent_id:99},{...task,id:4,parent_id:5},{...task,id:5,parent_id:4}]);
  assert.deepEqual(tree.map(x=>x.task.id),[1,2,3,4,5]);assert.equal(tree[1].depth,1);
});
test('objectifs et activités : contrat et recherche accentuée',()=>{
  const rows=parseObjectives([objective]);assert.equal(filterObjectives(rows,'ete','active','').length,1);assert.equal(filterObjectives(rows,'ete','paused','all').length,0);
  assert.deepEqual(parseActivities(activities),activities);assert.equal(parseObjectives([{...objective,id:'1'}]),null);
});
test('lecture locale GET uniquement, signal, refus de session et contrat',async()=>{
  const signal=new AbortController().signal;
  for(const [path,value,get] of [['/api/missions',[m],getMissions],['/api/missions/objectif/1',detail,o=>getMission({kind:'objectif',id:1},o)],['/api/objectives',[objective],getObjectives],['/api/activities',activities,getActivities]]){
    assert.ok(await get({signal,fetcher:async(url,opts)=>{assert.equal(url,path);assert.equal(opts.method,'GET');assert.equal(opts.credentials,'same-origin');assert.equal(opts.redirect,'error');assert.equal(opts.cache,'no-store');assert.equal(opts.signal,signal);assert.equal(opts.body,undefined);return new Response(JSON.stringify(value));}}));
    await assert.rejects(get({fetcher:async()=>new Response(null,{status:403})}),e=>e instanceof ApiError&&e.status===403);
    await assert.rejects(get({fetcher:async()=>new Response('{}')}),e=>e instanceof ApiError&&e.status===502);
  }
  assert.throws(()=>getMission({kind:'../',id:1}),e=>e instanceof ApiError&&e.status===400);
});
