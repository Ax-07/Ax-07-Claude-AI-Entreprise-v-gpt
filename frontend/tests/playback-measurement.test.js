import test from 'node:test';
import assert from 'node:assert/strict';
import {latency,PlaybackMeasurement,ScrubMeasurement} from '../src/features/studio/playback-measurement.ts';
test('latences médiane paire, P95 nearest rank, absence de données',()=>{
 assert.equal(latency([]),null);
 assert.deepEqual(latency([4,1,3,2]),{samples:4,median_ms:2.5,p95_ms:4,max_ms:4});
 assert.equal(latency(Array.from({length:100},(_,i)=>i+1)).p95_ms,95);
});
test('image initiale déjà peinte non comptée comme saut, lag signé',()=>{
 const m=new PlaybackMeasurement(0,true,100);
 m.record({position:1,httpMs:12,paintMs:2,audioPosition:2});
 m.record({position:3,httpMs:20,paintMs:3,audioPosition:2});
 const report=m.finish(200,'end');
 assert.equal(report.newly_drawn_frames,2);assert.equal(report.skipped_frames,1);
 assert.equal(report.canvas_updates_per_second,20);
 assert.equal(report.request_plus_canvas.median_ms,18.5);
 assert.equal(report.audio_render_lag_min_frames,-1);assert.equal(report.audio_render_lag_max_frames,1);
});
test('première image non peinte et lecture sans audio',()=>{
 const m=new PlaybackMeasurement(0,false,0);
 m.record({position:2,httpMs:5,paintMs:1});
 assert.equal(m.finish(100,'pause').skipped_frames,2);
 assert.equal(m.finish(100,'pause').audio_render_lag_max_frames,null);
});
test('scrub : seule la cible finale stabilisée compte, annulation et reset',()=>{
 const m=new ScrubMeasurement();
 m.release(30,10,100);
 assert.equal(m.painted(20,105),false);assert.equal(m.report(),null);
 assert.equal(m.painted(30,120),true);
 m.release(30,30,125);assert.equal(m.report().median_ms,10);
 m.release(40,30,130);m.cancel();assert.equal(m.painted(40,140),false);
 m.reset();assert.equal(m.report(),null);
});
