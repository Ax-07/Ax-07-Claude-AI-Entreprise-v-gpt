import {useRef,useState} from 'react';
import {useIsMutating} from '@tanstack/react-query';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Button} from '@/components/ui/button';
import {Textarea} from '@/components/ui/textarea';
import {UncertainWriteError} from '@/api/owner-write';
import {missionActionLabels,missionConsequences,prepareMissionCommand,matchesMissionCommand,type MissionVerdict,type MissionCommand} from './actions-model';
import {useMissionMutation} from './mutations';
import type {MissionDetail} from './model';

export function MissionActions({m,onRefresh}:{m:MissionDetail|null;onRefresh:()=>Promise<boolean>}){
  const [note,setNote]=useState('');
  const [intent,setIntent]=useState<MissionCommand|null>(null);
  const [feedback,setFeedback]=useState<{error:boolean;message:string}|null>(null);
  const [uncertain,setUncertain]=useState(false);
  const [checking,setChecking]=useState(false);
  const [reviewed,setReviewed]=useState(false);
  const lock=useRef(false);
  const mutation=useMissionMutation();
  const writing=useIsMutating({mutationKey:['mission-write']})>0;
  const busy=mutation.isPending||writing||checking;
  const valid=!!(m&&intent&&matchesMissionCommand(m,intent));
  function prepare(verdict:MissionVerdict){
    if(!m||busy||lock.current||uncertain||intent)return;
    try{setIntent(prepareMissionCommand(m,verdict,note));setReviewed(false);setFeedback(null);}
    catch(e){setFeedback({error:true,message:e instanceof Error?e.message:'Commande invalide.'});}
  }
  async function confirm(){
    if(!intent||!valid||!reviewed||busy||lock.current||uncertain)return;
    lock.current=true;
    try{
      const response=await mutation.mutateAsync(intent);
      setFeedback({error:false,message:response.message});setNote('');
    }catch(e){
      if(e instanceof UncertainWriteError)setUncertain(true);
      setFeedback({error:true,message:e instanceof Error?e.message:'Opération non confirmée.'});
    }finally{setIntent(null);setReviewed(false);mutation.reset();lock.current=false;}
  }
  async function reread(){
    if(lock.current||busy)return;
    lock.current=true;setChecking(true);
    try{
      if(await onRefresh()){
        setUncertain(false);
        setFeedback({error:true,message:'Dossier relu. Vérifie le journal et les tâches avant de préparer une nouvelle commande.'});
      }else setFeedback({error:true,message:'Relecture impossible. Les écritures restent bloquées.'});
    }catch{setFeedback({error:true,message:'Relecture impossible. Les écritures restent bloquées.'});}
    finally{lock.current=false;setChecking(false);}
  }
  return <section aria-label="Vérification par le propriétaire" className="grid gap-3">
    <Card><CardHeader><CardTitle>Vérification par le propriétaire</CardTitle><CardDescription>Confirme un résultat réellement vérifié ou demande une reprise.</CardDescription></CardHeader>
      <CardContent className="grid gap-3">
        {m?.archived?<p className="text-sm text-muted-foreground">Mission archivée : elle n’est plus suivie.</p>:<>
          <label className="grid gap-1 text-sm">Note de vérification<Textarea rows={3} value={note} disabled={!m||busy||uncertain||!!intent} onChange={e=>setNote(e.target.value)} placeholder="Ce qui manque ou ce qui doit être corrigé…"/></label>
          <p className="text-xs text-muted-foreground">{[...note.trim()].length}/1000 caractères · note obligatoire pour une reprise (5 caractères minimum).</p>
          <div className="flex flex-wrap gap-2">{(['ok','issue','archive'] as const).map(v=><Button key={v} type="button" variant={v==='ok'?'default':'outline'} disabled={!m||busy||uncertain||!!intent} onClick={()=>prepare(v)}>{missionActionLabels[v]}</Button>)}</div>
        </>}
        {!m&&<p className="text-sm text-muted-foreground">Dossier indisponible : aucune action autorisée.</p>}
        <p className="text-xs text-muted-foreground">La suppression définitive et le détail complet des tâches restent dans le <a className="text-primary underline" href="/#missions">cockpit historique</a>. Une commande réellement payée ne peut pas être supprimée.</p>
      </CardContent></Card>
    {intent&&<Card className="border-primary"><CardHeader><CardTitle>Confirmer : {missionActionLabels[intent.verdict]}</CardTitle></CardHeader><CardContent className="grid gap-3">
      <p className="text-sm">{m?.title??intent.kind+' #'+intent.id}</p><p className="text-sm">{missionConsequences[intent.verdict]}</p>
      {intent.note&&<p className="rounded-lg border p-3 whitespace-pre-wrap wrap-anywhere text-sm">{intent.note}</p>}
      {m?.waiting.length? <p className="text-sm text-destructive">Ce dossier contient des validations en attente. Cette vérification ne les approuve pas.</p>:null}
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1 accent-primary" checked={reviewed} disabled={busy||!valid} onChange={e=>setReviewed(e.target.checked)}/>J’ai examiné le dossier et compris les conséquences de cette action.</label>
      {!valid&&<p role="alert" className="text-sm text-destructive">Le dossier a changé. Annule et prépare une nouvelle confirmation.</p>}
      <div className="flex flex-wrap gap-2"><Button type="button" variant={intent.verdict==='archive'?'destructive':'default'} disabled={busy||!valid||!reviewed} onClick={()=>void confirm()}>{busy?'Enregistrement…':'Confirmer l’action'}</Button><Button type="button" variant="outline" disabled={busy} onClick={()=>{setIntent(null);setReviewed(false);}}>Annuler</Button></div>
    </CardContent></Card>}
    {feedback&&<p role={feedback.error?'alert':'status'} className={'rounded-lg border p-3 text-sm '+(feedback.error?'border-destructive':'border-primary')}>{feedback.message}</p>}
    {uncertain&&<Card className="border-destructive"><CardContent className="grid gap-2"><strong>Résultat non confirmé</strong><p className="text-sm">Ne renvoie pas la commande à l’aveugle. Vérifie si elle a été enregistrée.</p><Button variant="outline" type="button" disabled={busy} onClick={()=>void reread()}>Relire le dossier</Button></CardContent></Card>}
  </section>;
}
