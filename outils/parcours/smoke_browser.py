"""Test UX de Command HQ dans Chromium, uniquement avec une base fictive.

Lancer depuis la racine : python -m outils.parcours.smoke_browser
Dépendance de test uniquement : pip install playwright && python -m playwright install chromium
"""
from __future__ import annotations

import re
import os
import json
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from ai_studio.auth import login_url
from ai_studio.config import load_config
from ai_studio.db import DB, iso
from ai_studio.server import make_server


def measure_responsive(page, base, out):
    """P3 : mêmes parcours fonctionnels aux trois largeurs, timings descriptifs."""
    report=[]
    for width in (375,768,1440):
        page.set_viewport_size({"width":width,"height":900})
        page.goto(base+"/#home",wait_until="domcontentloaded")
        start=time.perf_counter()
        page.reload(wait_until="domcontentloaded")
        expect(page.locator("#urgenttext")).to_contain_text("à décider",timeout=20000)
        expect(page.locator("#map svg")).to_be_visible(timeout=20000)
        expect(page.locator("#kpis .kpi")).to_have_count(6)
        row={"width":width,"home_ready_ms":round((time.perf_counter()-start)*1000,3),"routes":{}}
        row["navigation_ms"]=page.evaluate("""() => {
            const n=performance.getEntriesByType('navigation')[0];
            return {dom_content_loaded:n.domContentLoadedEventEnd,
                    response_end:n.responseEnd,transfer_size:n.transferSize};
        }""")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"Vue d'ensemble {width} px"
        for key,title,ready in (
            ("objectives","Objectifs",'#workbody textarea[aria-label="Nouvel objectif"]'),
            ("missions","Missions — avancement et vérification","#workbody table"),
            ("agents","Équipe IA","#workbody .teamcard"),
            ("decisions","Centre de décisions",'#workbody select[aria-label="Type de décision"]'),
        ):
            nav=page.locator(f'[data-page="{key}"]')
            if width<=1020:
                page.locator("#navtoggle").click()
                expect(nav).to_be_visible()
            start=time.perf_counter()
            nav.click()
            expect(page.locator("#worktitle")).to_have_text(title,timeout=20000)
            expect(page.locator(ready).first).to_be_visible(timeout=20000)
            row["routes"][key]=round((time.perf_counter()-start)*1000,3)
            expect(nav).to_have_attribute("aria-current","page")
            if width<=1020:
                expect(page.locator("#navtoggle")).to_have_attribute("aria-expanded","false")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"{key} {width} px"
            expect(page.locator('#workbody [role="alert"]')).to_have_count(0)
            if key=="missions":
                region=page.get_by_role("region",name="Tableau des missions")
                expect(region).to_be_visible()
                assert region.locator("th").evaluate_all("(hs) => hs.every(h => getComputedStyle(h).whiteSpace==='nowrap' && h.clientHeight<45)")
                if width<=768:
                    assert region.evaluate("r=>r.scrollWidth>r.clientWidth")
                    region.focus()
                    expect(region).to_be_focused()
                    region.evaluate("r=>r.scrollLeft=r.scrollWidth")
                    assert region.evaluate("r=>r.scrollLeft>0 && r.scrollLeft+r.clientWidth>=r.scrollWidth-1")
                    region.evaluate("r=>r.scrollLeft=0")
            page.screenshot(path=str(out/f"p3-{key}-{width}.png"),animations="disabled")
        report.append(row)
    (out/"p3-ux-performance.json").write_text(json.dumps({"viewports":report},indent=2),encoding="utf-8")
    print("P3 responsive:",json.dumps(report,ensure_ascii=True))

