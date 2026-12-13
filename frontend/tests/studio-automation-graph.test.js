import test from 'node:test';
import assert from 'node:assert/strict';
import {graphPosition,moveGraphPoint,graphPath,graphHandles,moveGraphHandle,smoothGraph} from '../src/features/studio/automation-graph.ts';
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

test('Bezier temporal handles clamp to opposite handle and preserve other keys',()=>{
 const c=smoothGraph({interpolation:'linear',points:[{offset:0,value:0},{offset:24000,value:100000}]});
 assert.deepEqual(graphHandles(c,0),[{side:'out',offset:8000,value:0}]);
 const n=moveGraphHandle(c,0,'out',24000,50000,24000,'volume');
 assert.equal(n.points[0].out_time,2000000000);
 assert.equal(n.points[0].out_value,50000);
 assert.deepEqual(n.points[1],c.points[1]);
 assert.equal(c.points[0].out_value,0);
 assert.throws(()=>moveGraphHandle(c,0,'in',0,0,24000,'volume'));
 assert.match(graphPath(c,0,24000,'volume',90,100),/C30 100 60 0 90 0/);
});

test('visual graph uses signed position, scale and opacity ranges',()=>{
 assert.deepEqual(graphPosition(50,50,100,100,0,32000,8000,'x'),{offset:16000,value:0});
 assert.equal(graphPosition(0,0,100,100,0,32000,8000,'scale').value,200000);
 assert.equal(graphPosition(0,100,100,100,0,32000,8000,'scale').value,25000);
 assert.equal(graphPosition(0,100,100,100,0,32000,8000,'opacity').value,0);
 const c=smoothGraph({interpolation:'linear',points:[{offset:0,value:-100000},{offset:24000,value:100000}]});
 const n=moveGraphHandle(c,0,'out',8000,200000,32000,'x');
 assert.equal(n.points[0].out_value,100000);
 assert.match(graphPath(c,0,24000,'x',90,100),/C30 100 60 0 90 0/);
});
