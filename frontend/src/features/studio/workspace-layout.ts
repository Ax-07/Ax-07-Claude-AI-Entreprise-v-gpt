/** Dimensions discrètes : CSS statique, sans style inline ni dépendance. */
export const sideSizes=[18,22,26,30] as const;
export const mediaSizes=[12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48] as const;
export const heightSizes=[280,320,360,400,440,480,520,560,600,640] as const;
export type MediaSize=typeof mediaSizes[number];
export type SideSize=typeof sideSizes[number];
export type HeightSize=typeof heightSizes[number];
export type WorkspaceLayout={left:MediaSize;right:SideSize;height:HeightSize};
export const defaultLayout:WorkspaceLayout={left:22,right:22,height:400};
export type Handle=keyof WorkspaceLayout;
export const sizesFor=(handle:Handle)=>handle==='height'?heightSizes:handle==='left'?mediaSizes:sideSizes;
export function closestSize(handle:Handle,value:number){
 const sizes=sizesFor(handle);
 return sizes.reduce<number>((best,n)=>Math.abs(n-value)<Math.abs(best-value)?n:best,sizes[0]);
}
export function resizeLayout(layout:WorkspaceLayout,handle:Handle,value:number):WorkspaceLayout{
 if(!Number.isFinite(value))return layout;
 const size=closestSize(handle,value);
 return size===layout[handle]?layout:{...layout,[handle]:size};
}
export function resizeDelta(layout:WorkspaceLayout,handle:Handle,delta:number,width:number){
 if(handle!=='height'&&(!Number.isFinite(width)||width<=0))return layout;
 const change=handle==='height'?delta:delta*100/width*(handle==='right'?-1:1);
 return resizeLayout(layout,handle,layout[handle]+change);
}