def exercise_chat_navigation(page, cfg, base):
    """Un vrai POST natif lent : ne jamais changer de fil pendant la réponse."""
    from unittest.mock import patch
    from ai_studio import chat
    entered, release = threading.Event(), threading.Event()

    class Scripted:
        def complete(self, model, system, messages, tools=None, max_tokens=2000):
            entered.set()
            if not release.wait(15):
                raise AssertionError("Réponse de recette non libérée")
            return {"content": [{"type": "text", "text": "Réponse fictive conservée"}],
                    "stop_reason": "end_turn", "usage": {"input_tokens": 40, "output_tokens": 20}}

    page.goto(base + "/#home")
    with patch.object(chat, "LLM_FACTORY", lambda cfg: Scripted()):
        try:
            page.locator("#globalchat").click()
            expect(page.locator("#chatnew")).to_be_enabled()
            page.locator("#chatnew").click()
            page.locator("#chatin").fill("Sujet fictif A")
            page.locator("#chatsend").click()
            expect(page.locator("#chatnew")).to_be_disabled()
            expect(page.locator("#chathist")).to_be_disabled()
            expect(page.locator("#chatin")).to_be_disabled()
            assert entered.wait(5)
            page.locator("#chatclose").click()
            page.locator("#globalchat").click()
            expect(page.locator("#chatlog")).to_contain_text("Le PDG réfléchit")
            release.set()
            expect(page.locator("#chatlog")).to_contain_text("Réponse fictive conservée")
            expect(page.locator("#chattitle")).to_have_text("Sujet fictif A")
            expect(page.locator("#chatnew")).to_be_enabled()
            page.locator("#chatnew").click()
            expect(page.locator("#chattitle")).to_have_text("Nouvelle discussion")
            expect(page.locator("#chatlog")).not_to_contain_text("Sujet fictif A")
            page.locator("#chathist").click()
            page.locator("#chatlog button").filter(has_text="Sujet fictif A").click()
            expect(page.locator("#chatlog")).to_contain_text("Réponse fictive conservée")
            page.locator("#chatclose").click()
        finally:
            release.set()
    print("COMMANDHQ NATIVE CHAT THREAD NAVIGATION OK")


