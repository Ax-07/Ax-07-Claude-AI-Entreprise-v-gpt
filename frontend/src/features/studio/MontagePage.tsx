import {ConfirmationDialog} from '@/components/ui/confirmation-dialog';
import {useState,useRef,useEffect,useMemo,useId,type ReactNode,type FormEvent,type DragEvent} from 'react';
import {useQuery,useMutation,useQueryClient,useIsMutating} from '@tanstack/react-query';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {NativeSelect,NativeSelectOption} from '@/components/ui/native-select';
import {Skeleton} from '@/components/ui/skeleton';
import {Magnet,Film,Music,Image as ImageIcon,Undo2,Redo2,Scissors,Trash2,Copy,ClipboardPaste,Plus,Search,LayoutGrid,List,Upload} from 'lucide-react';
import StudioWorkspace from './StudioWorkspace';
import {modePreset,inspectorMode,type StudioMode} from './workspace-modes';
import MediaThumbnail from './MediaThumbnail';
import {getProject,getAssets,saveMontage,execute,upload,loadAutomation,saveAutomation,loadAudioEnvelopes} from '@/api/studio';
import {ApiError} from '@/api/agents';
import {UncertainWriteError} from '@/api/owner-write';
import {duration,trackTypes,TICKS,MAX_TIME,montageHref,equal,uploadValid,type Asset,type Project,type Doc,type Clip,type Track} from './model';
import {trackLabels,compatible,editDoc,findClip,frame,snap,ticks,seconds,streamHref,clipLabel,points,MAX_SELECTION,type Edit} from './timeline';
import Timeline from './TimelineView';
import {MEDIA_DRAG_TYPE,type MediaDrag} from './media-drop';
import ExportPanel from './ExportPanel';
import ArrangementPanel from './ArrangementPanel';
import ProgramMonitor from './ProgramMonitor';
import NativeLaunch from './NativeLaunch';
import NativeMonitor from './NativeMonitor';
import {montageShortcut} from './montage-shortcuts';
import {copyClips,pasteClips,lastFrame,type ClipClipboard} from './clip-clipboard';
import {editConfirmation} from './montage-confirmation';
import ClipEffects,{toEffectDraft,readEffects} from './ClipEffects';
import AutomationInspector from './AutomationInspector';
import ClipAutomationEditor from './AudioAutomationEditor';
import {updateDraft,resolveDraft,hasDrafts,type Drafts} from './automation-drafts';
import {moveTrajectoryPoint,type XY} from './trajectory-edit';
import {commitSpatialHandle,type Side} from './bezier-handles';
import {allowedParameters,type AnimatedClip} from './automation-document';
import {timelineEnvelopes,type AudioEnvelope} from './waveform';
const uid=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
type Intent={kind:'save';base:Project;document:Doc;selected:string|null;selection?:string[];clipboardAfter?:ClipClipboard;label:string}|{kind:'undo'|'redo';base:Project;label:string};
function Inspector({doc,track,clip,assets,disabled,prepare,automation,dirty,mode}:{doc:Doc;track:Track;clip:Clip;assets:Map<string,Asset>;disabled:boolean;prepare:(op:Edit,label:string)=>void;automation:ReactNode;dirty:boolean;mode:StudioMode}){
 const [tid,setTid]=useState(track.id),[start,setStart]=useState(seconds(clip.start)),[source,setSource]=useState(seconds(clip.source_in)),[length,setLength]=useState(seconds(clip.duration)),[error,setError]=useState('');
 const a=clip.asset_id===null?null:assets.get(clip.asset_id);
 const [text,setText]=useState(clip.text??''),[fx,setFx]=useState(()=>toEffectDraft(clip));
 function submit(e:FormEvent){e.preventDefault();try{setError('');const d=ticks(length);if(clip.asset_id!==null&&!a)throw Error('Média indisponible.');prepare({kind:'update',id:clip.id,trackId:tid,start:ticks(start),source_in:ticks(source),duration:d,...(clip.asset_id===null?{text}:a?{effects:readEffects(fx,d,a.kind)}:{})},'Modifier les propriétés du clip');}catch(e){setError(e instanceof Error?e.message:'Valeur invalide.');}}
 const [tab,setTab]=useState<'clip'|'visual'|'audio'|'automation'>(()=>inspectorMode(mode,a?.kind));
 useEffect(()=>setTab(inspectorMode(mode,a?.kind)),[mode,a?.kind]);
 const uid=useId();
 const tabs: {id:typeof tab;label:string}[]=[{id:'clip',label:'Clip'},...(a&&a.kind!=='audio'?[{id:'visual' as const,label:'Vidéo'}]:[]),...(a&&a.kind!=='image'?[{id:'audio' as const,label:'Audio'}]:[]),...(a&&allowedParameters(track.type,a.kind).length?[{id:'automation' as const,label:'Images clés'}]:[])];
 return <div className="grid gap-2">
 <div className="hq-inspector-media"><span className="hq-inspector-media-icon">{a?.kind==='audio'?<Music/>:a?.kind==='image'?<ImageIcon/>:<Film/>}</span><div className="min-w-0"><p className="text-xs font-medium wrap-anywhere">{clipLabel(clip,assets)}</p><p className="text-xs text-muted-foreground">{track.name} · {Number(seconds(clip.duration)).toFixed(2)} s</p></div></div>
 <div className="hq-inspector-tabs" role="tablist" aria-label="Propriétés du clip">{tabs.map((t,i)=><button key={t.id} type="button" role="tab" id={uid+'-'+t.id} aria-controls={uid+'-panel-'+t.id} aria-selected={tab===t.id} tabIndex={tab===t.id?0:-1} onClick={()=>setTab(t.id)} onKeyDown={e=>{const next=e.key==='ArrowRight'?(i+1)%tabs.length:e.key==='ArrowLeft'?(i+tabs.length-1)%tabs.length:e.key==='Home'?0:e.key==='End'?tabs.length-1:-1;if(next<0)return;e.preventDefault();e.stopPropagation();setTab(tabs[next].id);document.getElementById(uid+'-'+tabs[next].id)?.focus();}}>{t.label}{t.id==='automation'&&dirty?' •':''}</button>)}</div>
 <form onSubmit={submit} hidden={tab==='automation'} className="grid gap-2">
 <fieldset disabled={disabled||track.locked} className="grid gap-2">
 <div role="tabpanel" id={uid+'-panel-clip'} aria-labelledby={uid+'-clip'} hidden={tab!=='clip'} className="grid gap-2">
 <details className="hq-inspector-section" open><summary>Position et durée</summary><div className="grid gap-2 p-2"><label className="grid gap-1 text-sm">Piste<NativeSelect value={tid} onChange={e=>setTid(e.target.value)}>{doc.tracks.filter(t=>t.id===track.id||!t.locked&&(a?compatible(t,a):['text','subtitle'].includes(t.type))).map(t=><NativeSelectOption key={t.id} value={t.id}>{t.name}</NativeSelectOption>)}</NativeSelect></label>{([['Début (s)',start,setStart],['Entrée source (s)',source,setSource],['Durée (s)',length,setLength]] as const).map(([l,v,s])=><label key={l} className="grid gap-1 text-sm">{l}<Input value={v} disabled={l==='Entrée source (s)'&&(clip.asset_id===null||a?.kind==='image')} inputMode="decimal" onChange={e=>s(e.target.value)}/></label>)}{clip.asset_id===null?<label className="grid gap-1 text-sm">Texte<Input value={text} maxLength={160} onChange={e=>setText(e.target.value)}/></label> :null}</div></details></div>
 {a&&a.kind!=='audio'&&<div role="tabpanel" id={uid+'-panel-visual'} aria-labelledby={uid+'-visual'} hidden={tab!=='visual'}><ClipEffects kind={a.kind} group="visual" draft={fx} change={(k,v)=>setFx(d=>({...d,[k]:v}))}/></div>}
 {a&&a.kind!=='image'&&<div role="tabpanel" id={uid+'-panel-audio'} aria-labelledby={uid+'-audio'} hidden={tab!=='audio'}><ClipEffects kind={a.kind} group="audio" draft={fx} change={(k,v)=>setFx(d=>({...d,[k]:v}))}/></div>}
 <Button type="submit">Appliquer les modifications</Button></fieldset>{error&&<p role="alert" className="text-xs text-destructive">{error}</p>}
 <p className="text-xs text-muted-foreground">Propriétés statiques. Les courbes enregistrées priment sur les valeurs animées.</p></form>
 {tabs.some(t=>t.id==='automation')&&<div role="tabpanel" id={uid+'-panel-automation'} aria-labelledby={uid+'-automation'} hidden={tab!=='automation'}>{automation}</div>}
 {track.locked&&<p className="text-xs">Piste verrouillée.</p>}
 </div>;
}
function SourceMonitor({asset}:{asset:Asset|null}){
 const [open,setOpen]=useState(false),[error,setError]=useState(false);
 const src=asset?streamHref(asset.id):'';
 return <Card><CardHeader><CardTitle>Moniteur source</CardTitle><CardDescription>Aperçu individuel, pas un rendu du montage. Aucun chargement avant ton clic.</CardDescription></CardHeader><CardContent className="grid gap-2"><div className="bg-black rounded-lg min-h-48 flex items-center justify-center overflow-hidden">{open&&asset&&!error?(asset.kind==='image'?<img src={src} alt={asset.filename} className="max-h-80 max-w-full object-contain" onError={()=>setError(true)}/>:asset.kind==='video'?<video src={src} controls playsInline preload="metadata" className="max-h-80 w-full" onError={()=>setError(true)}/>:<audio src={src} controls preload="metadata" className="w-full" onError={()=>setError(true)}/>):<p className="text-sm text-white p-3">{error?'Lecture refusée, média inaccessible ou codec non pris en charge.':asset?asset.filename:'Sélectionne un média ou un clip.'}</p>}</div><Button type="button" variant="outline" disabled={!asset} onClick={()=>{setOpen(!open);setError(false);}}>{open?'Fermer l’aperçu':'Ouvrir le média source'}</Button><p className="text-xs text-muted-foreground">Lecture via le stream propriétaire vérifié. Les médias Creative réservés restent refusés par le serveur.</p></CardContent></Card>;
}
export default function MontagePage({id}:{id:string}){
 const [workspaceMode,setWorkspaceMode]=useState<StudioMode>('edit');
 const qc=useQueryClient(),q=useQuery({queryKey:['studio','project',id],queryFn:({signal})=>getProject(id,{signal}),gcTime:0,retry:false}),a=useQuery({queryKey:['studio','assets'],queryFn:({signal})=>getAssets({signal}),gcTime:0,retry:false});
 const [head,setHead]=useState(0),[zoom,setZoom]=useState(1),[selection,setSelection]=useState<string[]>([]),[sourceId,setSourceId]=useState<string|null>(null),[trackType,setTrackType]=useState<Track['type']>('video'),[target,setTarget]=useState(''),[search,setSearch]=useState(''),[intent,setIntent]=useState<Intent|null>(null),[checked,setChecked]=useState(false),[blocked,setBlocked]=useState(false),[checking,setChecking]=useState(false),[error,setError]=useState(''),[feedback,setFeedback]=useState('');
 const [monitor,setMonitor]=useState<'source'|'program'|'native'>('native'),[playing,setPlaying]=useState(false),[captionTrack,setCaptionTrack]=useState(''),[caption,setCaption]=useState(''),[captionDuration,setCaptionDuration]=useState('3');
 const [importFiles,setImportFiles]=useState<File[]>([]),[importChecked,setImportChecked]=useState(false);
 const importInput=useRef<HTMLInputElement>(null),fileDragDepth=useRef(0);
 const [fileHover,setFileHover]=useState(false),[importDone,setImportDone]=useState(0);
 const [mediaView,setMediaView]=useState<'grid'|'list'>('grid'),[mediaKind,setMediaKind]=useState<'all'|Asset['kind']>('all');
 const [scrubbing,setScrubbing]=useState(false),[magnet,setMagnet]=useState(true);
 const [saving,setSaving]=useState(false),[mediaDrag,setMediaDrag]=useState<MediaDrag|null>(null);
 const dragRef=useRef<MediaDrag|null>(null);
 const [clipboard,setClipboard]=useState<ClipClipboard|null>(null);
 const lock=useRef(false),writing=useIsMutating({mutationKey:['studio-write']})>0;
 const selected=selection.length===1?selection[0]:null;
 const p=q.isSuccess?q.data:null,doc=p?.document,assets=useMemo(()=>new Map((a.data??[]).map(x=>[x.id,x])),[a.data]),found=doc?findClip(doc,selected):null,source=assets.get(sourceId??'')??null;
 const [automationDrafts,setAutomationDrafts]=useState<Drafts>({});
 const draftsRef=useRef<Drafts>({});
 const [draftPrompt,setDraftPrompt]=useState<{kind:'selection';ids:string[];key:string}|{kind:'discard';run:()=>void}|null>(null);
 const automationKey=p&&selected?p.id+':'+p.revision+':'+selected:'';
 const [automationGeneration,setAutomationGeneration]=useState(0);
 const savedAutomation=useQuery({queryKey:['studio-automation',automationKey],queryFn:({signal})=>loadAutomation(p!,selected!,assets,{signal}),enabled:!!p&&!!selected&&a.isSuccess,retry:false,staleTime:Infinity,refetchOnWindowFocus:false,refetchOnReconnect:false});
 const candidate=automationDrafts[automationKey]?.doc??savedAutomation.data?.document??null;
 const [waveformPreview,setWaveformPreview]=useState<{key:string;envelope:AudioEnvelope}|null>(null);
 const audioEnvelopes=useQuery({queryKey:['studio','audio-envelopes',p?.id,p?.revision],queryFn:({signal})=>loadAudioEnvelopes(p!,assets,{signal}),enabled:!!p&&a.isSuccess,retry:false,staleTime:Infinity});
 useEffect(()=>{setWaveformPreview(null);},[automationKey]);
 const compactEnvelopes=useMemo(()=>p?timelineEnvelopes(p,audioEnvelopes.data??{},automationDrafts,waveformPreview?.key===automationKey?waveformPreview:null):{},[p,audioEnvelopes.data,automationDrafts,waveformPreview,automationKey]);
 async function persistAutomation(){
  if(disabled||lock.current||!p||!selected||!candidate||!savedAutomation.isSuccess)return;
  lock.current=true;setSaving(true);setError('');setPlaying(false);
  try{
   const r=await saveAutomation(p,selected,savedAutomation.data.version,candidate,assets);
   const nextKey=r.project.id+':'+r.project.revision+':'+selected;
   qc.setQueryData(['studio-automation',nextKey],{version:r.version,document:r.document});
   changeDrafts(updateDraft(draftsRef.current,automationKey,null));
   qc.setQueryData(['studio','project',p.id],r.project);
   setAutomationGeneration(v=>v+1);
   setFeedback('Automation enregistrée · révision '+r.project.revision+' · historique disponible.');
   await qc.invalidateQueries({queryKey:['studio']});
  }catch(e){if(e instanceof UncertainWriteError||e instanceof ApiError&&e.status===409)setBlocked(true);setError(e instanceof Error?e.message:'Sauvegarde non confirmée.');}
  finally{setSaving(false);lock.current=false;}
 }
 const anyDraft=hasDrafts(automationDrafts);
 function changeDrafts(next:Drafts){draftsRef.current=next;setAutomationDrafts(next);}
 function guardDrafts(run:()=>void){if(hasDrafts(draftsRef.current)){setPlaying(false);setDraftPrompt({kind:'discard',run});}else run();}

 const animatedClip=candidate?.tracks.flatMap(t=>t.clips).find(c=>c.id===selected);
 function editHandle(offset:number,side:Side,value:XY,base:AnimatedClip){
  if(disabled||draftPrompt||!selected)return;
  const d=draftsRef.current[automationKey]?.doc??savedAutomation.data?.document;
  if(!d||d.tracks.flatMap(t=>t.clips).find(c=>c.id===selected)!==base)return;
  try{const next=commitSpatialHandle(d,assets,selected,offset,side,value.x,value.y);changeDrafts(updateDraft(draftsRef.current,automationKey,next));setError('');}
  catch(e){setError(e instanceof Error?e.message:'Tangente invalide.');}
 }

 function editTrajectory(offset:number,value:XY,base:AnimatedClip){
  if(disabled||draftPrompt||!selected)return;
  const d=draftsRef.current[automationKey]?.doc??savedAutomation.data?.document;
  if(!d||d.tracks.flatMap(t=>t.clips).find(c=>c.id===selected)!==base)return;
  try{const next=moveTrajectoryPoint(d,assets,selected,offset,value);if(next!==d)changeDrafts(updateDraft(draftsRef.current,automationKey,next));setError('');}
  catch(e){setError(e instanceof Error?e.message:'Déplacement de trajectoire invalide.');}
 }

 const m=useMutation({mutationKey:['studio-write'],retry:false,networkMode:'always',gcTime:0,mutationFn:(i:Intent)=>i.kind==='save'?saveMontage(i.base,i.document):execute({kind:i.kind,base:i.base}),onSettled:async()=>{await qc.invalidateQueries({queryKey:['studio']});}});
 const importMutation=useMutation({mutationKey:['studio-write'],retry:false,networkMode:'always',gcTime:0,mutationFn:uploadOne});
 async function uploadOne(file:File){return upload(file);}
 const busy=writing||m.isPending||importMutation.isPending||checking||saving,disabled=busy||!!intent||importFiles.length>0||blocked||!p||!a.isSuccess||!!doc?.archived;
 useEffect(()=>{if(disabled){setPlaying(false);setScrubbing(false);dragRef.current=null;setMediaDrag(null);}},[disabled]);
 useEffect(()=>{dragRef.current=null;setMediaDrag(null);},[p?.id,p?.revision]);
 useEffect(()=>{setClipboard(null);setSelection([]);},[id]);
 useEffect(()=>{const end=()=>setScrubbing(false);window.addEventListener('pointerup',end);window.addEventListener('pointercancel',end);window.addEventListener('blur',end);return()=>{window.removeEventListener('pointerup',end);window.removeEventListener('pointercancel',end);window.removeEventListener('blur',end);};},[]);
 const valid=!!intent&&!!p&&p.id===intent.base.id&&p.revision===intent.base.revision&&equal(p.document,intent.base.document);
 useEffect(()=>{if(!busy&&!anyDraft)return;const warn=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue='';};window.addEventListener('beforeunload',warn);return()=>window.removeEventListener('beforeunload',warn);},[busy,anyDraft]);
 function applySelection(ids:string[]){setSelection(ids);const c=doc&&ids.length===1?findClip(doc,ids[0]):null;if(c)setSourceId(c.clip.asset_id);}
 function select(ids:string[]){
  if(ids.length===selection.length&&ids.every((v,i)=>v===selection[i]))return;
  if(draftsRef.current[automationKey]?.dirty){setPlaying(false);setDraftPrompt({kind:'selection',ids:[...ids],key:automationKey});return;}
  applySelection(ids);
 }
 const selectionValid=!!doc&&selection.length>0&&selection.every(id=>{const f=findClip(doc,id);return !!f&&!f.track.locked;});
 function prepare(op:Edit,label:string,clipboardAfter?:ClipClipboard){
  if(disabled||!p||lock.current)return;
  if(hasDrafts(draftsRef.current)){guardDrafts(()=>prepare(op,label,clipboardAfter));return;}
  setError('');setFeedback('');
  try{
   const next=editDoc(p.document,assets,op);
   if(equal(next.document,p.document))throw Error('Aucun changement.');
   const command:Intent={kind:'save',base:p,...next,label,clipboardAfter,...(op.kind==='move-group'?{selection:op.ids}:op.kind==='paste'?{selection:op.items.map(i=>i.clip.id)}:{})};
   if(editConfirmation(op)==='confirm'){setIntent(command);setChecked(false);}
   else void commit(command);
  }catch(e){setError(e instanceof Error?e.message:'Commande invalide.');}
 }
 function history(kind:'undo'|'redo'){
  if(disabled||!p||lock.current||!(kind==='undo'?p.can_undo:p.can_redo))return;
  guardDrafts(()=>void commit({kind,base:p,label:kind==='undo'?'Annuler la dernière modification':'Rétablir'}));
 }
 function remove(cut=false){
  if(disabled||!p||!selectionValid||lock.current)return;
  try{
   const nextClipboard=cut?copyClips(p.id,p.document,selection):undefined;
   const op:Edit=selection.length>1?{kind:'delete-group',ids:selection}:{kind:'delete',id:selection[0]};
   prepare(op,(cut?'Couper ':'Retirer ')+selection.length+' clip(s) du montage (médias conservés)',nextClipboard);
  }catch(e){setError(e instanceof Error?e.message:'Sélection invalide.');}
 }
 function copy(){
  if(disabled||!p||!selection.length)return;
  try{const c=copyClips(p.id,p.document,selection);setClipboard(c);setFeedback(c.items.length+' clip(s) copié(s).');setError('');}
  catch(e){setError(e instanceof Error?e.message:'Copie impossible.');}
 }
 function paste(){
  if(disabled||!p||!clipboard)return;
  try{prepare(pasteClips(clipboard,p.id,p.document,head,uid),'Coller les clips à la tête');}
  catch(e){setError(e instanceof Error?e.message:'Collage impossible.');}
 }
 function selectAll(){
  if(!doc||disabled)return;
  const ids=doc.tracks.flatMap(t=>t.clips.map(c=>c.id));
  if(ids.length>MAX_SELECTION){setError('Sélection limitée à '+MAX_SELECTION+' clips.');return;}
  select(ids);
 }
 function split(){if(found&&!disabled&&!found.track.locked)prepare({kind:'split',id:found.clip.id,newId:uid(),position:head},'Scinder à la tête de lecture');}
 useEffect(()=>{
  function keydown(e:KeyboardEvent){
   const el=e.target instanceof Element?e.target:document.activeElement;
   // Ne jamais détourner l'historique de saisie ni les contrôles d'un dialogue.
   const interactive=!!el?.closest('input,textarea,select,[contenteditable]:not([contenteditable="false"]),[role="textbox"],[role="combobox"],[role="spinbutton"]');
   const control=!!el?.closest('button,a,summary,[role="slider"],[role="menuitem"],[role="tab"],[role="checkbox"],[role="separator"]');
   const kind=montageShortcut(e,interactive||!!document.querySelector('dialog[open],[role="dialog"][aria-modal="true"]'),control);
   if(!kind||!doc||!p||(!el||el!==document.body&&el!==document.documentElement&&!el.closest('#main')))return;
   if((kind==='copy'||kind==='cut')&&(!selection.length||window.getSelection()?.isCollapsed===false)||kind==='paste'&&!clipboard)return;
   if(scrubbing||dragRef.current||document.querySelector('[data-clip-gesture="active"],[data-montage-gesture="active"]'))return;
   e.preventDefault();
   if(disabled||lock.current||e.repeat&&!['previous','next','zoom-in','zoom-out'].includes(kind))return;
   const end=lastFrame(duration(doc),frame(doc));
   switch(kind){
    case 'undo':case 'redo':history(kind);break;
    case 'select-all':selectAll();break;
    case 'copy':copy();break;
    case 'cut':remove(true);break;
    case 'paste':paste();break;
    case 'delete':remove();break;
    case 'split':split();break;
    case 'previous':seek(Math.min(end,Math.max(0,snap(doc,head)-frame(doc))));break;
    case 'next':seek(Math.min(end,snap(doc,head)+frame(doc)));break;
    case 'first':seek(0);break;
    case 'last':seek(end);break;
    case 'zoom-in':setZoom(v=>Math.min(4,v+1));break;
    case 'zoom-out':setZoom(v=>Math.max(1,v-1));break;
    case 'deselect':select([]);break;
   }
  }
  window.addEventListener('keydown',keydown);
  return()=>window.removeEventListener('keydown',keydown);
 });
 async function commit(command:Intent){
  if(busy||lock.current||blocked||!p||!a.isSuccess||p.document.archived||command.base.id!==p.id||
     command.base.revision!==p.revision||!equal(command.base.document,p.document))return;
  // Une seule écriture en vol ; pas de mise à jour optimiste ni de retry.
  lock.current=true;setSaving(true);setPlaying(false);setScrubbing(false);setError('');setFeedback('');
  try{
   const r=await m.mutateAsync(command);
   setSelection(command.kind==='save'?(command.selection??(command.selected?[command.selected]:[])):[]);
   if(command.kind==='save'&&command.clipboardAfter)setClipboard(command.clipboardAfter);
   setFeedback('Révision '+r.revision+' enregistrée.');
  }catch(e){
   if(e instanceof UncertainWriteError||e instanceof ApiError&&e.status===409)setBlocked(true);
   setError(e instanceof Error?e.message:'Opération non confirmée.');
  }finally{setIntent(null);setChecked(false);m.reset();setSaving(false);lock.current=false;}
 }
 async function confirm(){if(!intent||!valid||!checked||busy||lock.current||blocked)return;await commit(intent);}
 function isFileDrag(e:DragEvent){return Array.from(e.dataTransfer.types).includes('Files')&&!Array.from(e.dataTransfer.types).includes(MEDIA_DRAG_TYPE);}
 function resetFileHover(){fileDragDepth.current=0;setFileHover(false);}
 useEffect(()=>{const prevent=(e:globalThis.DragEvent)=>{if(Array.from(e.dataTransfer?.types??[]).includes('Files'))e.preventDefault();};const reset=()=>{fileDragDepth.current=0;setFileHover(false);};window.addEventListener('dragover',prevent);window.addEventListener('drop',prevent);window.addEventListener('drop',reset);window.addEventListener('blur',reset);return()=>{window.removeEventListener('dragover',prevent);window.removeEventListener('drop',prevent);window.removeEventListener('drop',reset);window.removeEventListener('blur',reset);};},[]);
 useEffect(()=>{if(disabled){fileDragDepth.current=0;setFileHover(false);}},[disabled]);
 function chooseImport(files:File[]){
  if(disabled||lock.current||!files.length)return;
  setError('');setFeedback('');
  if(files.length>20||!files.every(uploadValid)){setError('Choisis au maximum 20 fichiers autorisés de 256 Mio maximum chacun.');return;}
  setImportDone(0);setImportChecked(false);setImportFiles(files);setPlaying(false);
 }
 async function confirmImport(){
  if(!importChecked||!importFiles.length||busy||lock.current||blocked||intent||!p||p.document.archived||!a.isSuccess)return;
  lock.current=true;setSaving(true);setError('');setFeedback('');
  let done=0,last:Asset|null=null;
  try{
   for(const file of importFiles){last=await importMutation.mutateAsync(file);done++;setImportDone(done);}
   setFeedback(done+' fichier(s) traité(s) · les médias identiques sont réutilisés.');
  }catch(e){
   if(e instanceof UncertainWriteError)setBlocked(true);
   setError(done+' import(s) confirmé(s) sur '+importFiles.length+'. '+(e instanceof Error?e.message:'Import non confirmé.')+' Les fichiers suivants ne sont pas envoyés.');
  }finally{
   try{
    const result=await a.refetch();
    if(!result.isSuccess){setBlocked(true);setError(prev=>prev+' Relecture de la médiathèque impossible.');}
    else if(last){setSourceId(last.id);setTarget('');setSearch('');setMediaKind('all');}
   }finally{setImportFiles([]);setImportChecked(false);importMutation.reset();setSaving(false);lock.current=false;}
  }
 }
 async function reload(){if(busy||lock.current||intent)return;lock.current=true;setChecking(true);try{const r=await Promise.all([q.refetch(),a.refetch()]);if(r.every(v=>v.isSuccess)){setBlocked(false);setError('');await qc.invalidateQueries({queryKey:['studio-automation']});setFeedback('Projet et médias relus.');setSelection([]);setSourceId(null);}else setError('Relecture impossible.');}finally{setChecking(false);lock.current=false;}}
 function endMediaDrag(){dragRef.current=null;setMediaDrag(null);}
 function startMediaDrag(e:React.DragEvent,asset:Asset){
  if(disabled||!p||lock.current||!assets.has(asset.id)){e.preventDefault();return;}
  const drag={assetId:asset.id,projectId:p.id,revision:p.revision,token:uid()};
  e.dataTransfer.clearData();e.dataTransfer.setData(MEDIA_DRAG_TYPE,drag.token);e.dataTransfer.effectAllowed='copy';
  dragRef.current=drag;setMediaDrag(drag);setSourceId(asset.id);setTarget('');setPlaying(false);setScrubbing(false);
 }
 const seek=(v:number)=>{setPlaying(false);setHead(Math.max(0,Math.min(MAX_TIME,v)));};
 const visibleAssets=(a.data??[]).filter(x=>(mediaKind==='all'||x.kind===mediaKind)&&x.filename.toLowerCase().includes(search.trim().toLowerCase()));
 const compatibleTracks=doc&&source?doc.tracks.filter(t=>!t.locked&&compatible(t,source)):[];
 return <main id="main" data-montage-gesture={scrubbing||mediaDrag?'active':undefined} tabIndex={-1} className="hq-studio-editor grid min-w-0 content-start gap-2"><header className="hq-studio-projectbar"><div className="min-w-0"><a className="text-sm text-primary underline" href="/react-preview/index.html#/studio" onClick={e=>{if(hasDrafts(draftsRef.current)){e.preventDefault();guardDrafts(()=>{window.location.href="/react-preview/index.html#/studio";});}}}>← Projets Studio</a><h1 className="truncate text-base font-semibold">{doc?.name??'Montage vidéo'}</h1><p className="text-xs text-muted-foreground tabular-nums">{p?'Révision '+p.revision+' · '+doc?.settings.width+'×'+doc?.settings.height:'Chargement du projet'}</p></div><div className="flex flex-wrap gap-2"><Button type="button" variant="outline" disabled={busy||!!intent} onClick={()=>guardDrafts(()=>void reload())}>Relire</Button><a className="text-sm text-primary underline self-center" href={montageHref(id)} onClick={e=>{if(hasDrafts(draftsRef.current)){e.preventDefault();guardDrafts(()=>{window.location.href=montageHref(id);});}}}>Éditeur historique</a></div></header>
 {savedAutomation.data?.document&&<p role="status" className="text-xs text-muted-foreground">Automation sur disque : reprise lors des modifications compatibles du montage. Les opérations ambiguës sur clips animés sont refusées.</p>}
 {anyDraft&&<p role="status" className="text-xs text-muted-foreground">{Object.keys(automationDrafts).length} brouillon(s) d’animation en mémoire · non enregistrés sur disque.</p>}
 {draftPrompt&&<ConfirmationDialog title="Modifications d’animation non enregistrées" busy={false} onCancel={()=>setDraftPrompt(null)} description={draftPrompt.kind==='selection'?'Conserver le brouillon pour retrouver les images clés en resélectionnant ce clip ?':'Cette action peut changer la révision ou quitter le montage. Les brouillons non enregistrés seront perdus. Les automations enregistrées sont reprises lors des modifications compatibles.'}><div className="flex flex-wrap gap-2">{draftPrompt.kind==='selection'&&<Button type="button" onClick={()=>{changeDrafts(resolveDraft(draftsRef.current,draftPrompt.key,true));applySelection(draftPrompt.ids);setDraftPrompt(null);}}>Conserver le brouillon</Button>}<Button type="button" variant="destructive" onClick={()=>{const pending=draftPrompt;setDraftPrompt(null);if(pending.kind==='selection'){changeDrafts(resolveDraft(draftsRef.current,pending.key,false));applySelection(pending.ids);}else{changeDrafts({});pending.run();}}}>Abandonner</Button><Button type="button" variant="outline" onClick={()=>setDraftPrompt(null)}>Annuler</Button></div></ConfirmationDialog>}
 {saving&&<p role="status" className="text-sm text-muted-foreground">Enregistrement du montage…</p>}{error&&<p role="alert" className="text-sm text-destructive">{error}</p>}{feedback&&<p role="status" className="text-sm">{feedback}</p>}{blocked&&<p role="alert">Révision obsolète ou issue inconnue. Relis le projet avant toute nouvelle écriture ; aucun renvoi automatique.</p>}
 {(q.isPending||a.isPending)&&<Skeleton className="h-48"/>}{q.isError&&<p role="alert">{q.error.message}</p>}{a.isError&&<p role="alert">{a.error.message}</p>}
 {doc&&p&&<>{doc.archived&&<p role="note">Projet archivé : lecture seule.</p>}
 <StudioWorkspace key={p.id} mode={workspaceMode} modeDisabled={disabled||scrubbing||!!mediaDrag} onMode={mode=>{setPlaying(false);setWorkspaceMode(mode);if(mode!=='delivery'){const preset=modePreset(mode);setMediaKind(preset.mediaKind);setTrackType(preset.trackType);}}} delivery={<ExportPanel key={p.id} project={p} assets={assets} disabled={disabled||hasDrafts(automationDrafts)}/>} media={<div className="hq-studio-media-bin relative min-w-0" onDragEnter={e=>{if(!isFileDrag(e))return;e.preventDefault();if(!disabled){fileDragDepth.current++;setFileHover(true);}}} onDragOver={e=>{if(!isFileDrag(e))return;e.preventDefault();e.dataTransfer.dropEffect=disabled?'none':'copy';if(!disabled)setFileHover(true);}} onDragLeave={e=>{if(!isFileDrag(e)&&!fileDragDepth.current)return;fileDragDepth.current=Math.max(0,fileDragDepth.current-1);if(!fileDragDepth.current)setFileHover(false);}} onDrop={e=>{if(!isFileDrag(e))return;e.preventDefault();e.stopPropagation();resetFileHover();if(!disabled)chooseImport(Array.from(e.dataTransfer.files));}}><Card size="sm"><CardHeader><div className="flex items-center justify-between gap-1"><CardTitle>Médiathèque</CardTitle><Button type="button" size="icon-sm" variant="outline" aria-label="Importer des médias" title="Importer des médias" disabled={disabled} onClick={()=>importInput.current?.click()}><Upload aria-hidden="true"/></Button><input ref={importInput} type="file" multiple accept=".mp4,.mov,.webm,.mkv,.wav,.mp3,.flac,.png,.jpg,.jpeg" hidden onChange={e=>{const files=Array.from(e.currentTarget.files??[]);e.currentTarget.value='';chooseImport(files);}}/></div><CardDescription>Importer ou glisser vers la timeline.</CardDescription></CardHeader><CardContent className="hq-studio-media-content"><div className="flex items-center gap-2"><Search className="size-4 shrink-0 text-muted-foreground" aria-hidden="true"/><Input aria-label="Rechercher un média" placeholder="Rechercher…" value={search} onChange={e=>setSearch(e.target.value)}/></div><div className="flex flex-wrap items-center gap-1" role="group" aria-label="Affichage des médias"><Button type="button" size="icon-sm" variant={mediaView==='grid'?'default':'ghost'} aria-label="Vue grille" title="Vue grille" aria-pressed={mediaView==='grid'} onClick={()=>setMediaView('grid')}><LayoutGrid aria-hidden="true"/></Button><Button type="button" size="icon-sm" variant={mediaView==='list'?'default':'ghost'} aria-label="Vue liste" title="Vue liste" aria-pressed={mediaView==='list'} onClick={()=>setMediaView('list')}><List aria-hidden="true"/></Button><span className="ml-auto text-xs text-muted-foreground" role="status">{visibleAssets.length} / {(a.data??[]).length}</span></div><NativeSelect aria-label="Type de média" value={mediaKind} onChange={e=>setMediaKind(e.target.value as typeof mediaKind)}><NativeSelectOption value="all">Tous les médias</NativeSelectOption><NativeSelectOption value="video">Vidéos</NativeSelectOption><NativeSelectOption value="audio">Audios</NativeSelectOption><NativeSelectOption value="image">Images</NativeSelectOption></NativeSelect><div className={'hq-studio-media-scroll '+(mediaView==='grid'?'hq-studio-media-grid':'hq-studio-media-list')}>{!visibleAssets.length&&<p className="col-span-full text-xs text-muted-foreground">{search||mediaKind!=='all'?'Aucun média correspondant.':'Aucun média importé.'}</p>}{visibleAssets.map(x=><Button type="button" variant={sourceId===x.id?'default':'outline'} key={x.id} aria-pressed={sourceId===x.id} draggable={!disabled} onDragStart={e=>startMediaDrag(e,x)} onDragEnd={endMediaDrag} title={x.filename+' · Glisser le média sur une piste'} className={'hq-studio-media-tile cursor-grab active:cursor-grabbing '+(mediaView==='grid'?'hq-studio-media-tile-grid':'hq-studio-media-tile-list')} onClick={()=>{setSourceId(x.id);setTarget('');}}>{mediaView==='grid'?<MediaThumbnail key={x.id+':'+x.sha256} asset={x}/>:<span className="shrink-0">{x.kind==='video'?<Film aria-hidden="true"/>:x.kind==='audio'?<Music aria-hidden="true"/>:<ImageIcon aria-hidden="true"/>}</span>}<span className="hq-studio-media-label"><span className="truncate" title={x.filename}>{x.filename}</span><span className="truncate text-xs opacity-80">{x.kind==='video'?'Vidéo':x.kind==='audio'?'Audio':'Image'}{x.kind!=='image'?' · '+seconds(x.duration_ticks)+' s':''}</span></span></Button>)}</div><div className="hq-studio-media-footer"><label className="grid gap-1 text-sm">Piste de destination<NativeSelect value={compatibleTracks.some(t=>t.id===target)?target:''} disabled={disabled} onChange={e=>setTarget(e.target.value)}><NativeSelectOption value="">Choisir</NativeSelectOption>{compatibleTracks.map(t=><NativeSelectOption key={t.id} value={t.id}>{t.name}</NativeSelectOption>)}</NativeSelect></label><Button type="button" disabled={disabled||!source||!compatibleTracks.some(t=>t.id===target)} onClick={()=>{if(source)prepare({kind:'insert',id:uid(),trackId:target,assetId:source.id,start:snap(doc,head)},'Insérer le média à la tête de lecture');}}>Insérer à la tête</Button></div></CardContent></Card>{fileHover&&!disabled&&<div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center border-2 border-dashed border-primary bg-background/90 p-3 text-center text-sm font-medium text-primary" role="status"><span className="grid justify-items-center gap-2"><Upload aria-hidden="true" className="size-6"/>Dépose les fichiers pour les importer</span></div>}</div>}
 monitor={<div className="hq-studio-monitor grid min-w-0 content-start gap-1"><div role="group" aria-label="Moniteur" className="flex flex-wrap gap-1"><Button type="button" size="sm" aria-pressed={monitor==='source'} variant={monitor==='source'?'default':'outline'} onClick={()=>{setPlaying(false);setMonitor('source');}}>Source</Button><Button type="button" size="sm" aria-pressed={monitor==='program'} variant={monitor==='program'?'default':'outline'} onClick={()=>{setPlaying(false);setMonitor('program');}}>Aperçu navigateur</Button><Button type="button" size="sm" aria-pressed={monitor==='native'} variant={monitor==='native'?'default':'outline'} onClick={()=>{setPlaying(false);setMonitor('native');}}>Natif MLT</Button></div>{monitor==='native'?<NativeMonitor key={p.id+':automation:'+automationGeneration} project={p} disabled={disabled} head={head} playing={playing} setHead={setHead} setPlaying={setPlaying} scrubbing={scrubbing} setScrubbing={setScrubbing} transformControls={{doc,assets,selected,animatedClip,onTrajectoryMove:editTrajectory,onTrajectorySeek:seek,onTrajectoryHandle:editHandle,onSelect:id=>select([id]),onTransform:(item,effects)=>prepare({kind:'update',id:item.clip.id,trackId:item.track.id,start:item.clip.start,source_in:item.clip.source_in,duration:item.clip.duration,effects},'Transformer le clip dans le moniteur')}}/>:monitor==='source'?<SourceMonitor key={sourceId??'none'} asset={busy||!!intent?null:source}/>:<ProgramMonitor key={p.revision} doc={doc} assets={assets} head={head} playing={playing} setHead={setHead} setPlaying={setPlaying} disabled={busy||!!intent||importFiles.length>0||blocked||!a.isSuccess}/>}</div>}
 inspector={<Card size="sm"><CardHeader><CardTitle>Inspecteur</CardTitle></CardHeader><CardContent>{selection.length>1?<p className="text-sm">{selection.length} clips sélectionnés. Les propriétés et trims individuels nécessitent un seul clip.</p>:found?<><Inspector key={p.revision+':'+found.clip.id} mode={workspaceMode} doc={doc} track={found.track} clip={found.clip} assets={assets} disabled={disabled} prepare={prepare} dirty={!!automationDrafts[automationKey]} automation={<AutomationInspector key={p.revision+':'+found.clip.id} doc={doc} track={found.track} clip={found.clip} assets={assets} head={head} seek={seek} disabled={disabled||!savedAutomation.isSuccess} candidate={candidate} setCandidate={d=>changeDrafts(updateDraft(draftsRef.current,automationKey,d))} dirty={!!automationDrafts[automationKey]} onKeep={()=>void persistAutomation()} saved={!!savedAutomation.data?.document} storageError={savedAutomation.error?.message}/>}/></>:<p className="text-sm text-muted-foreground">Sélectionne un clip dans la timeline.</p>}</CardContent></Card>}
 timeline={<Card size="sm"><CardHeader><CardTitle>Timeline multipiste</CardTitle></CardHeader><CardContent className="grid gap-2"><div className="hq-studio-editbar flex flex-wrap items-end gap-1"><label className="grid gap-1 text-sm">Type de piste<NativeSelect value={trackType} disabled={disabled} onChange={e=>setTrackType(e.target.value as Track['type'])}>{trackTypes.map(t=><NativeSelectOption key={t} value={t}>{trackLabels[t]}</NativeSelectOption>)}</NativeSelect></label><Button type="button" disabled={disabled||doc.tracks.length>=32} onClick={()=>prepare({kind:'track',type:trackType,id:uid()},'Ajouter une piste')}><Plus aria-hidden="true"/>Piste</Button><Button type="button" variant="outline" disabled={disabled||!p.can_undo} aria-keyshortcuts="Control+Z Meta+Z" title="Annuler (Ctrl+Z)" onClick={()=>history('undo')}><Undo2 aria-hidden="true"/>Annuler</Button><Button type="button" variant="outline" disabled={disabled||!p.can_redo} aria-keyshortcuts="Control+Y Control+Shift+Z Meta+Shift+Z" title="Rétablir (Ctrl+Y ou Ctrl+Maj+Z)" onClick={()=>history('redo')}><Redo2 aria-hidden="true"/>Rétablir</Button><Button type="button" variant="outline" disabled={disabled||!found||found.track.locked} aria-keyshortcuts="Control+B Meta+B" title="Scinder (Ctrl+B)" onClick={split}><Scissors aria-hidden="true"/>Scinder</Button><Button type="button" variant="outline" disabled={disabled||!selectionValid} aria-keyshortcuts="Delete" onClick={()=>remove()}><Trash2 aria-hidden="true"/>{selection.length>1?'Retirer '+selection.length+' clips':'Retirer le clip'}</Button>{selection.length>0&&<Button type="button" size="sm" variant="ghost" disabled={disabled} onClick={()=>select([])}>Désélectionner ({selection.length})</Button>}</div>
 <div className="hq-studio-timebar flex flex-wrap items-center gap-2"><Button type="button" size="sm" variant="outline" onClick={()=>seek(0)}>Début</Button><Button type="button" size="sm" variant="outline" onClick={()=>seek(head-frame(doc))}>−1 image</Button><Button type="button" size="sm" variant="outline" onClick={()=>seek(head+frame(doc))}>+1 image</Button><Button type="button" size="sm" variant="outline" onClick={()=>seek(points(doc).find(t=>t>head)??duration(doc))}>Point suivant</Button><label className="text-sm">Tête : {seconds(head)} s<input aria-label="Position de lecture" className="block accent-primary" type="range" min={0} max={Math.max(duration(doc),head,TICKS*10)} step={1} value={head} onPointerDown={e=>{if(e.button===0){setPlaying(false);setScrubbing(true);}}} onPointerUp={()=>setScrubbing(false)} onPointerCancel={()=>setScrubbing(false)} onLostPointerCapture={()=>setScrubbing(false)} onBlur={()=>setScrubbing(false)} onChange={e=>seek(snap(doc,Number(e.target.value)))}/></label><Button type="button" size="sm" variant={magnet?'default':'outline'} aria-pressed={magnet} title="Magnétisme des clips et de la tête" onClick={()=>setMagnet(v=>!v)}><Magnet/>Magnétisme</Button><label className="text-sm">Zoom ×{zoom}<input aria-label="Zoom timeline" type="range" min="1" max="4" step="1" value={zoom} className="block accent-primary" onChange={e=>setZoom(Number(e.target.value))}/></label></div>
 <div className="flex flex-wrap gap-2 items-center"><Button type="button" size="sm" variant="outline" disabled={disabled} onClick={selectAll}>Tout sélectionner</Button><Button type="button" size="sm" variant="outline" disabled={disabled||!selection.length} title="Copier (Ctrl+C)" onClick={copy}><Copy aria-hidden="true"/>Copier</Button><Button type="button" size="sm" variant="outline" disabled={disabled||!selectionValid} title="Couper (Ctrl+X)" onClick={()=>remove(true)}><Scissors aria-hidden="true"/>Couper</Button><Button type="button" size="sm" variant="outline" disabled={disabled||!clipboard||clipboard.projectId!==p.id} title="Coller (Ctrl+V)" onClick={paste}><ClipboardPaste aria-hidden="true"/>Coller</Button>{clipboard&&clipboard.projectId===p.id&&<span className="text-xs text-muted-foreground">{clipboard.items.length} clip(s) dans le presse-papiers</span>}</div>
 <details className="text-xs text-muted-foreground"><summary className="cursor-pointer">Raccourcis clavier</summary><p className="pt-2">Ctrl+A tout sélectionner · Ctrl+C copier · Ctrl+X couper · Ctrl+V coller · Suppr retirer · Ctrl+B scinder · Ctrl+Z annuler · Ctrl+Y rétablir · ←/→ image précédente/suivante · Début/Fin · +/− zoom · Échap désélectionner · Espace lecture/pause · K pause · L lecture avant.</p></details>
 {audioEnvelopes.isError&&<p role="status" className="text-xs text-muted-foreground">Courbes audio enregistrées indisponibles · affichage des niveaux de base.</p>}
 <Timeline envelopes={compactEnvelopes} key={p.id+':'+p.revision} doc={doc} assets={assets} head={head} zoom={zoom} selected={selection} editable={!disabled} magnet={magnet} onSeek={seek} onScrubChange={setScrubbing} onSelect={select} onEditStart={()=>{setPlaying(false);setScrubbing(false);}} onEdit={prepare} mediaDrag={mediaDrag} projectId={p.id} revision={p.revision} onTrackToggle={(id,field)=>prepare({kind:'toggle',id,field},'Modifier l’état de la piste')} onMediaDrop={(assetId,trackId,start)=>{const drag=dragRef.current;endMediaDrag();if(drag?.assetId===assetId&&drag.projectId===p.id&&drag.revision===p.revision)prepare({kind:'insert',id:uid(),assetId,trackId,start},'Insérer le média sur la timeline');}}/>
 {found&&found.clip.asset_id&&assets.has(found.clip.asset_id)&&<ClipAutomationEditor key={p.revision+':'+found.clip.id} doc={doc} clip={found.clip} track={found.track} asset={assets.get(found.clip.asset_id)!} assets={assets} candidate={candidate} head={head} seek={seek} disabled={disabled||!savedAutomation.isSuccess} dirty={!!automationDrafts[automationKey]} setCandidate={d=>changeDrafts(updateDraft(draftsRef.current,automationKey,d))} save={()=>void persistAutomation()} pause={()=>setPlaying(false)} onWaveformPreview={envelope=>setWaveformPreview(envelope?{key:automationKey,envelope}:null)}/>}
 <details className="text-sm"><summary className="cursor-pointer text-muted-foreground">Texte et sous-titres</summary><div className="pt-2">
 <form className="grid gap-2 sm:grid-cols-[1fr_2fr_1fr_auto] items-end" onSubmit={e=>{e.preventDefault();try{prepare({kind:'caption',id:uid(),trackId:captionTrack,start:snap(doc,head),duration:ticks(captionDuration),text:caption},'Ajouter un texte ou sous-titre');}catch(e){setError(e instanceof Error?e.message:'Texte invalide.');}}}><label className="grid gap-1 text-sm">Piste texte<NativeSelect value={doc.tracks.some(t=>t.id===captionTrack&&!t.locked&&['text','subtitle'].includes(t.type))?captionTrack:''} disabled={disabled} onChange={e=>setCaptionTrack(e.target.value)}><NativeSelectOption value="">Choisir</NativeSelectOption>{doc.tracks.filter(t=>!t.locked&&['text','subtitle'].includes(t.type)).map(t=><NativeSelectOption key={t.id} value={t.id}>{t.name}</NativeSelectOption>)}</NativeSelect></label><label className="grid gap-1 text-sm">Texte / sous-titre<Input value={caption} maxLength={160} disabled={disabled} onChange={e=>setCaption(e.target.value)}/></label><label className="grid gap-1 text-sm">Durée (s)<Input value={captionDuration} inputMode="decimal" disabled={disabled} onChange={e=>setCaptionDuration(e.target.value)}/></label><Button type="submit" disabled={disabled||!caption.trim()||!doc.tracks.some(t=>t.id===captionTrack&&!t.locked&&['text','subtitle'].includes(t.type))}>Insérer à la tête</Button></form></div></details>

 <details className="text-sm"><summary className="cursor-pointer text-muted-foreground">Réglages des pistes</summary><div className="grid gap-2 pt-2">{doc.tracks.map(t=><div key={t.id} className="flex flex-wrap items-center gap-2 border rounded-lg p-2"><span className="text-sm font-medium">{t.name}</span>{(['locked','muted','hidden'] as const).map(field=><Button type="button" size="sm" variant="outline" key={field} disabled={disabled} aria-pressed={t[field]} onClick={()=>prepare({kind:'toggle',id:t.id,field},'Modifier l’état de la piste '+t.name)}>{field==='locked'?(t.locked?'Déverrouiller':'Verrouiller'):field==='muted'?(t.muted?'Réactiver le son':'Couper le son'):(t.hidden?'Afficher':'Masquer')}</Button>)}</div>)}</div></details></CardContent></Card>}/></>}
 {p&&<details className="border rounded-lg p-2 text-sm"><summary className="cursor-pointer text-muted-foreground">Outils historiques et Studio Qt</summary><div className="pt-2"><NativeLaunch key={p.id} project={p} disabled={disabled} onLaunch={()=>setPlaying(false)}/></div></details>}
 {p&&<details className="hq-studio-secondary"><summary>Arrangement assisté</summary><ArrangementPanel project={p} assets={assets} disabled={busy||!!intent||importFiles.length>0||blocked||!a.isSuccess}/></details>}

 {importFiles.length>0&&<ConfirmationDialog title="Importer des médias" description="Import local dans la médiathèque · 256 Mio maximum par fichier" busy={busy} onCancel={()=>{setImportFiles([]);setImportChecked(false);}}><ul className="max-h-48 overflow-auto grid gap-1 text-sm">{importFiles.map((file,i)=><li key={i} className="wrap-anywhere">{file.name}</li>)}</ul><p className="text-xs text-muted-foreground">Les fichiers sont importés un par un. Les doublons identiques sont réutilisés. Aucun ajout automatique au montage, rendu ni publication.</p>{busy&&<div role="status" className="grid gap-1 text-sm"><span>{importDone} / {importFiles.length} fichier(s) traité(s)</span><progress className="w-full accent-primary" max={importFiles.length} value={importDone}/></div>}<label className="flex gap-2 text-sm"><input type="checkbox" className="accent-primary" checked={importChecked} disabled={busy} onChange={e=>setImportChecked(e.target.checked)}/>Je confirme cet import.</label><div className="flex gap-2"><Button type="button" disabled={busy||!importChecked||blocked} onClick={()=>void confirmImport()}>Importer</Button><Button type="button" variant="outline" disabled={busy} onClick={()=>{setImportFiles([]);setImportChecked(false);}}>Annuler</Button></div></ConfirmationDialog>}
 {intent&&<ConfirmationDialog title={intent.label} description={'Projet r'+intent.base.revision+' · écriture native avec contrôle de révision'} busy={busy} onCancel={()=>{setIntent(null);setChecked(false);}}><label className="flex gap-2 text-sm"><input type="checkbox" className="accent-primary" checked={checked} disabled={!valid||busy} onChange={e=>setChecked(e.target.checked)}/>Je confirme cette modification.</label>{!valid&&<p role="alert">Révision modifiée : annule et relis le projet.</p>}<div className="flex gap-2"><Button type="button" disabled={!checked||!valid||busy} onClick={()=>void confirm()}>Enregistrer</Button><Button type="button" variant="outline" disabled={busy} onClick={()=>{setIntent(null);setChecked(false);}}>Annuler</Button></div></ConfirmationDialog>}

 <p className="text-xs text-muted-foreground">Aperçu local approximatif, effets et sous-titres éditables. Le rendu utilise la file FFmpeg native. Les demandes de publication sont préparées dans les exports ; l’éditeur Creative reste natif.</p></main>;
}
