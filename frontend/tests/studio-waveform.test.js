import test from 'node:test';
import assert from 'node:assert/strict';
import {columns,parseWaveform} from '../src/features/studio/waveform.ts';
test('stereo peak validation, trim and display aggregation',()=>{
 const asset={id:'a'.repeat(32),sha256:'b'.repeat(64),duration_ticks:400};
 const w={schema:1,asset_id:asset.id,sha256:asset.sha256,duration_ticks:400,peaks:[[-1,2,-3,4],[-5,6,-7,8],[-9,10,-11,12],[-13,14,-15,16]]};
 assert.equal(parseWaveform(w,asset),w);
 assert.deepEqual(columns(w,100,200,2),w.peaks.slice(1,3));
 assert.deepEqual(columns(w,0,400,1),[[-13,14,-15,16]]);
 assert.deepEqual(columns(w,300,200,2),[]);
 assert.equal(parseWaveform({...w,peaks:[[2,1,0,1]]},asset),null);
 assert.equal(parseWaveform({...w,sha256:'wrong'},asset),null);
});