def main():
    # Le serveur ne lance pas le moteur et aucun secret externe n'est fourni.
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "STRIPE_SECRET_KEY", "BRAVE_API_KEY", "ELEVENLABS_API_KEY", "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        os.environ.pop(k, None)
    with tempfile.TemporaryDirectory() as tmp:
        catalogue = Path(tmp) / "catalogue" / "chaines"
        catalogue.mkdir(parents=True)
        (catalogue / "demo-fr.json").write_text(json.dumps({"name": "Chaîne fictive", "language": "fr", "format": "short", "tts_provider": "openai", "voice": "marin", "active": False, "cadence_per_week": 2, "privacy": "private"}), encoding="utf-8")
        cfg = load_config(Path(tmp))
        db = DB(cfg.db_path)
        db.kv_set("last_cycle_at", iso())
        tid = db.add_task("Diagnostic fictif", "data")
        db.set_task(tid, status="blocked")
        db.add_approval("pdg", None, "decision", {"question": "Lancer le projet fictif ?"}, "Test navigateur")
        db.add_objective("Objectif fictif")
        (cfg.workspace / "rapport-demo.txt").write_text("Données fictives uniquement.", encoding="utf-8")
        db.conn.close()
        server = make_server(cfg, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        out = Path("artifacts/ux-smoke")
        out.mkdir(parents=True, exist_ok=True)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
                errors = []
                page.on("pageerror", lambda err: errors.append(str(err)))
                # Aucune ressource ni requête réseau externe (y compris les polices).
                external = []
                def local_only(route):
                    if route.request.url.startswith(base + "/"):
                        route.continue_()
                    else:
                        external.append(True)
                        route.abort()
                page.route("**/*", local_only)
                response = page.goto(login_url(cfg, base), wait_until="domcontentloaded")
                csp = response.headers["content-security-policy"]
                script = next(x for x in csp.split(";") if x.strip().startswith("script-src "))
                assert "'sha256-" in script and "'unsafe-inline'" not in script and "'unsafe-eval'" not in script
                assert "https:" not in csp
                # Le navigateur doit refuser le script arbitraire ajouté au DOM.
                page.evaluate("""() => {
                    const el = document.createElement('script');
                    el.textContent = 'window.__commandhq_csp_probe = true';
                    document.head.appendChild(el);
                }""")
                assert not page.evaluate("() => Boolean(window.__commandhq_csp_probe)")
                expect(page.locator("#urgenttext")).to_contain_text("1 à décider", timeout=20000)
                expect(page.locator("#map svg")).to_be_visible(timeout=20000)
                page.locator("#mapmode").select_option("supervision")
                expect(page.locator("#mapsummary")).to_contain_text("tâches bloquées")
                expect(page.locator("#labels button").first).to_be_visible()
                assert page.locator("#kpis .kpi").count() == 6
                widths = page.locator("#kpis .kpi").evaluate_all("(cards) => cards.map(c => c.getBoundingClientRect().width)")
                assert max(widths) - min(widths) < 2, f"Tuiles irrégulières : {widths}"
                page.screenshot(path=str(out / "cockpit-1440.png"), animations="disabled")
                page.locator('[data-page="agents"]').click()
                expect(page.locator("#worktitle")).to_have_text("Équipe IA")
                page.get_by_role("textbox", name="Rechercher un agent").fill("Direction")
                expect(page.locator(".teamcard").first).to_be_visible()
                page.get_by_label("Mode d’affichage").select_option("table")
                expect(page.locator("#workbody table")).to_be_visible()
                page.locator("#workbody table button").first.click()
                expect(page.locator("#workbody")).to_contain_text("Outils autorisés")
                page.locator("#workback").click()
                expect(page.locator("#worktitle")).to_have_text("Équipe IA")
                page.locator('[data-page="decisions"]').click()
                expect(page.locator("#worktitle")).to_have_text("Centre de décisions")
                page.get_by_role("button", name="Examiner et décider").first.click()
                page.get_by_role("textbox", name="Note", exact=True).fill("Oui, test fictif.")
                page.get_by_role("button", name="Répondre", exact=True).click()
                expect(page.locator("#worktitle")).to_have_text("Centre de décisions")
                expect(page.locator("#workbody")).to_contain_text("0 à décider")
                page.locator('[data-page="files"]').click()
                expect(page.locator("#workbody")).to_contain_text("rapport-demo.txt")
                with page.expect_download() as download:
                    page.get_by_role("link", name="Télécharger", exact=True).first.click()
                assert download.value.suggested_filename == "rapport-demo.txt"
                # Menu par métier (06/12/2026) : six groupes repliables, choix mémorisé, page ouverte toujours visible.
                groups = page.locator("[data-navgroup]")
                expect(groups).to_have_count(6)
                assert groups.all_inner_texts()[0].startswith("PILOTAGE")
                ventes = page.locator('[data-navgroup="VENTES"]')
                ventes.click()
                expect(ventes).to_have_attribute("aria-expanded", "false")
                expect(page.locator('[data-page="crm"]')).to_be_hidden()
                page.reload()
                expect(page.locator('[data-navgroup="VENTES"]')).to_have_attribute("aria-expanded", "false")
                # Ouverture d'une page d'un groupe replié (comme un lien #crm ou l'historique) : sans rechargement,
                # pour ne pas rejouer le lien d'accès ni courir après un chargement de page (échec intermittent du 07/12).
                page.evaluate("navigate('crm')")
                expect(page.locator("#worktitle")).to_have_text("Contacts (CRM)", timeout=20000)
                expect(page.locator('[data-page="crm"]')).to_be_visible(timeout=20000)
                expect(page.locator('[data-navgroup="VENTES"]')).to_have_attribute("aria-expanded", "true")
                expect(page.locator('[data-navcount="support"]')).to_have_count(1)
                expect(page.locator('[data-navcount="inbox"]')).to_have_count(1)
                for key, title in (("sales", "Commandes Stripe"),
                                   ("maintenance", "Maintenance"), ("settings", "Paramètres"),
                                   ("objectives", "Objectifs")):
                    page.locator(f'[data-page="{key}"]').click()
                    expect(page.locator("#worktitle")).to_have_text(title, timeout=20000)
                    expect(page.locator("#workbody")).not_to_contain_text("Chargement…")
                # Studio vidéo : une seule page, ouverte directement par le menu ; retour au cockpit par le navigateur.
                page.locator('[data-page="studio"]').click()
                expect(page).to_have_url(re.compile(r"/studio/index\.html$"), timeout=20000)
                expect(page.locator("#sec-channels")).to_be_visible()
                expect(page.get_by_role("link", name="← Command HQ")).to_have_attribute("href", "/")
                page.go_back()
                expect(page.locator("#worktitle")).to_have_text("Objectifs", timeout=20000)
                # IA locales retiré (05/12/2026) : ni menu, ni route.
                expect(page.locator('[data-page="local-ai"]')).to_have_count(0)
                # Profil légal modifiable depuis Paramètres (05/12/2026).
                page.locator('[data-page="settings"]').click()
                expect(page.locator("#workbody")).to_contain_text("Entreprise et mentions légales")
                expect(page.get_by_label("État du profil légal")).to_contain_text("À compléter")
                page.get_by_label("Nom et prénom (suivis de « EI » sur les documents)").fill("Jean Dupont")
                page.get_by_label("SIREN ou SIRET").fill("123 456 789 00012")
                page.get_by_label("Adresse", exact=True).fill("1 rue de Paris, 75001 Paris")
                page.get_by_label("Email de contact").fill("contact@exemple.fr")
                page.get_by_label("Type de clientèle").select_option("pro")
                page.get_by_role("button", name="Enregistrer le profil légal").click()
                expect(page.get_by_label("État du profil légal")).to_contain_text("Profil complet")
                # Catalogue et devis réels (05/12/2026) : mode réel, profil complet donc aucune alerte.
                page.locator('[data-page="commercial"]').click()
                expect(page.locator("#workbody")).to_contain_text("Catalogue et devis réels", timeout=20000)
                expect(page.locator("#workbody")).not_to_contain_text("Profil légal incomplet")
                expect(page.get_by_label("Nouveau devis type de client")).to_be_visible()
                # Facture réelle depuis un devis accepté (préparé côté serveur), puis émission et règlement par l'écran.
                from datetime import date as _date, timedelta as _td
                from ai_studio.business.crm import CRM as _CRM
                from ai_studio.business.owner_commercial import action as _commercial
                db = DB(cfg.db_path)
                try:
                    crm = _CRM(db)
                    org = crm.organization("ACME SAS", {"professional_address": "5 avenue Test, 69000 Lyon"})
                    cid = crm.contact("achat@acme.example", "Marie Martin", organization_id=org, source="owner")
                    act = lambda **body: _commercial(cfg, db, body)
                    offer = act(action="commercial_offer", reference="SITE", fields={"name": "Site vitrine", "kind": "service",
                                "description": "Site 5 pages", "price_cents": 120000, "tax_bps": 0, "agent": "developpement", "delay_hours": 72})
                    offer = act(action="commercial_offer_decide", id=offer["offer_id"], revision=offer["revision"],
                                digest=offer["pending_version"]["digest"], decision="approve", confirm=True)
                    quote = act(action="commercial_quote", contact_id=cid, contact_revision=crm._snapshot(cid)["revision"],
                                fields={"client_type": "pro", "lines": [{"offer_id": offer["offer_id"], "version_id": offer["current_version"]["id"],
                                "quantity": 1, "discount_bps": 0}], "valid_until": (_date.today() + _td(days=30)).isoformat(),
                                "terms": "Acompte de 30 %.", "delivery": "3 semaines", "fee_cents": 0, "fee_tax_bps": 0})
                    for decision in ("submit", "validate", "accept"):
                        quote = act(action="commercial_quote_decide", id=quote["id"], revision=quote["revision"],
                                    digest=quote["version"]["digest"], decision=decision, confirm=True)
                finally:
                    db.conn.close()
                page.locator('[data-page="settings"]').click()
                page.locator('[data-page="commercial"]').click()
                # Acompte de 30 % en brouillon depuis l'écran, puis annulé (le parcours continue sans acompte).
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name=f"Créer une facture d’acompte du devis {quote['id']}").click()
                deposit_card = page.locator("[data-invoice-kind=deposit][data-invoice-state=draft]")
                expect(deposit_card).to_contain_text("Brouillon d’acompte")
                expect(deposit_card).to_contain_text("Acompte de 30 % sur le devis")
                page.once("dialog", lambda dialog: dialog.accept())
                deposit_card.get_by_role("button", name=re.compile("^Annuler le brouillon")).click()
                expect(page.locator("[data-invoice-kind=deposit][data-invoice-state=cancelled]")).to_have_count(1)
                page.get_by_role("button", name=f"Créer la facture du devis {quote['id']}").click()
                expect(page.locator("[data-invoice-state=draft]")).to_contain_text("Brouillon de facture")
                page.once("dialog", lambda dialog: dialog.accept())
                page.locator("[data-invoice-state=draft]").get_by_role("button", name=re.compile("^Émettre la facture")).click()
                expect(page.locator("[data-invoice-state=issued]")).to_contain_text("FAC-000001")
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="Enregistrer le règlement FAC-000001").click()
                expect(page.locator("[data-invoice-state=issued]")).to_contain_text("réglée le")
                # Avoir partiel sur la facture réglée, puis remboursement enregistré.
                page.get_by_label("Montant de l’avoir en euros, facture", exact=False).fill("200")
                page.get_by_label("Motif de l’avoir, facture", exact=False).fill("Remise commerciale accordée après livraison")
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="Émettre un avoir sur FAC-000001").click()
                expect(page.locator('[data-credit="AV-000001"]')).to_contain_text("Remise commerciale")
                expect(page.locator("[data-invoice-state=issued]")).to_contain_text("reste dû")
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="Enregistrer le remboursement AV-000001").click()
                expect(page.locator('[data-credit="AV-000001"]')).to_contain_text("remboursé le")
                # Envoi au client : demande créée dans le centre de décisions, rien ne part sans validation.
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="Envoyer FAC-000001 au client").click()
                # Le PDF est généré par le navigateur local avant la mise au coffre : démarrage à froid lent en CI
                # (plus de 30 s observé) ; même délai maximal que le générateur (pdf.html_to_pdf, 120 s).
                try:
                    expect(page.locator("[data-invoice-state=issued] [data-send-state=pending]")).to_contain_text(
                        "en attente de ta validation", timeout=120000)
                except AssertionError:
                    print("Messages de la page :", page.locator("[role=status],[role=alert],.toast").all_inner_texts())
                    raise
                expect(page.get_by_role("button", name="Envoyer FAC-000001 au client")).to_have_count(0)
                db = DB(cfg.db_path)
                try:
                    row = db.one("SELECT action,status,payload FROM approvals WHERE json_extract(payload,'$.business_document')='FAC-000001'")
                    assert (row["action"], row["status"]) == ("send_email", "pending"), dict(row)
                    assert json.loads(row["payload"])["attachment"] == "FAC-000001.pdf"
                finally:
                    db.conn.close()
                # Pipeline réel (lot 4) : opportunité créée depuis l'écran sur le vrai contact ; jamais gagnée à la main.
                page.locator('[data-page="pipeline"]').click()
                expect(page.locator("#workbody")).to_contain_text("Pipeline réel.", timeout=20000)
                expect(page.locator("#workbody")).not_to_contain_text("fictif")
                page.get_by_label("Email contact opportunité").fill("achat@acme.example")
                page.get_by_label("Nouvelle opportunité titre").fill("Refonte ACME")
                page.get_by_role("button", name="Créer opportunité").click()
                card = page.locator("[data-pipeline-opportunity]")
                expect(card).to_contain_text("Refonte ACME")
                expect(card.locator("[data-pipeline-quotes]")).to_contain_text("Aucun devis")
                expect(card.get_by_label(re.compile("^Destination opportunité")).locator("option", has_text="Vente conclue")).to_have_count(0)
                # Support réel (lot 5) : un ticket ouvert depuis un email reçu, fermé sans réponse depuis l'écran.
                db = DB(cfg.db_path)
                try:
                    from ai_studio.support_tickets import attach as _attach
                    iid = db.run("INSERT INTO inbox(uid,message_id,from_addr,from_name,subject,received_at,body,status,recorded_at) "
                                 "VALUES (99,'<smoke@x>','achat@acme.example','Marie Martin','Question sur le site',"
                                 "'2026-12-06T10:00:00+00:00','Bonjour, une question.','queued','2026-12-06T10:00:00+00:00')")
                    _attach(db, db.one("SELECT * FROM inbox WHERE id=?", (iid,)))
                finally:
                    db.conn.close()
                page.locator('[data-page="support"]').click()
                expect(page.locator("#workbody")).to_contain_text("Support réel.", timeout=20000)
                ticket = page.locator("[data-support-ticket][data-ticket-state=open]")
                expect(ticket).to_contain_text("Question sur le site")
                expect(ticket).to_contain_text("contact CRM : Marie Martin")
                page.once("dialog", lambda dialog: dialog.accept("Question réglée par téléphone"))
                ticket.get_by_role("button", name=re.compile("^Fermer sans réponse")).click()
                expect(page.locator("#workbody")).to_contain_text("Aucun ticket ouvert.")
                # Marketing réel (lot 6) : campagne créée et préparée depuis l'écran ; le contact opposé est écarté.
                db = DB(cfg.db_path)
                try:
                    from datetime import date as _d, timedelta as _t
                    from ai_studio.business.crm import evidence as _evidence
                    crm = _CRM(db)
                    for email, basis in (("lea@client.example", "consent"), ("stop@client.example", "consent"),
                                         ("sans@client.example", None)):
                        cid = crm.contact(email, email.split("@")[0], source="owner")
                        crm.tags(cid, crm._snapshot(cid)["revision"], ["newsletter"])
                        if basis:
                            _evidence.record(crm, cid, crm._snapshot(cid)["revision"], purpose="marketing", channel="email",
                                             basis=basis, evidence_ref="formulaire", review_on=(_d.today() + _t(days=300)).isoformat())
                    crm.suppress("stop@client.example")
                finally:
                    db.conn.close()
                page.locator('[data-page="marketing"]').click()
                expect(page.locator("#workbody")).to_contain_text("Marketing réel.", timeout=20000)
                page.get_by_label("Nom de la nouvelle campagne").fill("Lettre de décembre")
                page.get_by_label("Étiquette CRM de l’audience").fill("newsletter")
                page.get_by_role("button", name="Créer la campagne").click()
                campaign = page.locator("[data-campaign][data-campaign-state=draft]")
                expect(campaign.locator("[data-campaign-eligible]")).to_have_count(1)
                expect(campaign.locator('[data-campaign-eligible="lea@client.example"]')).to_be_visible()
                expect(campaign).to_contain_text("stop@client.example — opposition (STOP)")
                campaign.get_by_label(re.compile("^Objet campagne")).fill("Nos nouveautés")
                campaign.get_by_label(re.compile("^Texte campagne")).fill("Bonjour,\nvoici nos nouveautés.")
                campaign.get_by_role("button", name=re.compile("^Enregistrer la campagne")).click()
                expect(page.locator("[role=status][aria-label='État marketing']")).to_contain_text("Campagne enregistrée.")
                page.once("dialog", lambda dialog: dialog.accept())
                page.locator("[data-campaign]").get_by_role("button", name=re.compile("^Préparer l’envoi")).click()
                prepared = page.locator("[data-campaign][data-campaign-state=prepared]")
                expect(prepared.locator('[data-campaign-recipient="lea@client.example"][data-recipient-state=pending]')).to_have_count(1)
                expect(prepared.locator("[data-campaign-recipient]")).to_have_count(1)
                # Finances : la facture réglée et l'avoir remboursé alimentent le livre des recettes.
                page.locator('[data-page="analyses"]').click()
                expect(page.get_by_text("pour ta déclaration URSSAF")).to_be_visible()
                with page.expect_download() as dl:
                    page.get_by_role("button", name="Livre des recettes (CSV)").click()
                ledger = Path(dl.value.path()).read_text(encoding="utf-8-sig")
                assert "FAC-000001" in ledger and "AV-000001" in ledger, ledger
                # Dépense d'IA incertaine : alerte d'accueil puis réconciliation depuis Finances.
                from ai_studio.llm import BudgetGuard
                db = DB(cfg.db_path)
                try:
                    guard = BudgetGuard(cfg, db)
                    rid = guard.reserve_fixed("recherche", db.add_task("Appel coupé (parcours)", "recherche"),
                                              "claude-haiku-5-5", 0.02, searches=0)
                    guard.mark_uncertain(rid)
                finally:
                    db.conn.close()
                page.locator('[data-page="analyses"]').click()
                row = page.locator(f'[data-uncertain="{rid}"]')
                expect(row).to_contain_text("Appel coupé (parcours)")
                row.get_by_label(f"Montant vérifié en dollars pour la dépense {rid}").fill("0,015")
                page.once("dialog", lambda dialog: dialog.accept())
                row.get_by_role("button", name=f"Enregistrer le montant vérifié #{rid}").click()
                expect(page.locator(f'[data-uncertain="{rid}"]')).to_have_count(0)
                db = DB(cfg.db_path)
                try:
                    state = db.one("SELECT state, actual_usd FROM budget_operations WHERE reservation_id=?", (rid,))
                    assert (state[0], state[1]) == ("settled", 0.015), tuple(state)
                finally:
                    db.conn.close()
                page.locator('[data-page="integrations"]').click()
                expect(page.locator("#workbody")).to_contain_text("Fournisseur de voix par défaut")
                expect(page.locator("#workbody")).to_contain_text("Clé absente")
                page.get_by_role("button", name="Tester la connexion ElevenLabs").click()
                expect(page.locator("#workbody")).to_contain_text("ELEVENLABS_API_KEY absente")
                page.screenshot(path=str(out / "integrations-1440.png"), animations="disabled")
                page.get_by_role("button", name="Configurer les voix").click()
                # Réglages des voix : section de l'accueil unique du studio (07/12/2026).
                expect(page).to_have_url(re.compile(r"/studio/index\.html#reglages$"), timeout=20000)
                expect(page.get_by_label("Fournisseur de voix")).to_be_visible()
                page.get_by_label("Chaîne", exact=True).select_option("promo-fr")
                expect(page.get_by_label("Fournisseur de voix")).to_have_value("elevenlabs")
                # Les chaînes versionnées coexistent avec la chaîne de test : sélectionner explicitement celle-ci.
                page.get_by_label("Chaîne", exact=True).select_option("demo-fr")
                expect(page.get_by_label("Chaîne", exact=True)).to_have_value("demo-fr")
                expect(page.get_by_label("Voix", exact=True)).to_have_value("marin")
                page.get_by_label("Voix", exact=True).select_option("cedar")
                page.get_by_label("Vidéos par semaine", exact=True).fill("3")
                page.get_by_role("button", name="Enregistrer les réglages").click()
                expect(page.locator("#voice-settings")).to_contain_text("Réglages enregistrés")
                saved = json.loads((Path(tmp) / "config.json").read_text(encoding="utf-8"))["video"]["channels"]["demo-fr"]
                assert saved["voice"] == "cedar" and saved["cadence_per_week"] == 3
                assert saved["active"] is False
                page.screenshot(path=str(out / "studio-reglages-1440.png"), animations="disabled")
                page.get_by_label("Fournisseur de voix").select_option("elevenlabs")
                page.get_by_role("button", name="Charger les voix").click()
                expect(page.locator("#voice-settings")).to_contain_text("ELEVENLABS_API_KEY")
                expect(page.get_by_role("button", name="Enregistrer les réglages")).to_be_disabled()
                page.go_back()
                expect(page.locator("#worktitle")).to_have_text("Intégrations", timeout=20000)
                page.locator('[data-page="objectives"]').click()
                page.get_by_label("Nouvel objectif").fill("Créer un document de démonstration")
                page.get_by_label("Critères de réussite", exact=True).fill("Un texte sans donnée réelle.")
                page.get_by_role("button", name="Créer la mission").click()
                expect(page.locator("#workbody")).to_contain_text("Créer un document de démonstration")
                for width in (768, 375):
                    page.set_viewport_size({"width": width, "height": 900})
                    page.goto(base + "/#home", wait_until="domcontentloaded")
                    page.reload(wait_until="domcontentloaded")
                    expect(page.locator("#urgenttext")).to_contain_text("à décider", timeout=20000)
                    assert page.locator(".side").bounding_box()["height"] < 110, "Menu fermé trop haut"
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Débordement horizontal"
                    if width <= 1020:
                        page.locator("#navtoggle").click()
                        expect(page.locator('[data-page="missions"]')).to_be_visible()
                        page.locator("#navtoggle").click()
                    expect(page.locator("#toast")).not_to_be_visible()
                    page.screenshot(path=str(out / f"cockpit-{width}.png"), animations="disabled")
                    page.screenshot(path=str(out / f"cockpit-{width}-complet.png"), full_page=True, animations="disabled")
                measure_responsive(page,base,out)
                # Recette dédiée : aucune demande fictive créée avant les assertions historiques.
                from ai_studio.module_authorization import propose, fixture_reference, receipt
                from ai_studio.tools import ToolContext
                db = DB(cfg.db_path)
                try:
                    task = db.add_task("Mission financière fictive", "pdg")
                    row = db.claim_task(task, 0)
                    ctx = ToolContext(cfg, db, "pdg", row, ["pdg"])
                    req = propose(ctx, module_id="demo_write", operation_id="chromium",
                                  micros=1000, reference=fixture_reference("demo", 1, b"fictif"))
                finally:
                    db.conn.close()
                page.goto(base + "/module-finance", wait_until="domcontentloaded")
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="Approuver la simulation").click()
                expect(page.locator("article h2")).to_contain_text("approved")
                page.screenshot(path=str(out / "module-finance.png"), full_page=True)
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="Refuser / révoquer").click()
                expect(page.locator("article h2")).to_contain_text("rejected")
                db = DB(cfg.db_path)
                try:
                    assert receipt(cfg, db, req["id"])["status"] == "rejected"
                    # Seule la dépense réconciliée plus haut existe : la simulation refusée n'a rien réservé.
                    assert db.one("SELECT COUNT(*) FROM budget_operations WHERE reservation_id<>?", (rid,))[0] == 0
                finally:
                    db.conn.close()
                page.set_viewport_size({"width": 1440, "height": 1000})
                exercise_chat_navigation(page, cfg, base)
                assert not external, "Requête navigateur tierce non autorisée"
                assert not errors, f"Exceptions JavaScript : {errors}"
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
