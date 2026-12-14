import {memo,useState} from 'react';
import {Film, Music, Image as ImageIcon} from 'lucide-react';
import type {Asset} from './model';

function MediaThumbnail({asset}:{asset:Asset}){
 const [failed,setFailed]=useState(false);
 const Icon=asset.kind==='video'?Film:asset.kind==='audio'?Music:ImageIcon;
 return <span className="hq-studio-media-thumbnail relative aspect-video bg-muted text-muted-foreground flex items-center justify-center rounded-sm overflow-hidden">
  <Icon aria-hidden="true"/>
  {asset.kind!=='audio'&&!failed&&<img src={'/api/studio-edit/assets/'+asset.id+'/thumbnail'} alt="" loading="lazy" decoding="async" draggable={false} onError={()=>setFailed(true)} className="absolute inset-0 w-full h-full object-contain bg-muted pointer-events-none"/>}
 </span>;
}

export default memo(MediaThumbnail);
