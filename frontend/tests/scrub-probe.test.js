import test from 'node:test';
import assert from 'node:assert/strict';
import {scrubTargets,scrubPath,runScrubProbe} from '../src/features/studio/scrub-probe.ts';
test('trajectoires bornées, inversion et cible exacte',()=>{
 const targets=scrubTargets(345);
 assert.equal(targets.length,10);assert.equal(targets[0],344);assert.equal(targets[9],0);
 assert.ok(targets.every(x=>x>=0&&x<345));
 const forward=scrubPath(0,100),back=scrubPath(100,0);
 assert.ok(forward[4]<forward[3]);assert.ok(back[4]>back[3]);
 assert.equal(forward.at(-1),100);assert.equal(back.at(-1),0);
});
function fixture({stuck=false,cancelAt=Infinity,failAt=Infinity}={}){
 let now=0,moves=0,releases=0;
 const state={position:0,painted:0,scrubbing:false,playing:false,failed:false,draws:0};
 let target=null,readyAt=Infinity;
 const port={
  read:()=>({...state}),now:()=>now,cancelled:()=>now>=cancelAt,
  move:pos=>{moves++;state.position=pos;state.scrubbing=true;state.painted=pos;state.draws++;},
  release:pos=>{releases++;state.position=pos;state.scrubbing=false;target=pos;readyAt=now+35;},
  wait:async ms=>{now+=ms;if(now>=failAt)state.failed=true;if(!stuck&&now>=readyAt){state.painted=target;state.draws++;readyAt=Infinity;}}
 };
 return {port,counts:()=>({moves,releases})};
}
test('dix gestes, confirmation exacte et latence observée par polling',async()=>{
 const f=fixture(),r=await runScrubProbe(345,f.port);
 assert.equal(r.status,'ok');assert.equal(r.completed,10);
 assert.deepEqual(f.counts(),{moves:70,releases:10});
 assert.equal(r.release_observed.p95_ms,40);
 assert.equal(r.intermediate_canvas_updates,70);
});
test('timeout, annulation et panne ne relancent aucune commande',async()=>{
 const stuck=fixture({stuck:true}),r=await runScrubProbe(345,stuck.port);
 assert.equal(r.status,'error');assert.equal(r.completed,0);assert.equal(stuck.counts().releases,1);
 const cancel=fixture({cancelAt:45}),c=await runScrubProbe(345,cancel.port);
 assert.equal(c.status,'cancelled');assert.equal(cancel.counts().releases,0);
 const fail=fixture({failAt:50}),e=await runScrubProbe(345,fail.port);
 assert.equal(e.status,'error');assert.equal(fail.counts().releases,0);
});
