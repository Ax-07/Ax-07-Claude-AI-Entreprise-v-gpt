"use strict";
/* Accueil du studio : vidéos de l'agent en attente de décision (lecture seule, /api/studio).
   La décision elle-même se prend dans le Centre de décisions du cockpit. */
(async()=>{
  const list=document.getElementById("review"),count=document.getElementById("review-count");
  try{
    const response=await fetch("/api/studio");
    if(!response.ok)throw Error();
    const data=await response.json();
    const channels=Object.fromEntries((data.channels||[]).map(c=>[c.id,c.name||c.id]));
    const rows=(data.videos||[]).filter(v=>v.status==="proposed");
    count.textContent=String(rows.length);count.hidden=!rows.length;
    list.replaceChildren();
    for(const v of rows){
      const li=document.createElement("li");li.className="review-card";
      const thumb=document.createElement("div");thumb.className="thumb f"+String(v.format||"16:9").replace(":","x");thumb.textContent=v.duration?Math.round(v.duration)+" s":"Vidéo";
      const title=document.createElement("strong");title.textContent=v.title||"Vidéo sans titre";
      const meta=document.createElement("span");meta.className="meta";meta.textContent=(channels[v.channel]||v.channel||"")+" · "+String(v.updated_at||v.created_at||"").slice(0,10);
      const link=document.createElement("a");link.className="button primary";link.href="/#decisions";link.textContent="Décider";
      li.append(thumb,title,meta,link);list.append(li);
    }
    if(!rows.length){const li=document.createElement("li");li.className="empty";li.textContent="Rien à valider pour l’instant.";list.append(li);}
  }catch{
    list.replaceChildren();const li=document.createElement("li");li.className="empty";li.textContent="Vidéos de l’agent indisponibles.";list.append(li);
  }
})();
