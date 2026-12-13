import test from 'node:test';
import assert from 'node:assert/strict';
import {graphPosition,moveGraphPoint,graphPath} from '../src/features/studio/automation-graph.ts';
test('graph coordinates snap to absolute frame grid and clamp to clip',()=>{
 assert.deepEqual(graphPosition(100,50,100,100,8000,24000,8000,'volume'),{offset:16000,value:50000});
 assert.deepEqual(graphPosition(-1,-1,100,100,0,24000,8000,'gain_db'),{offset:0,value:12000});
});
test('graph key movement is immutable and cannot cross neighbors',()=>{
 const c={interpolation:'linear',points:[{offset:0,value:0},{offset:8000,value:50000},{offset:24000,value:100000}]};
 const n=moveGraphPoint(c,8000,{offset:16000,value:25000},32000,'volume');
 assert.equal(n.points[1].offset,16000);assert.equal(c.points[1].offset,8000);
 assert.throws(()=>moveGraphPoint(c,8000,{offset:24000,value:0},32000,'volume'));
 assert.match(graphPath({...c,interpolation:'hold'},0,32000,'volume',100,100),/H25V50/);
});
