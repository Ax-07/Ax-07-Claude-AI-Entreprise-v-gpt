import test from 'node:test';
import assert from 'node:assert/strict';
import {columns,parseWaveform,waveformGain,effectiveColumns,parseAudioEnvelopes,timelineEnvelopes} from '../src/features/studio/waveform.ts';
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

test('effective waveform combines volume and dB, including live draft and fades',()=>{
 const clip={duration:400,effects:{volume:50,gain_db:0}};
 const source=Array.from({length:4},()=>[-1000,2000,-3000,4000]);
 const volume={interpolation:'linear',points:[{offset:0,value:0},{offset:400,value:100000}]};
 const gain_db={interpolation:'hold',points:[{offset:0,value:0},{offset:200,value:6000}]};
 assert.equal(waveformGain(clip,0,{volume,gain_db}),0);
 assert.equal(waveformGain(clip,200,{volume,gain_db}),.5*10**(.3));
 assert.deepEqual(effectiveColumns(source,clip,{}).at(0),[-500,1000,-1500,2000]);
 const result=effectiveColumns(source,clip,{volume,gain_db});
 assert.deepEqual(result[0],[-125,250,-375,500]);
 assert.ok(result[3][3]>4000);
 assert.deepEqual(source[0],[-1000,2000,-3000,4000]);
 assert.equal(waveformGain({...clip,effects:{audio_in:100,audio_out:100}},50),.5);
 assert.equal(waveformGain({...clip,effects:{audio_out:100}},400),0);
 const moved={...volume,points:[{offset:0,value:0},{offset:200,value:100000}]};
 assert.ok(effectiveColumns(source,clip,{volume:moved})[1][1]>effectiveColumns(source,clip,{volume})[1][1]);
});
test('hold, Bezier and silence are reflected without mutating source peaks',()=>{
 const clip={duration:400};
 const hold={interpolation:'hold',points:[{offset:0,value:0},{offset:200,value:100000}]};
 const source=Array.from({length:4},()=>[-1000,1000,-2000,2000]);
 assert.equal(effectiveColumns(source,clip,{volume:hold})[0][1],0);
 assert.equal(effectiveColumns(source,clip,{volume:hold})[2][1],1000);
 const bezier={interpolation:'bezier',points:[{offset:0,value:0,in_value:0,out_value:0},{offset:400,value:100000,in_value:100000,out_value:100000}]};
 assert.ok(waveformGain(clip,100,{volume:bezier})<.25);
 assert.equal(waveformGain(clip,200,{volume:bezier}),.5);
 assert.ok(waveformGain(clip,300,{volume:bezier})>.75);
});

test('revision-bound compact envelopes prioritize drafts, deletion and live preview',()=>{
 const id='b'.repeat(32),aid='a'.repeat(32),pid='c'.repeat(32),key=pid+':2:'+id;
 const clip={id,asset_id:aid,duration:400};
 const base={id:pid,revision:2,document:{tracks:[{clips:[clip]}]}};
 const assets=new Map([[aid,{kind:'audio'}]]);
 const volume={interpolation:'hold',points:[{offset:0,value:100000}]};
 const quiet={interpolation:'hold',points:[{offset:0,value:0}]};
 const saved=parseAudioEnvelopes({project_id:pid,revision:2,envelopes:{[id]:{volume}}},base,assets);
 assert.deepEqual(saved,{[id]:{volume}});
 assert.equal(parseAudioEnvelopes({project_id:pid,revision:1,envelopes:{}},base,assets),null);
 assert.equal(parseAudioEnvelopes({project_id:pid,revision:2,envelopes:{[id]:{x:volume}}},base,assets),null);
 const draft={doc:{tracks:[{clips:[clip]}]},dirty:true};
 assert.equal(timelineEnvelopes(base,saved,{[key]:draft},null)[id].volume,undefined);
 assert.equal(timelineEnvelopes(base,saved,{}, {key,envelope:{volume:quiet}})[id].volume,quiet);
 assert.equal(timelineEnvelopes(base,saved,{}, {key:pid+':1:'+id,envelope:{volume:quiet}})[id].volume,volume);
 assert.equal(saved[id].volume,volume);
});
