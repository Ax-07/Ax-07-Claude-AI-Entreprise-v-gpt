import test from 'node:test';
import assert from 'node:assert/strict';
import {trajectory} from '../src/features/studio/automation-trajectory.ts';
const curve=(a,b,interpolation='linear')=>({interpolation,points:[{offset:0,value:a},{offset:100,value:b}]});
const clip={id:'a',asset_id:'b',start:200,source_in:0,duration:200,effects:{y:10},automation:{x:curve(-25000,25000)}};
test('coordinates match centered monitor and local time',()=>{
 const t=trajectory(clip,250,320,180);
 assert.deepEqual(t.keys.map(p=>[p.x,p.y]),[[80,108],[240,108]]);
 assert.equal(t.current.x,160);assert.equal(t.current.y,108);
 assert.equal(trajectory(clip,400,320,180).current,null);
});
test('hold discontinuity has separate segment with no false connecting line',()=>{
 const t=trajectory({...clip,automation:{x:curve(-25000,25000,'hold')}},300,320,180);
 assert.equal(t.segments[0].at(-1).x,80);
 assert.equal(t.segments[1][0].x,240);
 assert.equal(t.current.x,240);
});
test('union of key times and static-only gate',()=>{
 const t=trajectory({...clip,automation:{...clip.automation,y:{interpolation:'linear',points:[{offset:50,value:0},{offset:150,value:10000}]}}},250,320,180);
 assert.deepEqual(t.keys.map(p=>[p.offset,p.keyX,p.keyY]),[[0,true,false],[50,false,true],[100,true,false],[150,false,true]]);
 assert.equal(trajectory({...clip,automation:undefined},250,320,180),null);
});
