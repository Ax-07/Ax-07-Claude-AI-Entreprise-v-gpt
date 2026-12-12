import test from 'node:test';
import assert from 'node:assert/strict';
import {monitorAction,reconcileMonitor,releaseMonitor,serialMonitor,retainedSession} from '../src/features/studio/monitor-lifecycle.ts';
const id='a'.repeat(32),other='b'.repeat(32),sid='c'.repeat(32),next='d'.repeat(32);
const project={id,revision:5,document:{archived:false,tracks:[{clips:[{}]}]}};
const session=(patch={})=>({id:sid,project_id:id,revision:5,state:'ready',active:true,blocked:false,message:'',...patch});
const status=(s=null,patch={})=>({schema:1,enabled:true,busy:!!s&&(s.active||s.blocked),session:s,...patch});
test('choix initial : démarrer, adopter, attendre ou bloquer',()=>{
 assert.equal(monitorAction(status(),project),'open');
 assert.equal(monitorAction(status(session()),project),'adopt');
 assert.equal(monitorAction(status(session({state:'preparing'})),project),'adopt');
 assert.equal(monitorAction(status(session({revision:4,state:'stale'})),project),'wait');
 assert.equal(monitorAction(status(session({project_id:other})),project),'close');
 assert.equal(monitorAction(status(session({blocked:true})),project),'blocked');
 assert.equal(monitorAction(status(null,{busy:true}),project),'wait');
 assert.equal(monitorAction(status(null,{enabled:false}),project),'unavailable');
 const error=status(session({state:'error',active:false}));
 assert.equal(monitorAction(error,project),'error');
 assert.equal(monitorAction(error,project,true),'open');
});
test('changement de projet : fermeture une fois, attente puis ouverture',async()=>{
 const old=session({project_id:other}),opened=session({id:next,state:'preparing'});
 let current=status(old),closes=0,opens=0,waits=0;
 const port={status:async()=>current,close:async s=>{assert.equal(s.id,closes===0?sid:next);closes++;return current;},open:async p=>{assert.equal(p,project);opens++;return current=status(opened);},wait:async()=>{if(++waits===2)current=status({...old,active:false,state:'closed'});}};
 const lease={session:null};
 assert.equal(await reconcileMonitor(port,lease,project,()=>true),'ready');
 assert.equal(closes,1);assert.equal(opens,1);assert.equal(waits,2);assert.equal(lease.session.id,next);
 await releaseMonitor(port,lease);assert.equal(closes,2);
});
test('révision obsolète déjà arrêtée par serveur, sans close redondant',async()=>{
 let reads=0,opens=0;
 const opened=session({id:next,state:'preparing'});
 const port={status:async()=>status(session({revision:4,state:'stale',active:reads++===0})),close:async()=>assert.fail('close redondant'),open:async()=>{opens++;return status(opened);},wait:async()=>{}};
 assert.equal(await reconcileMonitor(port,{session:null},project,()=>true),'ready');assert.equal(opens,1);
});
test('annulation pendant POST : mémoriser la capacité confirmée pour libération',async()=>{
 let active=true,closed=0,current=status();
 const opened=session({state:'preparing'});
 const port={status:async()=>current,open:async()=>{active=false;return current=status(opened);},close:async s=>{assert.equal(s.id,sid);closed++;return current=status({...s,active:false,state:'closed'});},wait:async()=>{}};
 const lease={session:null};
 assert.equal(await reconcileMonitor(port,lease,project,()=>active),'cancelled');
 assert.equal(lease.session.id,sid);
 await releaseMonitor(port,lease);assert.equal(closed,1);assert.equal(lease.session,null);
});
test('pas de fermeture d’une session remplacée ni de démarrage pour un projet vide',async()=>{
 const lease={session:session()};
 const port={status:async()=>status(session({id:next})),close:async()=>assert.fail('close étranger'),open:async()=>assert.fail('open interdit'),wait:async()=>{}};
 await releaseMonitor(port,lease);
 assert.equal(lease.session,null);
 assert.equal(await reconcileMonitor(port,lease,{...project,document:{archived:false,tracks:[]}},()=>true),'empty');
});
test('échec de commande : aucun renvoi et file sérialisée même après rejet',async()=>{
 let calls=0;
 const port={status:async()=>status(),open:async()=>{calls++;throw Error('issue inconnue');},close:async()=>assert.fail(),wait:async()=>{}};
 await assert.rejects(reconcileMonitor(port,{session:null},project,()=>true),/issue inconnue/);assert.equal(calls,1);
 const order=[];
 const first=serialMonitor(async()=>{order.push(1);throw Error('échec');});
 const second=serialMonitor(async()=>{order.push(2);return true;});
 await assert.rejects(first);assert.equal(await second,true);assert.deepEqual(order,[1,2]);
});

test('canvas retained only within the same active session and project',()=>{
 const old=session({layout:{width:320,height:180,total:50,fps_num:25,fps_den:1}});
 const newer={...project,revision:6};
 assert.equal(retainedSession(old,old,newer,true),old);
 assert.equal(retainedSession(old,{...old,revision:6,state:'preparing'},newer,true),old);
 const ready={...old,revision:6};assert.equal(retainedSession(old,ready,newer,true),ready);
 assert.equal(retainedSession(old,{...old,id:next,state:'preparing'},newer,true),null);
 assert.equal(retainedSession(old,{...old,state:'stale'},newer,true),null);
 assert.equal(retainedSession(old,old,newer,false),null);
});
test('release a retained capability even after its revision changes',async()=>{
 const lease={session:session()};let closed=0;
 const port={status:async()=>status(session({revision:6})),close:async s=>{assert.equal(s.revision,6);closed++;},wait:async()=>{},open:async()=>assert.fail()};
 await releaseMonitor(port,lease);assert.equal(closed,1);
});
