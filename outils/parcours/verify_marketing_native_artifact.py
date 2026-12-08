"""Standalone read-only verifier for exported disposable G fixtures, no services imported.
Not an authorization, bundle restore, or substitute for native P2 full-store validation.
"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

def require(condition,message):
    if not condition: raise ValueError(message)

def sha(raw): return hashlib.sha256(raw).hexdigest()

def canonical(value,ascii=True):
    return json.dumps(value,ensure_ascii=ascii,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def digest(doc):
    return sha(canonical({k:v for k,v in doc.items() if k!="digest"}))

def verify(root):
    root=Path(root)
    def read(name):
        p=root/name
        require(p.is_file() and not p.is_symlink(),"Missing ordinary artifact file: "+name)
        return p.read_bytes()
    def load(name): return json.loads(read(name))
    m=load("manifest.json")
    names={p.name for p in root.iterdir()}
    require(m["schema_version"]==2 and names==set(m["files"])|{"manifest.json"},"Artifact inventory differs")
    for n,meta in m["files"].items():
        require(Path(n).name==n and n not in (".",".."),"Invalid file name")
        data=read(n)
        require(meta=={"size":len(data),"sha256":sha(data)},"File differs: "+n)
    p2=load("p2-manifest.json")
    require(sha(read("p2-manifest.json"))==m["bundle_digest"],"P2 manifest digest differs")
    require(set(p2["stores"])=={"studio-arrangement","multimedia","automation.db"},"Native stores differ")
    paths=load("media-source-paths.json")
    for n,rel in paths.items():
        require(p2["files"].get(rel)==sha(read(n)),"Media not in P2 manifest: "+n)
    old=load("marketing-native-evidence.json")
    linked=load("marketing-native-linked-evidence.json")
    hand=load("editorial-handoff.json")
    require(digest(hand)==hand["digest"] and hand["channel"]=="email","Editorial digest differs")
    require(old["editorial_digest"]==linked["editorial_digest"]==hand["digest"],"Editorial association differs")
    require(old["digest"]==m["evidence_digest"] and linked["digest"]==m["linked_evidence_digest"],"Mail evidence manifest differs")
    proofs=[old,linked]
    for channel,name,hname,expected in (
        ("video","marketing-native-media-evidence.json","media-editorial-handoff.json",m["media_evidence_digest"]),
        ("web","marketing-native-web-evidence.json","web-editorial-handoff.json",m["channel_evidence_digests"]["web"]),
        ("social","marketing-native-social-evidence.json","social-editorial-handoff.json",m["channel_evidence_digests"]["social"])):
        proof=load(name);h=load(hname)
        require(digest(h)==h["digest"]==proof["editorial_digest"] and h["channel"]==proof["channel"]==channel,"Media editorial association differs")
        require(proof["digest"]==expected and proof["automation"] is None and proof["editorial_link_proven"] is False,"Media evidence differs")
        require(h["authorization"] is False and h["external_effect"] is False,"Media handoff grants authority")
        proofs.append(proof)
    for proof in proofs:
        require(digest(proof)==proof["digest"] and proof["bundle_digest"]==m["bundle_digest"],"Evidence digest differs")
        require(all(proof[k] is False for k in ("authorization","external_effect","campaign_execution_proven")),"Evidence grants authority")
        require(proof["studio"]==linked["studio"] and proof["cloud"]==linked["cloud"],"Fixture media differs")
    require(m["authorization"] is False and m["external_effect"] is False and hand["authorization"] is False and hand["external_effect"] is False,"Manifest or handoff grants authority")
    studio=linked["studio"]; pre=load("studio-export-preimage.json")
    require(all(pre[k]==studio[k] for k in ("id","project_id","revision")) and pre["status"]=="succeeded","Studio identity differs")
    require(pre["result"]["sha256"]==studio["sha256"]==sha(read("studio-fixture.mp4")) and pre["result"]["size"]==studio["size_bytes"]==len(read("studio-fixture.mp4")),"Studio bytes differ")
    require(paths["studio-fixture.mp4"]=="studio-arrangement/exports/"+studio["id"]+"/result.mp4","Studio path differs")
    prov=load("studio-provenance.json")
    require(len(prov)==len(studio["license_evidence"]),"Studio provenance count differs")
    for evidence,record in zip(studio["license_evidence"],prov):
        require(sha(canonical(record))==evidence["provenance_digest"] and record["versions"][-1]["version"]==evidence["version_in_bundle"],"Studio provenance differs")
        require(pre["plan"]["license_versions"][evidence["asset_id"]]==evidence["version_at_render"],"Studio license version differs")
    require(studio["rights_granted"] is False,"Studio rights inferred")
    cloud_pre=load("cloud-native-preimages.json")
    require(len(cloud_pre)==len(linked["cloud"]),"Cloud count differs")
    probes=[("studio-fixture.mp4",None)]
    for i,(ref,p) in enumerate(zip(linked["cloud"],cloud_pre)):
        name="cloud-fixture-"+str(i)+".mp4"
        require(p["id"]==ref["id"] and p["revision"]==ref["revision"] and sha(canonical(p["request"]))==p["request_sha256"]==ref["request_sha256"],"Cloud request differs")
        require(p["attempt"]["state"]=="verified" and all(p["attempt"][k]==ref[k] for k in ("attempt","token","sha256","size_bytes","width","height","duration_ms")),"Cloud attempt differs")
        require(paths[name]=="multimedia/jobs.sqlite3.media/"+ref["token"]+"/result.mp4","Cloud path differs")
        require(ref["mime"]=="video/mp4" and ref["simulated"] is True and ref["rights_granted"] is False,"Cloud fixture rights differ")
        require(sha(read(name))==ref["sha256"] and len(read(name))==ref["size_bytes"],"Cloud bytes differ")
        probes.append((name,ref))
    require(set(paths)=={n for n,_ in probes},"Media path coverage differs")
    for proof,filename,is_linked in ((old,"automation-unlinked-preimages.json",False),(linked,"automation-native-preimages.json",True)):
        a=load(filename);c=a["connector"];s=a["source"];cr=c["result"];sr=s["result"];ev=proof["automation"]
        for pair in (c,s):
            require(sha(canonical([pair["request"],pair["result"]],False))==pair["digest"],"Automation receipt preimage differs")
            require(pair["result"]["authorization"] is False and pair["result"]["external_effect"] is False and pair["result"]["real_cost_microusd"]==0,"Automation effects differ")
        require(c["digest"]==ev["receipt_digest"] and s["digest"]==cr["source_digest"]==ev["source_digest"],"Automation receipt chain differs")
        require(cr["source_id"]==sr["id"]==ev["source_id"] and cr["id"]==ev["id"],"Automation receipt identity differs")
        require(sha(canonical(a["workflow"],False))==a["workflow_digest"]==sr["workflow_digest"] and sha(canonical(a["output"],False))==sr["output_digest"],"Automation workflow/output differs")
        require(cr["connector"]=="fixture.mail" and sr["action"]=="commerce.dossier" and cr["reference"]["contact_permitted"] is False and a["workflow"]["enabled"] is False,"Automation permission differs")
        node=next(x for x in a["workflow"]["nodes"] if x["id"]==sr["node_id"])
        anchor="marketing-editorial-sha256:"+hand["digest"]
        require(node["type"]=="agent.task" and node["config"]["agent_id"]=="marketing","Automation role differs")
        if is_linked:
            e=ev["editorial_anchor"]
            require(proof["editorial_link_proven"] is True and node["config"]["instruction"]==anchor and e["editorial_digest"]==hand["digest"],"Editorial anchor differs")
            require(e["workflow_digest"]==a["workflow_digest"] and e["output_digest"]==sr["output_digest"],"Anchor proof differs")
        else:
            require(node["config"]["instruction"]!=anchor and "editorial_anchor" not in ev,"Unlinked receipt masquerades as linked")
    ffprobe=shutil.which("ffprobe")
    require(ffprobe is not None,"Real FFprobe required")
    for name,ref in probes:
        info=json.loads(subprocess.check_output([ffprobe,"-v","error","-show_streams","-show_format","-of","json",str(root/name)],timeout=30))
        video=next(s for s in info["streams"] if s["codec_type"]=="video")
        duration=float(info["format"]["duration"])
        require(duration>0,"Media duration invalid")
        if ref:
            require(video["width"]==ref["width"] and video["height"]==ref["height"] and abs(duration*1000-ref["duration_ms"])<=100,"Cloud FFprobe metadata differs")
        else:
            require(any(s["codec_type"]=="audio" for s in info["streams"]),"Studio audio missing")
        print(name,video["width"],video["height"],duration,sha(read(name)))
    print("G4 artifact verified: files, P2 manifest, five evidence documents, four editorial channels, two Automation receipt preimages, media bytes and FFprobe.")

if __name__=="__main__":
    if len(sys.argv)!=2: raise SystemExit("Usage: python -m outils.parcours.verify_marketing_native_artifact DIRECTORY")
    verify(sys.argv[1])
