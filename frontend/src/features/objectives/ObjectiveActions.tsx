import {useRef,useState,type FormEvent} from 'react';
import {PlusIcon,AlertTriangleIcon} from 'lucide-react';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {Textarea} from '@/components/ui/textarea';
import {NativeSelect,NativeSelectOption} from '@/components/ui/native-select';
import {missionHref} from '@/components/layout/navigation';
import type {Activity,Objective} from '@/features/missions/model';
import {UncertainWriteError} from '@/api/objectives';
import {composeObjective,emptyDraft,statusCommand,statusExplanation,textLength,type ObjectiveCommand,type ObjectiveDraft} from './model';
import {useObjectiveMutation} from './mutations';

export function ObjectiveActions({rows,activities,canCreate,canChange,onRefresh}:{
  rows:Objective[];activities:Activity[];canCreate:boolean;canChange:boolean;onRefresh:()=>Promise<boolean>;
}){
  const [draft,setDraft]=useState(emptyDraft);
  const [intent,setIntent]=useState<ObjectiveCommand|null>(null);
  const [chosen,setChosen]=useState('');
  const [feedback,setFeedback]=useState<{type:'error'|'ok';message:string;id?:number}|null>(null);
  const [uncertain,setUncertain]=useState(false);
  const [checking,setChecking]=useState(false);
  const lock=useRef(false);
  const mutation=useObjectiveMutation();
  const busy=mutation.isPending||checking;
  const activityIds=activities.flatMap(a=>a.id===null?[]:[a.id]);
  const activityName=(id:string|null)=>activities.find(a=>a.id===id)?.name??id??'Transverse';
  const setField=(field:keyof ObjectiveDraft,value:string)=>setDraft(d=>({...d,[field]:value}));
  function prepare(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    if(lock.current||busy||uncertain||!canCreate)return;
    try{setIntent({kind:'create',body:composeObjective(draft,activityIds)});setFeedback(null);}
    catch(err){setFeedback({type:'error',message:err instanceof Error?err.message:'Consigne invalide.'});}
  }
  function prepareStatus(){
    if(lock.current||busy||uncertain||!canChange)return;
    const o=rows.find(o=>String(o.id)===chosen);
    if(!o)return;
    try{setIntent(statusCommand(o.id,o.status));setFeedback(null);}
    catch(err){setFeedback({type:'error',message:err instanceof Error?err.message:'État invalide.'});}
  }
  const current=intent?.kind==='status'?rows.find(o=>o.id===intent.id):undefined;
  const validIntent=intent?.kind==='create'?canCreate&&(intent.body.activity===null||activityIds.includes(intent.body.activity))
    :intent?.kind==='status'?canChange&&current?.status===intent.previous:false;
  async function confirm(){
    if(!intent||!validIntent||lock.current||busy||uncertain)return;
    lock.current=true;
    const command=intent;
    setFeedback(null);
    try{
      const result=await mutation.mutateAsync(command);
      setFeedback({type:'ok',id:result.id,message:result.kind==='create'?'Objectif créé. Le PDG pourra le prendre en charge au prochain cycle.':'État de l’objectif mis à jour par le serveur.'});
      if(command.kind==='create')setDraft(emptyDraft());
      setIntent(null);
    }catch(err){
      setIntent(null);
      if(err instanceof UncertainWriteError)setUncertain(true);
      setFeedback({type:'error',message:err instanceof Error?err.message:'Opération non confirmée.'});
    }finally{lock.current=false;mutation.reset();}
  }
  async function checkAgain(){
    if(lock.current||checking)return;
    lock.current=true;setChecking(true);
    try{
      if(await onRefresh()){
        setFeedback({type:'error',message:'Liste relue. Contrôle si l’opération a déjà eu lieu avant de préparer une nouvelle commande.'});
        setUncertain(false);
      }else setFeedback({type:'error',message:'Impossible de relire les objectifs. Les écritures restent bloquées.'});
    }finally{setChecking(false);lock.current=false;}
  }
  const disabled=busy||uncertain||intent!==null;
  return <section aria-label="Gestion des objectifs" className="grid gap-3">
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><PlusIcon className="size-5 text-primary" aria-hidden="true"/>Nouvel objectif</CardTitle>
        <CardDescription>Prépare la consigne du PDG. Aucune mission n’est créée avant la confirmation.</CardDescription></CardHeader>
      <CardContent>
        <form onSubmit={prepare} className="grid gap-3">
          <fieldset disabled={disabled||!canCreate} className="grid gap-3 disabled:opacity-70">
            <label className="grid gap-1 text-sm">Résultat attendu<Textarea required rows={3} value={draft.text} onChange={e=>setField('text',e.target.value)} placeholder="Décris le résultat attendu…"/></label>
            <div className="grid gap-3 sm:grid-cols-3">
              <label className="grid gap-1 text-sm">Activité<NativeSelect value={draft.activity} onChange={e=>setField('activity',e.target.value)}>
                <NativeSelectOption value="">Transverse</NativeSelectOption>{activities.filter(a=>a.id!==null).map(a=><NativeSelectOption key={a.id} value={a.id??''}>{a.name}</NativeSelectOption>)}</NativeSelect></label>
              <label className="grid gap-1 text-sm">Échéance souhaitée<Input type="date" value={draft.deadline} onChange={e=>setField('deadline',e.target.value)}/></label>
              <label className="grid gap-1 text-sm">Budget indicatif USD<Input type="number" min="0" step="0.01" value={draft.budget} onChange={e=>setField('budget',e.target.value)} placeholder="Ex. 10.00"/></label>
            </div>
            <label className="grid gap-1 text-sm">Critères de réussite<Textarea rows={2} value={draft.criteria} onChange={e=>setField('criteria',e.target.value)} placeholder="Livrables et critères de réussite"/></label>
            <p className="text-xs text-muted-foreground">L’échéance et le budget sont indicatifs : ils ne modifient pas les plafonds techniques. Consigne complète : 1 000 caractères maximum.</p>
            <div><Button type="submit" disabled={disabled||!canCreate}>Préparer la création</Button></div>
          </fieldset>
        </form>
        {!canCreate&&<p className="mt-2 text-sm text-muted-foreground">Création indisponible tant que les objectifs ou les activités ne sont pas chargés.</p>}
      </CardContent>
    </Card>
    <Card><CardHeader><CardTitle>Mettre en pause ou réactiver</CardTitle><CardDescription>Les changements sont enregistrés par le serveur existant.</CardDescription></CardHeader>
      <CardContent className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
        <label className="grid gap-1 text-sm">Objectif<NativeSelect value={rows.some(o=>String(o.id)===chosen)?chosen:''} disabled={disabled||!canChange} onChange={e=>setChosen(e.target.value)}>
          <NativeSelectOption value="">Choisir un objectif</NativeSelectOption>{rows.map(o=><NativeSelectOption key={o.id} value={String(o.id)}>#{o.id} · {o.text.slice(0,80)} · {o.status}</NativeSelectOption>)}</NativeSelect></label>
        <Button type="button" variant="outline" disabled={disabled||!canChange||!rows.some(o=>String(o.id)===chosen)} onClick={prepareStatus}>Préparer le changement</Button>
      </CardContent></Card>
    {intent&&<Card className="border-primary"><CardHeader><CardTitle>Confirmer {intent.kind==='create'?'la création':'le changement d’état'}</CardTitle></CardHeader>
      <CardContent className="grid gap-3">
        {intent.kind==='create'?<><p className="text-sm">Activité : {activityName(intent.body.activity)} · {textLength(intent.body.text)}/1000 caractères</p><p className="rounded-lg border p-3 whitespace-pre-wrap wrap-anywhere text-sm">{intent.body.text}</p><p className="text-sm text-muted-foreground">Cette création permet au PDG de lancer du travail lors d’un prochain cycle.</p></>:<>
          <p>Objectif #{intent.id} : {intent.status==='paused'?'mettre en pause':'réactiver'}</p><p className="text-sm wrap-anywhere">{current?.text}</p><p className="text-sm text-muted-foreground">{statusExplanation(intent)}</p></>}
        {!validIntent&&<p role="alert" className="text-sm text-destructive">Les données ont changé ou ne sont plus disponibles. Annule et prépare de nouveau la commande.</p>}
        <div className="flex flex-wrap gap-2"><Button type="button" disabled={busy||!validIntent} onClick={()=>void confirm()}>{busy?'Enregistrement…':intent.kind==='create'?'Confirmer la création':intent.status==='paused'?'Confirmer la pause':'Confirmer la réactivation'}</Button><Button type="button" variant="outline" disabled={busy} onClick={()=>setIntent(null)}>Annuler</Button></div>
      </CardContent></Card>}
    {feedback&&<div role={feedback.type==='error'?'alert':'status'} className={'rounded-lg border p-3 text-sm '+(feedback.type==='error'?'border-destructive':'border-primary')}>
      <p>{feedback.message}</p>{feedback.type==='ok'&&feedback.id!==undefined&&<a href={missionHref({kind:'objectif',id:feedback.id})} className="text-primary underline">Ouvrir le dossier #{feedback.id}</a>}
    </div>}
    {uncertain&&<Card className="border-destructive"><CardContent className="grid gap-2"><div className="flex items-center gap-2"><AlertTriangleIcon className="size-5 text-destructive" aria-hidden="true"/><strong>Résultat non confirmé</strong></div><p className="text-sm">Avant toute nouvelle écriture, relis les objectifs et vérifie si la commande a déjà été enregistrée. Ne renvoie pas une création à l’aveugle.</p><Button type="button" variant="outline" disabled={checking} onClick={()=>void checkAgain()}>{checking?'Relecture…':'Relire les objectifs'}</Button></CardContent></Card>}
  </section>;
}
