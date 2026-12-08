import {useRef,useState} from 'react';
import {useIsMutating} from '@tanstack/react-query';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {Textarea} from '@/components/ui/textarea';
import {UncertainWriteError} from '@/api/owner-write';
import {actionLabel,legacyDecisionsHref,type Approval} from './model';
import {allowedModes,prepareDecision,decisionMatches,emailDraft,modeLabels,type DecisionCommand,type DecisionMode,type EmailEdits} from './actions-model';
import {useDecisionMutation} from './mutations';

const consequences:Record<DecisionMode,string>={
  approve:'La validation peut exécuter immédiatement une action externe ou autoriser une suite de travail. Le serveur applique ses contrôles juridiques et métier.',
  reject:'La demande est refusée. Le serveur informe l’agent selon les règles existantes.',
  change:'La demande est refusée avec une instruction de correction. L’agent devra soumettre une nouvelle demande.',
  done:'Je confirme avoir vérifié dans le service externe que l’action a réellement eu lieu.',
  'not-done':'Je confirme avoir vérifié que l’action n’a pas eu lieu. Elle reviendra en validation ; aucun renvoi automatique.',
};
function Form({a,disabled,onPrepare}:{a:Approval;disabled:boolean;onPrepare:(c:DecisionCommand)=>void}){
  const [note,setNote]=useState(''),[override,setOverride]=useState(false);
  const [email,setEmail]=useState<EmailEdits>(()=>emailDraft(a));
  const [error,setError]=useState('');
  const modes=allowedModes(a);
  function prepare(mode:DecisionMode){
    try{onPrepare(prepareDecision(a,mode,note,override,email));setError('');}
    catch(e){setError(e instanceof Error?e.message:'Commande invalide.');}
  }
  return <Card><CardHeader><CardTitle>Traiter #{a.id} · {actionLabel(a.action)}</CardTitle><CardDescription>Confirmation distincte avant tout envoi.</CardDescription></CardHeader>
    <CardContent className="grid gap-3">
      {!modes.length?<p className="text-sm text-muted-foreground">Action non prise en charge ou version serveur indisponible. <a href={legacyDecisionsHref} className="text-primary underline">Utiliser le cockpit historique</a>.</p>:<>
        {a.state==='uncertain'?<p className="rounded-lg border border-destructive p-3 text-sm">Vérifie le service externe concerné avant de choisir. Pour un email, consulte les messages envoyés. En cas de doute, laisse la demande en incident.</p>:<>
          {a.action==='send_email'&&modes.includes('approve')&&<fieldset disabled={disabled} className="grid gap-2"><legend className="mb-2 text-sm font-medium">Email à valider</legend>
            <label className="grid gap-1 text-sm">Destinataire<Input type="email" value={email.to} onChange={e=>setEmail({...email,to:e.target.value})}/></label>
            <label className="grid gap-1 text-sm">Objet<Input value={email.subject} onChange={e=>setEmail({...email,subject:e.target.value})}/></label>
            <label className="grid gap-1 text-sm">Texte<Textarea rows={7} value={email.body} onChange={e=>setEmail({...email,body:e.target.value})}/></label>
            <p className="text-xs text-muted-foreground">Les modifications peuvent imposer une nouvelle relecture juridique et une nouvelle décision.</p></fieldset>}
          <label className="grid gap-1 text-sm">{a.action==='decision'?'Réponse':'Note pour l’agent'}<Textarea rows={3} value={note} disabled={disabled} onChange={e=>setNote(e.target.value)}/></label>
          {a.legalBlock&&modes.includes('approve')&&<label className="flex items-start gap-2 rounded-lg border border-destructive p-3 text-sm"><input type="checkbox" className="mt-1 accent-primary" checked={override} disabled={disabled} onChange={e=>setOverride(e.target.checked)}/>Je décide de valider malgré l’avis juridique défavorable, sous ma responsabilité. La dérogation sera enregistrée.</label>}
          {a.action==='offer_sale'&&!modes.includes('approve')&&<p className="text-sm text-muted-foreground">Autorisation commerciale : avis favorable requis sur la version exacte, aucune dérogation.</p>}
        </>}
        <div className="flex flex-wrap gap-2">{modes.map(mode=><Button key={mode} type="button" variant={mode==='approve'?'default':'outline'} disabled={disabled} onClick={()=>prepare(mode)}>{mode==='approve'&&a.action==='decision'?'Répondre':modeLabels[mode]}</Button>)}</div>
      </>}
      {error&&<p role="alert" className="text-sm text-destructive">{error}</p>}
    </CardContent></Card>;
}
export function ApprovalActions({a,onRefresh}:{a:Approval|null;onRefresh:()=>Promise<boolean>}){
  const [intent,setIntent]=useState<DecisionCommand|null>(null),[checked,setChecked]=useState(false);
  const [feedback,setFeedback]=useState<{message:string;status:string;confirmed:boolean;id:number}|null>(null);
  const [uncertain,setUncertain]=useState(false),[checking,setChecking]=useState(false);
  const lock=useRef(false),mutation=useDecisionMutation();
  const writing=useIsMutating({mutationKey:['decision-write']})>0;
  const busy=mutation.isPending||writing||checking;
  const valid=!!(a&&intent&&decisionMatches(a,intent));
  async function confirm(){
    if(!intent||!valid||!checked||busy||lock.current||uncertain)return;
    const command=intent;lock.current=true;
    try{
      const result=await mutation.mutateAsync(command);setFeedback({...result,id:command.id});
      if(!result.confirmed&&['uncertain','processing'].includes(result.status))setUncertain(true);
    }catch(e){
      if(e instanceof UncertainWriteError)setUncertain(true);
      setFeedback({id:command.id,status:'non confirmé',confirmed:false,message:e instanceof Error?e.message:'Opération non confirmée.'});
    }finally{setIntent(null);setChecked(false);mutation.reset();lock.current=false;}
  }
  async function reread(){
    if(lock.current||busy)return;lock.current=true;setChecking(true);
    try{if(await onRefresh())setUncertain(false);}
    catch{/* conserver le blocage */}
    finally{lock.current=false;setChecking(false);}
  }
  return <section aria-label="Actions de décision" className="grid gap-3">
    {a&&<Form key={a.id+':'+a.version} a={a} disabled={busy||uncertain||!!intent} onPrepare={c=>{setIntent(c);setChecked(false);setFeedback(null);}}/>}
    {intent&&<Card className="border-primary"><CardHeader><CardTitle>Confirmer #{intent.id} · {modeLabels[intent.mode]}</CardTitle></CardHeader><CardContent className="grid gap-3">
      <p className="text-sm">{consequences[intent.mode]}</p>
      {'note' in intent.body&&intent.body.note&&<p className="rounded-lg border p-3 whitespace-pre-wrap wrap-anywhere text-sm">{intent.body.note}</p>}
      {'decision' in intent.body&&intent.body.decision==='approve'&&a?.action==='send_email'&&<dl className="grid gap-2 rounded-lg border p-3 text-sm">
        {Object.entries({...emailDraft(a),...intent.body.edits}).map(([k,v])=><div key={k}><dt className="text-xs text-muted-foreground">{k==='to'?'Destinataire':k==='subject'?'Objet':'Texte'}</dt><dd className="whitespace-pre-wrap wrap-anywhere">{v}</dd></div>)}</dl>}
      {'override_legal' in intent.body&&intent.body.override_legal&&<p className="text-sm text-destructive">Dérogation juridique explicite.</p>}
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1 accent-primary" checked={checked} disabled={busy||!valid} onChange={e=>setChecked(e.target.checked)}/>J’ai examiné la demande, les aperçus éventuels et les conséquences ; je confirme ce choix.</label>
      {!valid&&<p role="alert" className="text-sm text-destructive">Demande modifiée, masquée ou déjà traitée. Annule et relis-la.</p>}
      <div className="flex flex-wrap gap-2"><Button type="button" disabled={!valid||!checked||busy} onClick={()=>void confirm()}>{busy?'Traitement…':'Confirmer le choix'}</Button><Button type="button" variant="outline" disabled={busy} onClick={()=>{setIntent(null);setChecked(false);}}>Annuler</Button></div>
    </CardContent></Card>}
    {feedback&&<div role={feedback.confirmed?'status':'alert'} className={'rounded-lg border p-3 text-sm '+(feedback.confirmed?'border-primary':'border-destructive')}><strong>#{feedback.id} · État serveur : {feedback.status}</strong><p className="mt-1 whitespace-pre-wrap wrap-anywhere">{feedback.message}</p></div>}
    {uncertain&&<Card className="border-destructive"><CardContent className="grid gap-2"><strong>Vérification requise</strong><p className="text-sm">Vérifie les demandes et le service externe avant toute nouvelle action. Aucun renvoi automatique.</p><Button type="button" variant="outline" disabled={busy} onClick={()=>void reread()}>Relire les demandes</Button></CardContent></Card>}
  </section>;
}
