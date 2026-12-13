import {TICKS,type Track} from './model.ts';
export function trackCode(type:Track['type']){
 return ({video:'V',image:'I',overlay:'O',audio:'A',music:'M',narration:'N',text:'T',subtitle:'S'} as Record<Track['type'],string>)[type];
}
export function rulerTicks(horizon:number,scale:number){
 if(!Number.isFinite(horizon)||!Number.isFinite(scale)||horizon<=0||scale<=0)return [];
 const ideal=85/scale/TICKS;
 const power=10**Math.floor(Math.log10(ideal));
 const major=([1,2,5,10].find(n=>n*power>=ideal)??10)*power;
 const step=Math.max(1,Math.round(major*TICKS/5));
 const ticks=[];
 for(let i=0;i<=Math.floor(horizon/step)&&i<1000;i++)ticks.push({tick:i*step,major:i%5===0});
 return ticks;
}
export function rulerLabel(tick:number){
 const s=tick/TICKS;
 if(s<60)return Number(s.toFixed(3))+'s';
 const minutes=Math.floor(s/60);
 return minutes+':'+String(Math.floor(s%60)).padStart(2,'0');
}
