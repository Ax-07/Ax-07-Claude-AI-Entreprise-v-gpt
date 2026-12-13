import test from 'node:test';
import assert from 'node:assert/strict';
import {validCurve,evaluate,upsertPoint,HANDLE_UNIT,MAX_POINTS} from '../src/features/studio/automation-curves.ts';
const curve={interpolation:'linear',points:[{offset:0,value:-50000},{offset:240000,value:50000}]};
test('candidate automation: linear, hold, boundaries and exact keys',()=>{
 assert.ok(validCurve(curve,240000,'x'));
 assert.equal(evaluate(curve,120000),0);assert.equal(evaluate(curve,-1),-50000);assert.equal(evaluate(curve,240001),50000);
 assert.equal(evaluate({...curve,interpolation:'hold'},239999),-50000);
 assert.equal(evaluate({...curve,interpolation:'hold'},240000),50000);
});
test('candidate automation: free temporal Bezier matches Python fixture',()=>{
 const c={interpolation:'bezier',points:[{offset:0,value:0,in_value:0,out_value:0,out_time:0},{offset:960000,value:100000,in_value:100000,out_value:100000,in_time:HANDLE_UNIT/2}]};
 assert.ok(validCurve(c,960000,'opacity'));assert.ok(Math.abs(evaluate(c,300000)-50000)<1e-6);
 assert.equal(validCurve({...c,points:[{...c.points[0],out_time:HANDLE_UNIT},c.points[1]]},960000,'opacity'),false);
});
test('candidate automation: keyframe insertion and replacement are immutable',()=>{
 const a=upsertPoint(undefined,0,10000,240000,'x'),b=upsertPoint(a,120000,30000,240000,'x'),c=upsertPoint(b,0,20000,240000,'x');
 assert.equal(a.points.length,1);assert.equal(b.points[0].value,10000);assert.equal(c.points[0].value,20000);assert.equal(evaluate(c,60000),25000);
 assert.throws(()=>upsertPoint(c,240001,0,240000,'x'));assert.throws(()=>upsertPoint(c,0,100001,240000,'x'));
});
test('candidate automation: reject invalid values, unknown fields, duplicates and quotas',()=>{
 for(const points of [[{offset:0,value:true}],[{offset:0,value:1.5}],[{offset:0,value:0,extra:1}],[{offset:0,value:0},{offset:0,value:1}],Array.from({length:MAX_POINTS+1},(_,offset)=>({offset,value:0}))])assert.equal(validCurve({interpolation:'linear',points},240000,'x'),false);
 assert.equal(validCurve(curve,240000,'rotation'),false);
});
test('candidate automation: mixed segments match Python fixture',()=>{
 const c={interpolation:'mixed',points:[0,60000,20000,100000].map((value,i)=>({offset:i*240000,value,in_value:value,out_value:value,segment:['linear','hold','bezier','linear'][i]}))};
 assert.ok(validCurve(c,960000,'opacity'));assert.equal(evaluate(c,120000),30000);assert.equal(evaluate(c,479999),60000);assert.equal(evaluate(c,480000),20000);assert.equal(evaluate(c,540000),32500);
});
