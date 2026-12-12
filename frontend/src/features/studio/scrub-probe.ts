import {latency} from './playback-measurement.ts';

/** Recette reproductible React/clock/HTTP/canvas ; pas de faux événements souris. */
export type ProbeState={position:number;painted:number|null;scrubbing:boolean;playing:boolean;failed:boolean;draws:number};
export type ProbePort={
 read:()=>ProbeState;
 move:(position:number)=>void;
 release:(position:number)=>void;
 now:()=>number;
 wait:(ms:number)=>Promise<void>;
 cancelled:()=>boolean;
};
export function scrubTargets(total:number){
 return [1,.17,.83,.31,.95,.05,.69,.38,.9,0].map(f=>Math.round(f*(total-1)));
}
export function scrubPath(from:number,to:number){
 return [.2,.4,.6,.8,.55,.75,.9,1].map(f=>Math.round(from+(to-from)*f));
}
export async function runScrubProbe(total:number,port:ProbePort){
 const start=port.now(),values:number[]=[];
 let intermediate=0;
 let status:'ok'|'cancelled'|'error'='ok',message='';
 try{
  if(total<30)throw Error('Montage de 30 images minimum.');
  const check=()=>{
   if(port.cancelled())return false;
   const s=port.read();
   if(s.failed||s.playing)throw Error('Lecteur interrompu.');
   if(port.now()-start>30000)throw Error('Délai global dépassé.');
   return true;
  };
  for(const target of scrubTargets(total)){
   if(!check()){status='cancelled';break;}
   const initial=port.read(),path=scrubPath(initial.position,target);
   for(const position of path.slice(0,-1)){
    if(!check())break;
    port.move(position);
    await port.wait(20);
   }
   if(!check()){status='cancelled';break;}
   intermediate+=Math.max(0,port.read().draws-initial.draws);
   const released=port.now();
   port.release(target);
   let complete=false;
   while(check()){
    const s=port.read();
    if(!s.scrubbing&&s.position===target&&s.painted===target){
     values.push(Math.max(0,port.now()-released));complete=true;break;
    }
    if(port.now()-released>=2000)throw Error('Image finale non confirmée dans le délai.');
    await port.wait(10);
   }
   if(!complete){status='cancelled';break;}
   await port.wait(50);
  }
  if(port.cancelled())status='cancelled';
 }catch(e){status=port.cancelled()?'cancelled':'error';message=e instanceof Error?e.message:'Recette interrompue.';}
 return {status,message,completed:values.length,requested:10,intermediate_canvas_updates:intermediate,
  release_observed:latency(values),poll_interval_ms:10,elapsed_ms:Math.round(port.now()-start)};
}
export type ScrubProbeReport=Awaited<ReturnType<typeof runScrubProbe>>;
