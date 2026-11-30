"""Local demonstration and support projection, never a support transport.

Only fixed enums/booleans are emitted. No logs, environment, paths, tokens,
licence IDs, databases, user content, arbitrary strings or external service.
"""
LICENCE_STATES = frozenset({"missing", "invalid", "unavailable", "not_yet_valid",
                            "expired", "revoked", "clock_untrusted", "active_fixture"})


def support_report(lifecycle, setup, licence):
    def safe_state(value, allowed):
        state = value.get("state") if type(value) is dict else None
        return state if isinstance(state, str) and state in allowed else "unavailable"

    return {
        "version": 1,
        "kind": "development-local-support",
        "mode": "development-read-only",
        "lifecycle": safe_state(lifecycle, {"running", "stopping"}),
        "recovered": lifecycle.get("recovered") is True if type(lifecycle) is dict else False,
        "setup": ("confirmed" if setup["completed"] else "pending")
                 if type(setup) is dict and type(setup.get("completed")) is bool else "unavailable",
        "licence": safe_state(licence, LICENCE_STATES),
        "external_operations_enabled": False,
        "authorizations_granted": False,
        "commercial_activation": False,
        "transmission_enabled": False,
        "contains_business_data": False,
    }


SUPPORT_PAGE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Command HQ — Démonstration et assistance locale</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#111827;color:#f8fafc;font:16px system-ui,sans-serif}
main{max-width:740px;margin:4vh auto;padding:20px}section{border:1px solid #475569;background:#1f2937;border-radius:12px;padding:20px;margin-bottom:16px}
h1{font-size:clamp(23px,5vw,30px)}h2{font-size:20px}p,li{line-height:1.55}.muted{color:#cbd5e1}
a,button{display:inline-block;font:inherit;color:#f8fafc;border:1px solid #94a3b8;border-radius:8px;padding:10px 12px;margin:4px 0;cursor:pointer;background:#1f2937}
button{background:#e2e8f0;color:#111827}button:disabled{opacity:.5}
a:focus-visible,button:focus-visible{outline:3px solid #a5b4fc;outline-offset:3px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;border:1px solid #64748b;border-radius:8px;padding:12px;font-size:13px}
[hidden]{display:none!important}
</style></head><body><main>
<p class="muted">DÉVELOPPEMENT · DONNÉES FICTIVES · AUCUN SERVICE PAYANT</p>
<h1>Démonstration et assistance locale</h1>
<section><h2>Parcours de découverte</h2><ol>
<li>Vérifiez le profil de démonstration et les limites de fonctionnement. <a href="/setup">Assistant de configuration</a></li>
<li>Consultez les objectifs, missions et agents fictifs. <a href="/">Tableau de bord</a></li>
<li>Exportez les projections du tableau de bord, même sans licence active. <a href="/api/distribution/export" download="commandhq-export-developpement.json">Exporter le tableau de bord</a></li>
</ol><p>Le parcours n'exécute aucune mission, ne démarre aucun fournisseur et n'active aucun module. Ne saisissez pas de données réelles dans cette démonstration.</p></section>
<section><h2>Résoudre un problème</h2><details><summary>Session indisponible</summary><p>Rouvrez le lanceur depuis son raccourci. Ne partagez pas le lien de connexion ni son fragment.</p></details>
<details><summary>Configuration ou licence indisponible</summary><p>Consultez leur état dans le lanceur. Ne supprimez ni ne remplacez un fichier inconnu. L'export reste indépendant de la licence.</p></details>
<details><summary>Simulation de mise à jour interrompue</summary><p>Utilisez uniquement le journal fictif dédié. Inspectez son état et son empreinte avant toute récupération. Un journal partiel est conservé et refusé. Ne restaurez pas de données réelles et n'installez rien.</p></details></section>
<section><h2>Rapport d'assistance minimal</h2><p>Prévisualisez un rapport local limité aux états du lanceur, de la configuration et de la licence fictive. Il ne contient pas les journaux bruts, les chemins, les identifiants de licence, les secrets ni les données métier. Aucun envoi automatique. Le téléchargement est facultatif et actualise les états.</p>
<button id="support-preview">Prévisualiser le rapport</button>
<p id="support-status" role="status" aria-live="polite" data-state="idle">Aucun rapport demandé.</p>
<pre id="support-report" hidden></pre>
<a id="support-download" href="/api/distribution/support" download="commandhq-assistance-developpement.json" hidden>Télécharger le rapport local</a></section>
<a href="/desktop" id="support-return">Retour au lanceur</a></main>
<script>
const preview=document.querySelector('#support-preview'), status=document.querySelector('#support-status'), report=document.querySelector('#support-report'), download=document.querySelector('#support-download');
preview.addEventListener('click',async()=>{
 preview.disabled=true;report.hidden=true;download.hidden=true;report.textContent='';
 status.dataset.state='checking';status.textContent='Vérification locale…';
 try{
  const response=await fetch('/api/distribution/support',{cache:'no-store'});
  if(!response.ok)throw Error('refused');
  const data=await response.json();
  if(data.kind!=='development-local-support'||data.version!==1||data.transmission_enabled!==false||data.authorizations_granted!==false||data.contains_business_data!==false)throw Error('policy');
  report.textContent=JSON.stringify(data,null,2);report.hidden=false;download.hidden=false;
  status.dataset.state='ready';status.textContent='Rapport local prêt. Aucun envoi effectué.';
 }catch(_){status.dataset.state='unavailable';status.textContent='Rapport indisponible. Rouvrez le lanceur si nécessaire.';}
 finally{preview.disabled=false;}
});
</script></body></html>""".encode("utf-8")
