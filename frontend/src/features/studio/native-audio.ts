/** Mixage PCM natif : horloge de rendu Web Audio, pas une mesure de sortie physique. */
export const AUDIO_RATE=48000;
export function frameSample(position:number,fpsNum:number,fpsDen:number){
 return Math.floor(position*AUDIO_RATE*fpsDen/fpsNum);
}
export function audioPosition(origin:number,elapsedSeconds:number,fpsNum:number,fpsDen:number,total:number){
 const sample=frameSample(origin,fpsNum,fpsDen)+Math.floor(Math.max(0,elapsedSeconds)*AUDIO_RATE+1e-7);
 return Math.max(origin,Math.min(total-1,Math.floor(sample*fpsNum/(AUDIO_RATE*fpsDen))));
}
export function splitPCM(pcm:Uint8Array,left:Float32Array,right:Float32Array){
 if(left.length!==right.length||pcm.length!==left.length*4)throw Error('Mixage PCM tronqué.');
 const view=new DataView(pcm.buffer,pcm.byteOffset,pcm.byteLength);
 for(let i=0;i<left.length;i++){left[i]=view.getInt16(i*4,true)/32768;right[i]=view.getInt16(i*4+2,true)/32768;}
}
/** Prepare directly into the final AudioBuffer, yielding between bounded chunks.
 * No extra full-size planar arrays; abort before touching the next chunk. */
export async function fillPCM(pcm:Uint8Array,left:Float32Array,right:Float32Array,signal:AbortSignal,yieldTask=()=>new Promise<void>(resolve=>setTimeout(resolve,0))){
 if(left.length!==right.length||pcm.length!==left.length*4)throw Error('Mixage PCM tronqué.');
 const chunk=65536;
 for(let start=0;start<left.length;start+=chunk){
  signal.throwIfAborted();
  const end=Math.min(start+chunk,left.length);
  splitPCM(pcm.subarray(start*4,end*4),left.subarray(start,end),right.subarray(start,end));
  if(end<left.length)await yieldTask();
 }
 signal.throwIfAborted();
}
export class NativeAudio {
 private ctx:AudioContext;
 private gain:GainNode;
 private buffer:AudioBuffer;
 private source:AudioBufferSourceNode|null=null;
 private startTime=0;
 private endTime=0;
 private origin=0;
 constructor(pcm:Uint8Array|null,samples:number,volume:number){
  this.ctx=new AudioContext({latencyHint:'interactive'});
  try{
   this.buffer=this.ctx.createBuffer(2,samples,AUDIO_RATE);
   if(pcm!==null)splitPCM(pcm,this.buffer.getChannelData(0),this.buffer.getChannelData(1));
   this.gain=this.ctx.createGain();
   this.gain.gain.value=volume;
   this.gain.connect(this.ctx.destination);
  }catch(e){void this.ctx.close().catch(()=>{});throw e;}
 }
 static async prepare(pcm:Uint8Array,samples:number,volume:number,signal:AbortSignal){
  signal.throwIfAborted();
  if(pcm.length!==samples*4||!Number.isSafeInteger(samples)||samples<1||samples>14400000)throw Error('Mixage PCM hors limites.');
  const audio=new NativeAudio(null,samples,volume);
  try{
   await fillPCM(pcm,audio.buffer.getChannelData(0),audio.buffer.getChannelData(1),signal);
   return audio;
  }catch(e){audio.close();throw e;}
 }
 async resume(){
  let timer:ReturnType<typeof setTimeout>|undefined;
  try{
   await Promise.race([this.ctx.resume(),new Promise<never>((_,reject)=>{timer=setTimeout(()=>reject(Error('Démarrage audio non confirmé.')),5000);})]);
   if(this.ctx.state!=='running')throw Error('Sortie audio non disponible.');
  }finally{if(timer!==undefined)clearTimeout(timer);}
 }
 start(position:number,fpsNum:number,fpsDen:number){
  this.stop();
  if(this.ctx.state!=='running')throw Error('Sortie audio interrompue.');
  const offset=frameSample(position,fpsNum,fpsDen)/AUDIO_RATE;
  if(offset>=this.buffer.duration)throw Error('Position audio hors montage.');
  const src=this.ctx.createBufferSource();
  src.buffer=this.buffer;
  src.connect(this.gain);
  this.origin=position;
  this.startTime=this.ctx.currentTime+.05;
  this.endTime=this.startTime+this.buffer.duration-offset;
  this.source=src;
  try{src.start(this.startTime,offset);}catch(e){this.stop();throw e;}
 }
 position(fpsNum:number,fpsDen:number,total:number){
  if(!this.source||this.ctx.state!=='running')throw Error('Horloge audio interrompue.');
  return audioPosition(this.origin,this.ctx.currentTime-this.startTime,fpsNum,fpsDen,total);
 }
 get ended(){return !!this.source&&this.ctx.currentTime>=this.endTime;}
 volume(value:number){this.gain.gain.value=Math.min(1,Math.max(0,value));}
 stop(){
  const src=this.source;
  this.source=null;
  if(src){try{src.stop();}catch{}src.disconnect();}
 }
 close(){this.stop();this.gain.disconnect();void this.ctx.close().catch(()=>{});}
}
