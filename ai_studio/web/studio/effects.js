/* Contrat F1 côté interface ; le serveur reste autoritaire. */
export const DEFAULTS=Object.freeze({volume:100,gain_db:0,audio_in:0,audio_out:0,scale:100,x:0,y:0,rotation:0,opacity:100,video_in:0,video_out:0});
export const AUDIO=["volume","gain_db","audio_in","audio_out"];
export const VISUAL=["scale","x","y","rotation","opacity","video_in","video_out"];
export const FADE_KEYS=["audio_in","audio_out","video_in","video_out"];
export const textTrack=t=>["text","subtitle"].includes(t?.type);
export function envelope(c,t,prefix){
  const e={...DEFAULTS,...c.effects},local=t-c.start;
  return Math.max(0,Math.min(1,e[prefix+"_in"]?local/e[prefix+"_in"]:1,e[prefix+"_out"]?(c.duration-local)/e[prefix+"_out"]:1));
}
