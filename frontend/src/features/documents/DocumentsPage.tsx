import {useState,type FormEvent} from 'react';
import {useQuery} from '@tanstack/react-query';
import {RefreshCwIcon,FileTextIcon,DownloadIcon,SearchIcon} from 'lucide-react';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {Badge} from '@/components/ui/badge';
import {Skeleton} from '@/components/ui/skeleton';
import {Table,TableHeader,TableBody,TableRow,TableHead,TableCell} from '@/components/ui/table';
import {getDocuments,getPreview,getLibrary,getLibraryDetail} from '@/api/knowledge';
import {dateLabel} from '@/features/sales/model';
import {safePath,textual,downloadable,downloadHref,fileSize} from './model';
function ErrorText({error}:{error:Error}){return <p role="alert" className="rounded-lg border border-destructive p-3 text-sm">{error.message}</p>;}
function Preview({path}:{path:string}){
  const q=useQuery({queryKey:['documents','preview',path],queryFn:({signal})=>getPreview(path,{signal}),gcTime:0,retry:false});
  return <Card><CardHeader><CardTitle className="wrap-anywhere">{path}</CardTitle><CardDescription>Aperçu texte brut, jamais exécuté.</CardDescription></CardHeader><CardContent className="grid gap-2">{q.isPending&&<Skeleton className="h-24"/>}{q.isError&&<ErrorText error={q.error}/>}
    {q.isSuccess&&<>{q.data.truncated&&<p role="note" className="text-sm text-muted-foreground">Aperçu tronqué à 300 000 caractères. Télécharge le fichier pour le lire intégralement.</p>}<pre className="max-h-[65vh] overflow-auto whitespace-pre-wrap wrap-anywhere rounded-lg border p-3 text-sm">{q.data.content||'(vide)'}</pre></>}
  </CardContent></Card>;
}
function FilesPanel(){
  const q=useQuery({queryKey:['documents'],queryFn:({signal})=>getDocuments({signal}),gcTime:0,retry:false});
  const [term,setTerm]=useState(''),[page,setPage]=useState(1),[selected,setSelected]=useState<string|null>(null);
  const rows=q.isSuccess?q.data.filter(r=>r.path.toLowerCase().includes(term.trim().toLowerCase())):[],p=Math.min(page,Math.max(1,Math.ceil(rows.length/25)));
  const active=rows.find(r=>r.path===selected);
  return <section className="grid gap-3"><Card><CardHeader><CardTitle>Livrables et fichiers</CardTitle><CardDescription>300 fichiers les plus récents de l’espace de travail. Téléchargement en pièce jointe, 50 Mio maximum ; le serveur contrôle le chemin.</CardDescription></CardHeader><CardContent className="grid gap-3">
    <div className="flex flex-wrap items-end gap-2"><label className="grid flex-1 gap-1 text-sm">Rechercher<Input value={term} type="search" placeholder="Nom ou dossier…" onChange={e=>{setTerm(e.target.value);setPage(1);setSelected(null);}}/></label><Button type="button" variant="outline" disabled={q.isFetching} onClick={()=>void q.refetch()}><RefreshCwIcon className="size-4" aria-hidden="true"/>Actualiser</Button></div>
    {q.isPending&&<Skeleton className="h-32"/>}{q.isError&&<ErrorText error={q.error}/>}
    {q.isSuccess&&<><Table><TableHeader><TableRow>{['Fichier','Taille','Modifié','Actions'].map(h=><TableHead scope="col" key={h}>{h}</TableHead>)}</TableRow></TableHeader><TableBody>{rows.slice((p-1)*25,p*25).map(r=><TableRow key={r.path}><TableCell className="whitespace-normal wrap-anywhere"><div className="flex gap-2"><FileTextIcon className="size-4 shrink-0" aria-hidden="true"/>{r.path}</div></TableCell><TableCell>{fileSize(r.size)}</TableCell><TableCell>{dateLabel(r.modified)}</TableCell><TableCell><div className="flex flex-wrap gap-2">{safePath(r.path)&&textual(r.path)&&<Button type="button" size="sm" variant="outline" aria-pressed={selected===r.path} onClick={()=>setSelected(r.path)}>Lire</Button>}{downloadable(r)?<a className="inline-flex items-center gap-1 text-sm text-primary underline" href={downloadHref(r.path)}><DownloadIcon className="size-4" aria-hidden="true"/>Télécharger</a>:<span className="text-xs text-muted-foreground">Téléchargement indisponible</span>}</div>{!textual(r.path)&&<p className="text-xs text-muted-foreground">Pas d’aperçu texte</p>}</TableCell></TableRow>)}{!rows.length&&<TableRow><TableCell colSpan={4}>Aucun fichier correspondant.</TableCell></TableRow>}</TableBody></Table>
    <div className="flex flex-wrap justify-between gap-2"><p role="status" className="text-sm text-muted-foreground">{rows.length} fichier(s) · page {p}</p><div className="flex gap-2"><Button type="button" variant="outline" disabled={p===1} onClick={()=>{setPage(p-1);setSelected(null);}}>Précédent</Button><Button type="button" variant="outline" disabled={p*25>=rows.length} onClick={()=>{setPage(p+1);setSelected(null);}}>Suivant</Button></div></div></>}
  </CardContent></Card>{active&&safePath(active.path)&&textual(active.path)&&<Preview key={active.path} path={active.path}/>}</section>;
}
function LibraryDetail({id}:{id:number}){
  const q=useQuery({queryKey:['documents','library-item',id],queryFn:({signal})=>getLibraryDetail(id,{signal}),gcTime:0,retry:false});
  return <Card><CardHeader><CardTitle>Entrée #{id}</CardTitle></CardHeader><CardContent className="grid gap-2">{q.isPending&&<Skeleton className="h-24"/>}{q.isError&&<ErrorText error={q.error}/>}
    {q.isSuccess&&<><p className="font-medium wrap-anywhere">{q.data.key}</p><p className="text-sm text-muted-foreground">{q.data.agent} · {dateLabel(q.data.created_at)}{q.data.task_id?' · tâche #'+q.data.task_id:''}</p><pre className="max-h-[65vh] overflow-auto whitespace-pre-wrap wrap-anywhere rounded-lg border p-3 text-sm">{q.data.content||'(vide)'}</pre></>}
  </CardContent></Card>;
}
function LibraryPanel(){
  const [draft,setDraft]=useState(''),[query,setQuery]=useState(''),[selected,setSelected]=useState<number|null>(null);
  const q=useQuery({queryKey:['documents','library',query],queryFn:({signal})=>getLibrary(query,{signal}),gcTime:0,retry:false});
  function search(e:FormEvent){e.preventDefault();setSelected(null);if(query===draft.trim())void q.refetch();else setQuery(draft.trim());}
  return <section className="grid gap-3"><Card><CardHeader><CardTitle>Bibliothèque des recherches</CardTitle><CardDescription>Recherche dans le cache serveur, sans nouvel appel web. 60 résultats au maximum ; conservation historique 30 jours.</CardDescription></CardHeader><CardContent className="grid gap-3"><form onSubmit={search} className="flex flex-wrap gap-2 items-end"><label className="grid flex-1 gap-1 text-sm">Mots-clés<Input maxLength={200} value={draft} onChange={e=>setDraft(e.target.value)} placeholder="Rechercher dans les contenus…"/></label><Button type="submit"><SearchIcon className="size-4" aria-hidden="true"/>Chercher</Button></form>
    {q.isPending&&<Skeleton className="h-32"/>}{q.isError&&<ErrorText error={q.error}/>}
    {q.isSuccess&&<><p className="text-sm text-muted-foreground">{q.data.total} entrées au total, dont {q.data.searches} recherches · {q.data.items.length} résultat(s) affiché(s).</p><Table><TableHeader><TableRow>{['Type / contenu','Agent','Date','Action'].map(h=><TableHead scope="col" key={h}>{h}</TableHead>)}</TableRow></TableHeader><TableBody>{q.data.items.map(r=><TableRow key={r.id}><TableCell className="whitespace-normal wrap-anywhere"><Badge variant="outline">{r.kind==='search'?'Recherche':'Page'}</Badge><p>{r.key}</p></TableCell><TableCell>{r.agent}</TableCell><TableCell>{dateLabel(r.created_at)}</TableCell><TableCell><Button type="button" size="sm" variant="outline" aria-pressed={selected===r.id} onClick={()=>setSelected(r.id)}>Consulter</Button></TableCell></TableRow>)}{!q.data.items.length&&<TableRow><TableCell colSpan={4}>Aucun résultat.</TableCell></TableRow>}</TableBody></Table></>}
  </CardContent></Card>{q.isSuccess&&selected!==null&&q.data.items.some(r=>r.id===selected)&&<LibraryDetail key={selected} id={selected}/>}</section>;
}
export default function DocumentsPage(){
  const [tab,setTab]=useState<'files'|'library'>('files');
  return <main id="main" tabIndex={-1} className="grid min-w-0 content-start gap-4"><header><p className="text-sm text-muted-foreground">Système / Documents</p><h1 className="text-3xl font-semibold">Documents</h1><p className="text-sm text-muted-foreground">Livrables des agents et recherches enregistrées</p></header><div role="group" aria-label="Bibliothèques" className="flex flex-wrap gap-2"><Button type="button" variant={tab==='files'?'default':'outline'} aria-pressed={tab==='files'} onClick={()=>setTab('files')}>Livrables</Button><Button type="button" variant={tab==='library'?'default':'outline'} aria-pressed={tab==='library'} onClick={()=>setTab('library')}>Recherches web</Button></div>{tab==='files'?<FilesPanel/>:<LibraryPanel/>}<p className="text-sm text-muted-foreground">Lecture seule. Les aperçus protégés liés aux validations restent dans leur circuit d’origine. <a className="text-primary underline" href="/#files">Cockpit historique</a></p></main>;
}
