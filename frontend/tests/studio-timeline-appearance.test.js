import test from 'node:test';
import assert from 'node:assert/strict';
import {TICKS} from '../src/features/studio/model.ts';
import {rulerTicks,rulerLabel,trackCode} from '../src/features/studio/timeline-appearance.ts';
test('timeline ruler uses bounded regular time increments',()=>{
 const marks=rulerTicks(10*TICKS,900/(10*TICKS));
 assert.deepEqual(marks.filter(t=>t.major).map(t=>t.tick),Array.from({length:11},(_,i)=>i*TICKS));
 for(const zoom of [1,2,4]) {
  const values=rulerTicks(3600*TICKS,900*zoom/(3600*TICKS));
  assert.ok(values.length>0&&values.length<=1000);
  assert.ok(values.every(t=>t.tick<=3600*TICKS));
 }
 assert.deepEqual(rulerTicks(10,0),[]);
 assert.equal(rulerLabel(65*TICKS),'1:05');
 assert.equal(trackCode('audio'),'A');
});
