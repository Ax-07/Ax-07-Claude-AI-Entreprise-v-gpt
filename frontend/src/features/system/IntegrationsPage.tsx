import {useState,useRef} from 'react';
import {useIsMutating} from '@tanstack/react-query';
import {PlugIcon,RefreshCwIcon,MicIcon} from 'lucide-react';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Button} from '@/components/ui/button';
import {Badge} from '@/components/ui/badge';
import {Skeleton} from '@/components/ui/skeleton';
import {pageHref} from '@/components/layout/navigation';
import {useIntegrations,useVoiceCheck} from './queries';
import {integrationSummary,type Integration} from './model';
function Service({r}:{r:Integration}){
  return <Card><CardHeader><div className="flex flex-wrap gap-2 justify-between items-center"><CardTitle>{r.name}</CardTitle><Badge variant={r.ok?'outline':'secondary'}>{r.ok?'Configuration détectée':'Non configuré / désactivé'}</Badge></div></CardHeader><CardContent className="grid gap-2"><p className="text-sm text-muted-foreground whitespace-pre-wrap wrap-anywhere">{r.detail}</p>{r.channels!==null&&<p className="text-sm">{r.channels} chaîne(s) configurée(s)</p>}</CardContent></Card>;
}
function VoiceService({r}:{r:Integration}){
  const m=useVoiceCheck(),active=useIsMutating({mutationKey:['elevenlabs-check']})>0,lock=useRef(false);
  const [checked,setChecked]=useState(false);
  async function check(){if(!r.ok||!checked||active||lock.current)return;lock.current=true;try{await m.mutateAsync();}catch{/* état d'erreur affiché par la mutation */}finally{lock.current=false;setChecked(false);}}
  return <Card className="border-primary"><CardHeader><div className="flex flex-wrap gap-2 items-center"><MicIcon className="size-5 text-primary" aria-hidden="true"/><CardTitle>ElevenLabs</CardTitle><Badge variant="outline">{r.ok?'Clé détectée':'Clé absente'}</Badge></div><CardDescription>{r.defaultProvider?'Fournisseur vocal par défaut':'Fournisseur vocal'} · {r.channels??'—'} chaîne(s) · {r.missingVoices??'—'} sans voix choisie</CardDescription></CardHeader><CardContent className="grid gap-3"><p className="text-sm text-muted-foreground">Le test interroge la liste des voix via le serveur. Il ne génère aucun audio, et ne vérifie pas le droit de synthèse vocale. Une clé présente ne garantit pas une connexion fonctionnelle.</p>
    {r.ok&&<label className="flex gap-2 text-sm"><input type="checkbox" className="accent-primary" checked={checked} disabled={active} onChange={e=>setChecked(e.target.checked)}/>J’autorise cette requête de diagnostic vers ElevenLabs.</label>}
    <div className="flex flex-wrap items-center gap-3"><Button type="button" disabled={!r.ok||!checked||active} onClick={()=>void check()}>{active?'Vérification…':'Tester l’accès aux voix'}</Button><a className="text-sm text-primary underline" href="/react-preview/index.html#/studio/voices">Configurer les voix dans le Studio</a></div>
    {m.isSuccess&&<p role="status" className="text-sm">Accès à la liste vérifié · {m.data} voix disponibles. Droit de synthèse non vérifié.</p>}{m.isError&&<p role="alert" className="text-sm text-destructive">{m.error instanceof Error?m.error.message:'Test indisponible.'}</p>}
    {!r.ok&&<p className="text-sm">Configure la clé dans le fichier .env local, puis redémarre le serveur et le moteur. Ne saisis aucune clé dans cette interface.</p>}
  </CardContent></Card>;
}
export default function IntegrationsPage(){
  const q=useIntegrations(),rows=q.isSuccess?q.data:[],m=integrationSummary(rows);
  const eleven=rows.find(r=>r.id==='elevenlabs'),studio=rows.filter(r=>r.id==='openai-tts'||r.id==='youtube'),other=rows.filter(r=>!['elevenlabs','openai-tts','youtube'].includes(r.id??''));
  return <main id="main" tabIndex={-1} className="grid min-w-0 content-start gap-4"><header className="flex flex-wrap items-center justify-between gap-3"><div className="flex items-center gap-3"><PlugIcon className="size-7 text-primary" aria-hidden="true"/><div><h1 className="text-3xl font-semibold">Intégrations</h1><p className="text-sm text-muted-foreground">Configuration locale des services et diagnostic volontaire</p></div></div><Button type="button" variant="outline" disabled={q.isFetching} onClick={()=>void q.refetch()}><RefreshCwIcon className="size-4" aria-hidden="true"/>Actualiser</Button></header>
  {q.isPending&&<Skeleton className="h-40"/>}{q.isError&&<p role="alert" className="rounded-lg border border-destructive p-3">{q.error.message}</p>}
  {q.isSuccess&&<><div className="grid grid-cols-2 gap-3 sm:grid-cols-3">{[['Services',m.total],['Configuration détectée',m.configured],['Non configurés / désactivés',m.missing]].map(([l,v])=><Card size="sm" key={l}><CardHeader><CardDescription>{l}</CardDescription><CardTitle className="text-2xl">{v}</CardTitle></CardHeader></Card>)}</div><p className="text-sm text-muted-foreground">Ces états décrivent la configuration, pas la disponibilité effective des services. L’actualisation ne teste aucun fournisseur externe.</p><h2 className="font-semibold">Studio vidéo et voix</h2>{eleven&&<VoiceService r={eleven}/>}<div className="grid gap-3 md:grid-cols-2">{studio.map(r=><Service key={r.id} r={r}/>)}</div><h2 className="font-semibold">Autres intégrations</h2><div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{other.map(r=><Service key={r.id??r.name} r={r}/>)}</div></>}
  <p className="text-sm text-muted-foreground">Les secrets restent dans .env. Aucune saisie ni modification de clé dans React. <a className="text-primary underline" href={pageHref('maintenance')}>Maintenance</a> · <a className="text-primary underline" href="/#integrations">Interface historique</a>.</p></main>;
}
