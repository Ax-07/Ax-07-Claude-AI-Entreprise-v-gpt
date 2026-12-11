import {useId,useLayoutEffect,useRef,type ReactNode} from 'react';

// Primitive HTML top-layer : pas de styles inline, compatible CSP/WebView2.
// Les actions et les contrôles métier restent chez le composant appelant.
export function ConfirmationDialog({title,description,busy,onCancel,children}:{
 title:string;description?:string;busy:boolean;onCancel:()=>void;children:ReactNode;
}){
 const ref=useRef<HTMLDialogElement>(null);
 const titleId=useId(),descriptionId=useId();
 useLayoutEffect(()=>{
  const dialog=ref.current;
  if(!dialog)return;
  const previous=document.activeElement instanceof HTMLElement?document.activeElement:null;
  dialog.showModal();
  // Focus initial sur le titre, jamais sur une action de confirmation.
  dialog.querySelector<HTMLElement>('[data-confirmation-title]')?.focus({preventScroll:true});
  return ()=>{
   if(dialog.open)dialog.close();
   if(previous?.isConnected&&!previous.matches(':disabled'))previous.focus({preventScroll:true});
   else document.getElementById('main')?.focus({preventScroll:true});
  };
 },[]);
 return <dialog ref={ref} className="hq-confirmation-dialog" aria-labelledby={titleId}
  aria-describedby={description?descriptionId:undefined} aria-modal="true" aria-busy={busy}
  onCancel={event=>{event.preventDefault();if(!busy)onCancel();}}>
  <div className="grid gap-3 p-5 sm:p-6">
   <header className="grid gap-1">
    <h2 id={titleId} data-confirmation-title tabIndex={-1} className="text-lg font-semibold wrap-anywhere">{title}</h2>
    {description&&<p id={descriptionId} className="text-sm text-muted-foreground">{description}</p>}
   </header>
   <div className="grid gap-3">{children}</div>
   {busy&&<p role="status" className="text-sm text-muted-foreground">Opération en cours…</p>}
  </div>
 </dialog>;
}
