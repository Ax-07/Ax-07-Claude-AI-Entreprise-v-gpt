import type {Asset,Clip} from './model.ts';
export const MAX_TILES=6;
export type Tile={tick:number;x:number;width:number};
/** Sample inside the retained source interval; never use the excluded end.
 * Quantize tile count, not source time. A fixed cap bounds requests at high zoom. */
export function thumbnailTiles(asset:Pick<Asset,'kind'|'duration_ticks'>,clip:Pick<Clip,'source_in'|'duration'>,width:number,height:number):Tile[]{
 if(asset.kind==='audio'||!Number.isFinite(width)||!Number.isFinite(height)||width<28||height<1)return [];
 const count=Math.max(1,Math.min(MAX_TILES,Math.floor(width/(height*16/9))));
 if(asset.kind==='video'&&(!Number.isSafeInteger(clip.source_in)||!Number.isSafeInteger(clip.duration)||clip.source_in<0||clip.duration<1||clip.source_in+clip.duration>asset.duration_ticks))return [];
 const n=asset.kind==='image'?1:Math.min(count,clip.duration);
 return Array.from({length:n},(_,i)=>({tick:asset.kind==='image'?0:clip.source_in+Math.floor((i+.5)*clip.duration/n),x:i*width/n,width:width/n}));
}
