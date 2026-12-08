import test from 'node:test';
import assert from 'node:assert/strict';
import {parseMeta,parseSettings,variantOf,validCommand,agentsOf,poleStats,stateOf,parseTasks,recentTasks} from '../src/features/city/model.ts';
import {getMeta,getMap,getRecentTasks,saveMap,getArtwork} from '../src/api/city.ts';
import {safeAttribute} from '../src/features/city/artwork.ts';
import {ApiError} from '../src/api/agents.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
const p={id:'hq',name:'HQ',color:'#818cf8',role:'Direction',desc:'Fixture',planned:false,variants:[{L:'A',name:'A',text:'a'},{L:'B',name:'B',text:'b'}]},q={id:'direction',name:'Direction',color:'#818cf8',poles:['hq']};
const raw={poles:[p],quarters:[q],agents_of_pole:{hq:['pdg','chef_projet']},default_variants:{hq:'A'}},meta=parseMeta(raw),settings={view:'ville',variants:{}};
const res=(v,status=200)=>new Response(JSON.stringify(v),{status});
test('carte : métadonnées, regroupement et variantes autorisées',()=>{
  assert.equal(meta.poles.length,1);assert.equal(parseMeta({...raw,default_variants:{hq:'Z'}}),null);
  assert.equal(parseMeta({...raw,quarters:[q,{...q,id:'other'}]}),null);
  assert.equal(variantOf(meta,{view:'ville',variants:{hq:'I'}},p),'A');
  assert.equal(validCommand(meta,{pole:'hq',variant:'B'}),true);assert.equal(validCommand(meta,{pole:'hq',variant:'I'}),false);assert.equal(validCommand(meta,{view:'real'}),false);
  assert.equal(parseSettings({view:'bureaux',variants:{hq:'B'}}).view,'bureaux');
});
test('agrégats : HQ multi-agents, supervision, robots plafonnés',()=>{
  const a=[{name:'pdg',title:'PDG',state:'running',pending:2,current:{title:'fixture'},blocked:1,decisions:2},{name:'chef_projet',title:'Chef',state:'waiting',pending:3},{name:'other',title:'Other',state:'idle'}];
  const team=agentsOf(meta,'hq',a);assert.equal(team.length,2);assert.deepEqual(poleStats(team),{active:6,blocked:1,decisions:2,running:true,waiting:true,robots:4});
  assert.equal(stateOf(p,team,'supervision').label,'Bloqué');assert.equal(stateOf(p,team,'activity').label,'En cours');assert.equal(stateOf(p,[],'city').label,'Données indisponibles');
});
test('SVG : références locales seulement, pas de style, script ou liens externes',()=>{
  assert.equal(safeAttribute('fill','url(#fixture)'),true);assert.equal(safeAttribute('fill','url(https://example.invalid/x)'),false);assert.equal(safeAttribute('style','display:block'),false);assert.equal(safeAttribute('onload','x'),false);assert.equal(safeAttribute('href','#x'),false);assert.equal(safeAttribute('transform','translate(5 6)'),true);
});
test('lectures carte et tâches : chemins fixes, données limitées',async()=>{
  const t={id:1,title:'Fixture',agent:'pdg',status:'done',updated_at:'2026-12-08',objective_id:null};let n=0;
  const fetcher=async(url,o)=>{n++;assert.equal(o.method,'GET');assert.equal(o.credentials,'same-origin');if(url==='/carte.json')return res(raw);if(url==='/api/map')return res(settings);if(url==='/carte.svg')return new Response('<svg/>',{headers:{'Content-Type':'image/svg+xml'}});assert.equal(url,'/api/tasks?limit=4&agent=pdg');return res([t]);};
  assert.ok(await getMeta({fetcher}));assert.deepEqual(await getMap({fetcher}),settings);assert.equal(await getArtwork({fetcher}),'<svg/>');assert.equal((await getRecentTasks(['pdg'],{fetcher}))[0].id,1);assert.equal(n,4);
  assert.equal(parseTasks([t],'other'),null);assert.equal(recentTasks([[t,{...t,id:2}]] )[0].id,2);
});
test('écriture limitée des préférences serveur et confirmation du retour',async()=>{
  let n=0;assert.equal((await saveMap(meta,{pole:'hq',variant:'B'},{fetcher:async(url,o)=>{n++;assert.equal(url,'/api/map');assert.equal(o.method,'POST');assert.equal(o.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(o.body),{pole:'hq',variant:'B'});return res({ok:true,view:'ville',variants:{hq:'B'}});}})).variants.hq,'B');assert.equal(n,1);
  await assert.rejects(saveMap(meta,{pole:'hq',variant:'I'},{fetcher:async()=>{throw Error('interdit');}}),ApiError);
  await assert.rejects(saveMap(meta,{view:'bureaux'},{fetcher:async()=>res({ok:true,...settings})}),UncertainWriteError);
});
