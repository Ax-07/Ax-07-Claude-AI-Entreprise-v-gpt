"use strict";
/* Accueil unique du studio (07/12/2026) : vidéos et images de l'agent Vidéo, chaînes et réglages des voix,
   repris de l'ancienne fenêtre « Studio vidéo » du cockpit. Mêmes API (/api/studio, /api/video/*) ;
   toute publication reste une décision du Centre de décisions. */
(()=>{
const $=id=>document.getElementById(id);
const STATUS={rendering:"Rendu en cours",rendered:"Rendue",failed:"Échec",replaced:"Remplacée",proposed:"À valider",
  published:"Publiée",rejected:"Refusée",pending:"À valider",approved:"Validée"};
const PRIVACY={private:"privée",unlisted:"non répertoriée",public:"publique"};
function node(tag,attrs={},...kids){
  const n=document.createElement(tag);
  for(const [k,v] of Object.entries(attrs)){if(v===false||v===null||v===undefined)continue;if(k==="class")n.className=v;else if(k==="text")n.textContent=v;else if(k.startsWith("on"))n[k]=v;else n.setAttribute(k,v===true?"":v);}
  for(const k of kids.flat())if(k!==null&&k!==undefined&&k!==false)n.append(k);
  return n;
}
async function call(method,path,data){
  const options={method};
  if(data!==undefined){options.headers={"X-AI-Studio":"1","Content-Type":"application/json"};options.body=JSON.stringify(data);}
  const r=await fetch(path,options);let v={};try{v=await r.json();}catch{}
  if(!r.ok)throw Error(v.error||"Requête refusée");return v;
}
const empty=text=>node("li",{class:"empty",text});

/* Ajouter au montage (08/12/2026) : la vidéo ou l'image entre dans la médiathèque du montage, sans droit
   accordé (licence « inconnue » jusqu'à ta déclaration). Un média déjà présent n'est pas dupliqué. */
function addToMontage(path,id,label){
  const out=node("span",{class:"meta",role:"status"});
  const button=node("button",{type:"button",text:"Ajouter au montage","aria-label":"Ajouter au montage : "+label,onclick:async()=>{
    button.disabled=true;out.textContent="Ajout en cours…";
    try{const a=await call("POST","/api/studio-edit/assets/"+path,{id});
      out.textContent="Dans la médiathèque : "+a.filename+(a.license&&a.license.status==="unknown"?" (droits à déclarer)":"");
      window.dispatchEvent(new CustomEvent("studio-assets-changed"));}
    catch(e){out.textContent=e.message;}
    finally{button.disabled=false;}}});
  return [button,out];
}

let data=null;
function renderVideos(){
  const list=$("agent-videos"),filter=$("agent-video-filter").value;list.replaceChildren();
  const rows=data.videos.filter(v=>!filter||(filter==="proposed"?v.status==="proposed":filter==="published"?v.status==="published":!["proposed","published"].includes(v.status)));
  for(const v of rows){
    const actions=node("div",{class:"actions"});
    if(v.status==="proposed")actions.append(node("a",{class:"button primary",href:"/#decisions",text:"Décider"}));
    if(v.youtube_id)actions.append(node("a",{class:"button",href:"https://youtu.be/"+encodeURIComponent(v.youtube_id),target:"_blank",rel:"noopener noreferrer",text:"Voir sur YouTube"}));
    if(!["rendering","failed"].includes(v.status))actions.append(...addToMontage("agent-video",v.id,v.title||"vidéo n°"+v.id));
    list.append(node("li",{class:"review-card","data-video":String(v.id)},
      node("div",{class:"thumb "+(v.format==="short"?"f9x16":"f16x9"),text:v.duration?Math.round(v.duration)+" s":"Vidéo"}),
      node("strong",{text:v.title||"Vidéo n°"+v.id}),
      node("span",{class:"meta",text:(data.channelNames[v.channel]||v.channel)+" · "+(STATUS[v.status]||v.status)+" · "+String(v.updated_at||v.created_at||"").slice(0,10)}),
      actions));
  }
  if(!rows.length)list.append(empty(data.videos.length?"Aucune vidéo dans ce filtre.":"L’agent Vidéo n’a encore rien produit."));
}
function renderChannels(){
  const list=$("channels");list.replaceChildren();
  for(const c of data.channels){
    list.append(node("li",{class:"review-card","data-channel":c.id},
      node("strong",{text:c.name||c.id}),
      node("span",{class:"meta",text:(c.active?"Active":"Inactive")+" · "+(c.format==="short"?"vidéos courtes":"vidéos longues")+" · "+(PRIVACY[c.privacy]||c.privacy||"—")}),
      node("span",{class:"meta",text:"Voix : "+(c.voice?(c.voice_provider||"")+" · "+c.voice:"à choisir")+" · "+(c.cadence_per_week||0)+" vidéo(s) / semaine"}),
      node("div",{class:"actions"},node("button",{type:"button",text:"Régler "+(c.name||c.id),onclick:()=>{settings(c.id);$("reglages").scrollIntoView({block:"start"});}}))));
  }
  if(!data.channels.length)list.append(empty("Aucune chaîne configurée dans catalogue/chaines/."));
}
function renderMedias(){
  const list=$("agent-medias");list.replaceChildren();
  for(const m of data.medias)list.append(node("li",{class:"media-row","data-media":String(m.id)},node("strong",{text:m.title||"Image n°"+m.id}),
    node("span",{class:"meta",text:(STATUS[m.status]||m.status)+" · "+m.source+" · "+(m.width||"—")+" × "+(m.height||"—")}),m.description?node("p",{class:"hint",text:m.description}):null,
    m.status==="approved"?node("div",{class:"actions"},...addToMontage("legacy",m.id,m.title||"image n°"+m.id)):null));
  if(!data.medias.length)list.append(empty("Aucune image pour l’agent. Les captures de l’app se créent dans Réglages des voix."));
}

/* Réglages des voix et de la production automatique, par chaîne (ancien onglet « Réglages » du cockpit). */
let settingsData=null;
async function settings(channelId){
  const root=$("voice-settings");
  if(!settingsData){root.replaceChildren(node("p",{class:"hint",role:"status",text:"Chargement des réglages…"}));settingsData=await call("GET","/api/video/settings");}
  const st=settingsData,flag=v=>v?"Clé présente":"Clé absente";
  const tiles=node("dl",{class:"tiles"},...[["Montage",st.tools.ffmpeg&&st.tools.ffprobe?"Disponible":"ffmpeg / ffprobe manquant"],["ElevenLabs",flag(st.keys.elevenlabs)],
    ["OpenAI",flag(st.keys.openai)],["YouTube",flag(st.keys.youtube)],["Images utilisables",st.medias.approved||0],["Vidéos à valider",st.videos.proposed||0]]
    .map(([k,v])=>node("div",{},node("dt",{text:k}),node("dd",{text:String(v)}))));
  const captureStatus=node("p",{class:"hint",role:"status"});
  const capture=node("button",{type:"button",text:"Mettre à jour les captures de l’app",onclick:async()=>{
    if(!confirm("Créer de nouvelles captures de démonstration de l’application ?"))return;
    capture.disabled=true;captureStatus.textContent="Capture en cours…";
    try{captureStatus.textContent=(await call("POST","/api/video/captures",{})).message;}catch(e){captureStatus.textContent=e.message;}finally{capture.disabled=false;}}});
  const captures=[node("h3",{text:"Captures de démonstration"}),node("p",{class:"hint",text:"Les captures automatiques sont fictives. Tes propres images déposées dans data/medias/a-valider passent par une validation."}),capture,captureStatus];
  if(!st.channels.length){root.replaceChildren(tiles,node("p",{class:"hint",text:"Aucune chaîne configurée dans catalogue/chaines/."}),...captures);return;}
  const channel=node("select",{id:"voice-channel"},...st.channels.map(c=>node("option",{value:c.id,text:c.name||c.id})));
  channel.value=st.channels.some(c=>c.id===channelId)?channelId:st.channels[0].id;
  const body=node("div",{class:"voice-panel"});
  function build(){
    const ch=st.channels.find(c=>c.id===channel.value)||st.channels[0];
    const provider=node("select",{id:"voice-provider"},node("option",{value:"elevenlabs",text:"ElevenLabs (par défaut)"}),node("option",{value:"openai",text:"OpenAI"}));
    provider.value=ch.tts_provider==="openai"?"openai":"elevenlabs";
    const voice=node("select",{id:"voice-voice"}),info=node("p",{class:"hint",role:"status"}),audio=node("audio",{controls:true,hidden:true});
    const active=node("input",{id:"voice-active",type:"checkbox"});active.checked=!!ch.active;
    const cadence=node("input",{id:"voice-cadence",type:"number",min:"0",max:"14",step:"0.5",value:String(ch.cadence_per_week||0)});
    const message=node("p",{class:"hint",role:"status"});
    let request=0,loading=false,busy=false,sampleBusy=false,loaded=false;
    const alive=()=>body.isConnected&&channel.value===ch.id;
    const fetchVoices=node("button",{type:"button",text:"Charger les voix"});
    const listen=node("button",{type:"button",text:"Écouter un essai"});
    const save=node("button",{type:"button",class:"primary",text:"Enregistrer les réglages"});
    function sync(){listen.disabled=busy||sampleBusy||loading||!loaded||!voice.value;save.disabled=listen.disabled;provider.disabled=channel.disabled=busy||sampleBusy;
      voice.disabled=fetchVoices.disabled=busy||sampleBusy||loading;}
    function clearAudio(){audio.pause();audio.removeAttribute("src");audio.hidden=true;}
    async function listVoices(){
      const token=++request,p=provider.value;loading=true;loaded=false;clearAudio();voice.replaceChildren(node("option",{value:"",text:"Chargement…"}));info.textContent="Chargement des voix…";sync();
      try{const rows=await call("GET","/api/video/voices?provider="+encodeURIComponent(p));if(token!==request||!alive())return;
        voice.replaceChildren(node("option",{value:"",text:"Choisir une voix"}),...rows.map(v=>node("option",{value:v.id,text:(v.french?"FR · ":"")+v.name+(v.info?" — "+v.info:"")})));
        if(p===ch.tts_provider&&rows.some(v=>v.id===ch.voice))voice.value=ch.voice;
        loaded=rows.length>0;info.textContent=rows.length?rows.length+" voix disponibles":"Aucune voix disponible sur ce compte.";
      }catch(e){if(token===request&&alive()){voice.replaceChildren(node("option",{value:"",text:"Voix indisponibles"}));info.textContent=e.message;}}
      finally{if(token===request){loading=false;sync();}}
    }
    function reset(){request++;loading=false;loaded=false;clearAudio();voice.replaceChildren(node("option",{value:"",text:"Charger les voix"}));
      info.textContent=provider.value==="elevenlabs"?"Charge les voix de ton compte ElevenLabs. La clé doit autoriser Text to Speech et Voices (lecture).":"Les voix OpenAI sont listées localement.";sync();
      if(provider.value==="openai")listVoices();}
    fetchVoices.onclick=listVoices;provider.onchange=reset;voice.onchange=()=>{clearAudio();sync();};
    listen.onclick=async()=>{if(!voice.value||sampleBusy)return;if(!confirm("Générer un échantillon vocal ? Cet essai peut consommer du budget API ; un échantillon en cache est réutilisé."))return;
      sampleBusy=true;sync();message.textContent="Préparation de l’écoute…";
      try{const r=await call("POST","/api/video/sample",{channel:ch.id,provider:provider.value,voice:voice.value});if(alive()){audio.src=r.url;audio.hidden=false;message.textContent="Échantillon prêt. Lance la lecture avec le lecteur audio.";}}
      catch(e){if(alive())message.textContent=e.message;}finally{sampleBusy=false;sync();}};
    save.onclick=async()=>{if(busy||!voice.value)return;if(!cadence.checkValidity()||cadence.value===""){cadence.focus();message.textContent="Cadence invalide : de 0 à 14.";return;}
      busy=true;sync();message.textContent="Enregistrement…";
      try{const r=await call("POST","/api/video/channel/"+encodeURIComponent(ch.id),{tts_provider:provider.value,voice:voice.value,active:active.checked,cadence_per_week:Number(cadence.value)});
        Object.assign(ch,r.channel);if(alive())message.textContent="Réglages enregistrés. Redémarre le moteur s’il fonctionne dans un processus séparé.";load();}
      catch(e){if(alive())message.textContent=e.message;}finally{busy=false;sync();}};
    const field=(id,label,input)=>[node("label",{for:id,text:label}),input];
    body.replaceChildren(node("h3",{text:"Voix off"}),...field("voice-provider","Fournisseur de voix",provider),...field("voice-voice","Voix",voice),fetchVoices,info,
      node("p",{class:"hint",text:"L’offre gratuite ElevenLabs est destinée aux essais non commerciaux. Vérifie ta licence avant toute publication commerciale."}),
      node("div",{class:"actions"},listen,node("span",{class:"hint",text:"Essai soumis au budget ; cache réutilisé."})),audio,
      node("h3",{text:"Production automatique"}),node("label",{class:"inline"},active," Chaîne active (l’agent Vidéo produit pour elle)"),...field("voice-cadence","Vidéos par semaine",cadence),
      node("p",{class:"hint",text:"La visibilité YouTube et les jetons ne sont pas modifiables ici. Les publications restent à valider."}),save,message);
    reset();
  }
  channel.onchange=build;
  root.replaceChildren(tiles,node("p",{class:"hint",text:"ElevenLabs est le fournisseur par défaut ; OpenAI reste disponible sur choix explicite. État de configuration, pas un test de connexion. Aucune clé API n’est affichée."}),
    node("label",{for:"voice-channel",text:"Chaîne"}),channel,body,...captures);
  build();
}

async function load(){
  try{
    data=await call("GET","/api/studio");
    data.channelNames=Object.fromEntries(data.channels.map(c=>[c.id,c.name||c.id]));
    renderVideos();renderChannels();renderMedias();
  }catch(e){for(const id of ["agent-videos","channels","agent-medias"])$(id).replaceChildren(empty("Indisponible : "+e.message));}
}
$("agent-video-filter").onchange=()=>data&&renderVideos();
const openSettings=()=>settings().catch(e=>$("voice-settings").replaceChildren(node("p",{class:"hint",text:e.message})));
$("reglages-open").onclick=openSettings;
load();
if(location.hash==="#reglages"){openSettings();}
window.addEventListener("hashchange",()=>{if(location.hash==="#reglages"&&!settingsData)openSettings();});
})();
