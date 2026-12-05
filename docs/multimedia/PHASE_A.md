# Phase A — référentiel approuvé (30 novembre 2026)

Base approuvée : fa5af3acaec2b3f052a983c94bb463eaa9db0a3b (refonte-ux-ui-v2).
Workflow 46285646408 revérifié : 7/7 jobs réussis, Windows/Linux Python 3.10, 3.11, 3.13 et Chromium.
Branches observées avant création : main 6feec25, ComfyUI 671a4a7, socle f59b278, studio fa75031.
Aucune fusion des branches parallèles. PR cloud brouillon vers V2.

Réutilisation ciblée : tts.py (ElevenLabs/OpenAI existants), llm.py (BudgetGuard),
net.py (contrôles réseau), approvals.py/auth.py (autorisations), medias.py (captures historiques).
Contrats de coordination : docs/socle/CONTRATS.md (R03/R04/R05, opérations incertaines,
micro-USD, possession des réservations), docs/studio/API.md et ARCHITECTURE.md
(stockage SHA-256, import contrôlé, révisions et licences). Ne pas copier ces moteurs.

Runway prioritaire vidéo, ElevenLabs audio, OpenAI agents/images. Les modèles Runway
sont uniquement des entrées désactivées en phase B. Sources officielles à revalider en C :
- https://docs.dev.runwayml.com/guides/models/
- https://docs.dev.runwayml.com/guides/pricing/
- https://docs.dev.runwayml.com/
- https://elevenlabs.io/docs/
- https://elevenlabs.io/pricing/api
- https://developers.openai.com/api/docs/
- https://developers.openai.com/api/docs/deprecations

Les tarifs évoqués dans le diagnostic ne constituent pas une grille opérationnelle ;
aucun tarif payant n'est activé, ni crédit acheté. Vérifier capacités par endpoint,
durées, facturation échec/annulation, droits commerciaux, localisation, quotas,
expiration des résultats, conditions de données et restrictions de compte avant C/E/J.
Ne pas confondre crédits web et API. Aucun modèle téléchargé.

Ordre : B fondations hors ligne ; C Runway simulé ; D interface ; E finance commune ;
F images ; G audio ; H import studio ; I agents ; J essais réels autorisés séparément.
La phase E est une barrière stricte ; aucun appel payant tant que E et autorisation
explicite ne sont pas validés. Mode BYOK à étudier avant commercialisation.
