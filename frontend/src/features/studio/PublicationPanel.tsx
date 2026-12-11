import {ConfirmationDialog} from '@/components/ui/confirmation-dialog';
import {useRef,useState,type FormEvent} from 'react';
import {useQuery,useMutation,useQueryClient,useIsMutating} from '@tanstack/react-query';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {Textarea} from '@/components/ui/textarea';
import {NativeSelect,NativeSelectOption} from '@/components/ui/native-select';
import {Badge} from '@/components/ui/badge';
import {getVoiceSettings} from '@/api/voices';
import {getPublications,proposePublication} from '@/api/publication';
import {UncertainWriteError} from '@/api/owner-write';
import {ApiError} from '@/api/agents';
import {canPropose,preparePublication,publicationLabels,publicationUrl,privacyLabels,type Draft,type Privacy,type Receipt} from './publication';
import type {Job} from './exports';
type Intent={job:Job;draft:Draft};
const empty:Draft={channel:'',title:'',description:'',tags:'',privacy:'private'};
export default function PublicationPanel({jobs,projectName,disabled}:{jobs:Job[];projectName:string;disabled:boolean}){
 const qc=useQueryClient(),lock=useRef(false);
 const [selected,setSelected]=useState(''),[draft,setDraft]=useState<Draft>(empty),[intent,setIntent]=useState<Intent|null>(null),[checked,setChecked]=useState(false),[error,setError]=useState(''),[receipts,setReceipts]=useState<Record<string,Receipt>>({}),[uncertain,setUncertain]=useState<Record<string,boolean>>({});
 const ready=jobs.filter(j=>j.status==='succeeded'&&!!j.result),ids=ready.map(j=>j.id);
 const q=useQuery({queryKey:['studio','publications',ids],queryFn:({signal})=>getPublications(ids,{signal}),enabled:ids.length>0,gcTime:0,retry:false});
 const channels=useQuery({queryKey:['studio','voice-settings'],queryFn:({signal})=>getVoiceSettings({signal}),enabled:ids.length>0,gcTime:0,retry:false});
 const job=ready.find(j=>j.id===selected),rows=channels.data?.channels??[],states=q.data??{};
 const writing=useIsMutating({mutationKey:['studio-write']})>0;
 const m=useMutation({mutationKey:['studio-write'],retry:false,networkMode:'always',gcTime:0,mutationFn:async(i:Intent)=>{
   // Relire la demande et les chaînes avant l'écriture. La vérification finale du fichier et des droits reste native.
   const states=await getPublications([i.job.id]),settings=await getVoiceSettings();
   if(!canPropose(i.job,states[i.job.id]))throw new ApiError(409,'Une demande existe déjà.');
   return proposePublication(i.job,i.draft,settings.channels,states[i.job.id]);
 }});
 const busy=writing||m.isPending,blocked=busy||disabled||!!intent||!q.isSuccess||!channels.isSuccess||q.isFetching||channels.isFetching;
 const eligible=!!job&&q.isSuccess&&canPropose(job,states[job.id])&&!receipts[job.id]&&!uncertain[job.id];
 const valid=!!intent&&eligible&&job?.id===intent.job.id&&job?.result?.sha256===intent.job.result?.sha256&&rows.some(c=>c.id===intent.draft.channel);
 function choose(id:string){setSelected(id);setDraft({...empty,title:projectName.slice(0,100)});setError('');}
 function prepare(e:FormEvent){e.preventDefault();if(!job||blocked||!eligible||lock.current)return;try{preparePublication(job,draft,rows,q.data?.[job.id]);setIntent({job,draft:{...draft}});setChecked(false);setError('');}catch(e){setError(e instanceof Error?e.message:'Métadonnées invalides.');}}
 async function confirm(){
  if(!intent||!valid||!checked||busy||disabled||lock.current||q.isFetching||channels.isFetching)return;
  lock.current=true;const i=intent;
  try{const r=await m.mutateAsync(i);setReceipts(v=>({...v,[i.job.id]:r}));await qc.invalidateQueries({queryKey:['approvals']});}
  catch(e){if(e instanceof UncertainWriteError||e instanceof ApiError&&e.status===409)setUncertain(v=>({...v,[i.job.id]:true}));setError(e instanceof Error?e.message:'Demande non confirmée.');}
  finally{setIntent(null);setChecked(false);m.reset();await qc.invalidateQueries({queryKey:['studio','publications']});lock.current=false;}
 }
 if(!ready.length)return <p className="text-sm text-muted-foreground">Publication : aucun export terminé disponible.</p>;
 return <Card><CardHeader><CardTitle>Publication YouTube sécurisée</CardTitle><CardDescription>Prépare une demande pour le Centre de décisions, sans envoi direct vers YouTube. Le serveur vérifie l’empreinte du MP4, les droits des médias du plan rendu et les doublons.</CardDescription></CardHeader><CardContent className="grid gap-3">
 <div className="flex flex-wrap gap-2"><Button type="button" variant="outline" disabled={busy||!!intent||q.isFetching} onClick={()=>void q.refetch()}>Actualiser le suivi</Button><a className="self-center text-sm text-primary underline" href="/react-preview/index.html#/decisions">Centre de décisions React</a><a className="self-center text-sm text-primary underline" href="/#decisions">Centre historique</a></div>
 {q.isPending&&<p role="status">Lecture du registre…</p>}{q.isError&&<p role="alert">{q.error.message}</p>}
 {q.isSuccess&&ready.map(j=>{const s=states[j.id],r=receipts[j.id],url=s&&publicationUrl(s);return <div key={j.id} className="grid gap-1 rounded-lg border p-2 text-sm"><div className="flex flex-wrap items-center justify-between gap-2"><strong>Export #{j.id.slice(0,8)} · r{j.revision}</strong><Badge variant="outline">{s?(publicationLabels[s.status]??'État : '+s.status):r?'Demande créée':'Aucune demande trouvée'}</Badge></div>{(s?.approval_id??r?.approval_id)&&<p>Décision n°{s?.approval_id??r?.approval_id} · vidéo n°{s?.video_id??r?.video_id}</p>}{url&&<a href={url} target="_blank" rel="noopener noreferrer" className="text-primary underline">Voir sur YouTube</a>}{uncertain[j.id]&&<p role="alert">Issue inconnue ou conflit : aucun renvoi dans cette session du panneau. Vérifie le registre et le Centre de décisions.</p>}</div>;})}
 {channels.isError&&<p role="alert">{channels.error.message} <Button type="button" variant="outline" disabled={busy} onClick={()=>void channels.refetch()}>Relire les chaînes</Button></p>}
 {channels.isSuccess&&!rows.length&&<p>Aucune chaîne configurée.</p>}
 <form className="grid gap-3" onSubmit={prepare}><fieldset disabled={blocked} className="grid gap-2">
 <label className="grid gap-1 text-sm">Export à proposer<NativeSelect value={selected} onChange={e=>choose(e.target.value)}><NativeSelectOption value="">Sélectionner un export</NativeSelectOption>{ready.map(j=><NativeSelectOption key={j.id} value={j.id} disabled={!canPropose(j,q.data?.[j.id])||!!receipts[j.id]||!!uncertain[j.id]}>r{j.revision} · #{j.id.slice(0,8)}</NativeSelectOption>)}</NativeSelect></label>
 {job&&<><p className="text-xs text-muted-foreground">Révision rendue : {job.revision} · {job.result?.duration.toFixed(2)} s. Les droits du plan figé sont contrôlés par le serveur, pas déduits du projet actuel.</p><label className="grid gap-1 text-sm">Chaîne<NativeSelect required value={draft.channel} onChange={e=>setDraft({...draft,channel:e.target.value})}><NativeSelectOption value="">Choisir une chaîne</NativeSelectOption>{rows.map(c=><NativeSelectOption key={c.id} value={c.id}>{c.name??c.id}{c.active?'':' · inactive'}</NativeSelectOption>)}</NativeSelect></label>
 <label className="grid gap-1 text-sm">Titre<Input required maxLength={100} value={draft.title} onChange={e=>setDraft({...draft,title:e.target.value})}/></label>
 <label className="grid gap-1 text-sm">Description (pied de page natif ajouté côté serveur)<Textarea maxLength={4500} value={draft.description} onChange={e=>setDraft({...draft,description:e.target.value})}/></label>
 <label className="grid gap-1 text-sm">Mots-clés (virgules ou lignes, 30 maximum)<Textarea value={draft.tags} maxLength={1830} onChange={e=>setDraft({...draft,tags:e.target.value})}/></label>
 <label className="grid gap-1 text-sm">Visibilité demandée<NativeSelect value={draft.privacy} onChange={e=>setDraft({...draft,privacy:e.target.value as Privacy})}>{(Object.keys(privacyLabels) as Privacy[]).map(k=><NativeSelectOption key={k} value={k}>{privacyLabels[k]}</NativeSelectOption>)}</NativeSelect></label>
 <p className="text-xs text-muted-foreground">Une licence déclarée n’est pas une preuve juridique. Le Juridique et le propriétaire examinent la demande avant l’envoi.</p><div><Button type="submit" disabled={!eligible||!draft.channel}>Préparer la demande</Button></div></>}
 </fieldset></form>
 {intent&&<ConfirmationDialog title="Confirmer la transmission au Centre de décisions" busy={busy} onCancel={()=>{setIntent(null);setChecked(false);}}><p className="text-sm wrap-anywhere">{intent.draft.title} · {intent.draft.channel} · {privacyLabels[intent.draft.privacy]} · export #{intent.job.id.slice(0,8)} (r{intent.job.revision})</p><p className="whitespace-pre-wrap wrap-anywhere text-sm">{intent.draft.description}</p><p className="text-sm wrap-anywhere">Mots-clés : {intent.draft.tags||'Aucun'}</p><label className="flex gap-2 text-sm"><input type="checkbox" className="accent-primary" checked={checked} disabled={!valid||busy||disabled} onChange={e=>setChecked(e.target.checked)}/>Je confirme la demande et avoir vérifié les droits nécessaires à cette publication.</label><div className="flex gap-2"><Button type="button" disabled={!valid||!checked||busy||disabled||q.isFetching||channels.isFetching} onClick={()=>void confirm()}>Envoyer pour validation</Button><Button type="button" variant="outline" disabled={busy} onClick={()=>{setIntent(null);setChecked(false);}}>Retour</Button></div></ConfirmationDialog>}
 {error&&<p role="alert" className="text-sm text-destructive">{error}</p>}
 {selected&&receipts[selected]&&<p role="status">Demande n°{receipts[selected].approval_id} créée. Aucune publication directe n’a été effectuée.</p>}
 </CardContent></Card>;
}
