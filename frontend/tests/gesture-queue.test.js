import test from 'node:test';
import assert from 'node:assert/strict';
import {GestureQueue} from '../src/features/studio/gesture-queue.ts';
const tick=()=>new Promise(resolve=>setImmediate(resolve));
test('only latest pending movement is sent and cancellation rejects late pixels',async()=>{
 const sent=[],painted=[],resolve=[];let idle=0;
 const queue=new GestureQueue(v=>{sent.push(v);return new Promise(r=>resolve.push(r));},(r,v)=>painted.push([r,v]),()=>assert.fail(),()=>idle++);
 queue.push(1);queue.push(2);queue.push(3);
 assert.deepEqual(sent,[1]);resolve.shift()(10);await tick();
 assert.deepEqual(sent,[1,3]);assert.deepEqual(painted,[[10,1]]);
 queue.cancel();resolve.shift()(30);await tick();
 assert.deepEqual(painted,[[10,1]]);assert.equal(queue.busy,false);assert.equal(idle,1);
});
test('close prevents late publication',async()=>{
 let resolve;const queue=new GestureQueue(()=>new Promise(r=>resolve=r),()=>assert.fail(),()=>assert.fail(),()=>assert.fail());
 queue.push(1);queue.close();resolve(1);await tick();assert.equal(queue.busy,false);
});
