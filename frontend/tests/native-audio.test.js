import test from 'node:test';
import assert from 'node:assert/strict';
import {NativeAudio,frameSample,audioPosition,splitPCM} from '../src/features/studio/native-audio.ts';
import {NativeClock} from '../src/features/studio/native-clock.ts';

test('PCM signé little endian et canaux stéréo',()=>{
 const raw=new Uint8Array([0,128,255,127,0,64,0,192]);
 const left=new Float32Array(2),right=new Float32Array(2);
 splitPCM(raw,left,right);
 assert.deepEqual([...left],[-1,.5]);
 assert.deepEqual([...right],[32767/32768,-.5]);
 assert.throws(()=>splitPCM(raw,left,new Float32Array(1)));
});
test('horloge audio rationnelle et priorité sur horloge monotone',()=>{
 assert.equal(frameSample(30,30000,1001),48048);
 assert.equal(audioPosition(30,1.001,30000,1001,180),60);
 assert.equal(audioPosition(20,-.1,30,1,180),20);
 assert.equal(audioPosition(20,99,30,1,180),179);
 const c=new NativeClock(180,30,1);
 c.update(20,true,100);
 assert.equal(c.next(9999,21).position,21);
 const old=c.next(9999,22);
 c.update(70,false,10000);
 assert.equal(c.accept(old),false);
 assert.equal(c.next(10000,22).position,70);
});
test('source Web Audio : offset, fin, volume, pause et fermeture',async()=>{
 let ctx;
 class FakeContext{
  currentTime=10;state='suspended';destination={};sources=[];
  constructor(){ctx=this;}
  createBuffer(channels,samples,rate){const values=Array.from({length:channels},()=>new Float32Array(samples));return {duration:samples/rate,getChannelData:i=>values[i]};}
  createGain(){return {gain:{value:0},connect(){},disconnect(){}};}
  createBufferSource(){const s={connect(){},disconnect(){this.disconnected=true;},start(...args){this.args=args;},stop(){this.stopped=true;}};this.sources.push(s);return s;}
  async resume(){this.state='running';}
  async close(){this.state='closed';}
 }
 const before=globalThis.AudioContext;
 globalThis.AudioContext=FakeContext;
 try{
  const a=new NativeAudio(new Uint8Array(48000*4),48000,.18);
  await a.resume();a.start(15,30,1);
  assert.deepEqual(ctx.sources[0].args,[10.05,.5]);
  assert.equal(a.position(30,1,30),15);
  ctx.currentTime=10.30;
  assert.equal(a.position(30,1,30),22);
  assert.equal(a.ended,false);
  ctx.currentTime=10.56;assert.equal(a.ended,true);
  a.volume(0);a.stop();assert.equal(ctx.sources[0].stopped,true);
  assert.throws(()=>a.position(30,1,30));
  a.start(0,30,1);a.close();
  assert.equal(ctx.sources[1].stopped,true);assert.equal(ctx.state,'closed');
 }finally{globalThis.AudioContext=before;}
});
