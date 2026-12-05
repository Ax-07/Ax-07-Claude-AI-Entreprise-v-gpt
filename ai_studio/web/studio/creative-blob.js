/* Lecture propriétaire bornée B5, réutilisée par le moniteur B8. */
const CHUNK=128*1024,MAX_CREATIVE=4*1024*1024;
export async function fetchVerifiedBlob(body,size,mime,signal){
  if(!Number.isSafeInteger(size)||size<=0||size>MAX_CREATIVE||!["image/png","video/mp4","audio/wav"].includes(mime))throw Error("Référence hors limites");
  if(signal.aborted)throw Error("Aperçu annulé");
  const bytes=new Uint8Array(size);
  const ranged=size>CHUNK;
  for(let start=0;start<size;start+=CHUNK){
    const end=Math.min(start+CHUNK,size)-1;
    const headers={"Content-Type":"application/json","X-AI-Studio":"1"};
    if(ranged)headers.Range="bytes="+start+"-"+end;
    const r=await fetch("/api/studio-creative/"+(ranged?"preview-range":"preview"),{method:"POST",
      credentials:"same-origin",headers,cache:"no-store",body:JSON.stringify(body),signal});
    if(r.status!==(ranged?206:200)||r.headers.get("Content-Type")!==mime||
       r.headers.get("Content-Length")!==String(end-start+1)||
       (ranged&&r.headers.get("Content-Range")!=="bytes "+start+"-"+end+"/"+size))throw Error("Aperçu refusé ou incomplet");
    // Pas de lecture non bornée, même si le serveur déclare une taille différente.
    const reader=r.body.getReader();
    let pos=start;
    try{
      while(true){
        const {done,value}=await reader.read();
        if(done)break;
        if(pos+value.length>end+1)throw Error("Plage excédentaire");
        bytes.set(value,pos);pos+=value.length;
      }
    }finally{await reader.cancel();reader.releaseLock();}
    if(pos!==end+1||signal.aborted)throw Error("Plage incomplète ou annulée");
  }
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),x=>x.toString(16).padStart(2,"0")).join("");
  if(hash!==body.sha256||signal.aborted)throw Error("Empreinte d'aperçu divergente ou annulée");
  return new Blob([bytes],{type:mime});
}
