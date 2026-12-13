export type StudioMode='edit'|'audio'|'graphics'|'delivery';
export const studioModes=['edit','audio','graphics','delivery'] as const;
export function modePreset(mode:StudioMode){
 switch(mode){
  case 'audio':return {left:18,right:26,height:320,mediaKind:'audio',trackType:'audio'} as const;
  case 'graphics':return {left:18,right:30,height:440,mediaKind:'image',trackType:'overlay'} as const;
  default:return {left:22,right:22,height:400,mediaKind:'all',trackType:'video'} as const;
 }
}
export function inspectorMode(mode:StudioMode,kind:'audio'|'image'|'video'|undefined){
 return mode==='audio'&&kind&&kind!=='image'?'audio':mode==='graphics'&&kind&&kind!=='audio'?'visual':'clip';
}
