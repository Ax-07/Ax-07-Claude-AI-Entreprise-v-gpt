"""Test UX de Command HQ dans Chromium, uniquement avec une base fictive.

Lancer depuis la racine : python -m outils.tableau.smoke_browser
Dépendance de test uniquement : pip install playwright && python -m playwright install chromium
"""
from __future__ import annotations

import os
import json
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from ai_studio.auth import login_url
from ai_studio.config import load_config
from ai_studio.db import DB, iso
from ai_studio.server import make_server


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
                os.environ["PDF_BROWSER"] = p.chromium.executable_path
                browser = p.chromium.launch(headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
                errors = []
                page.on("pageerror", lambda err: errors.append(str(err)))
                # Aucune ressource ni requête réseau externe (y compris les polices).
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
                page.goto(login_url(cfg, base), wait_until="domcontentloaded")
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
                page.locator('[data-page="crm"]').click()
                expect(page.locator("#workbody")).to_contain_text("demo@example.invalid")
                page.get_by_label("Email fictif").fill("chromium@example.invalid")
                page.get_by_label("Nom du contact", exact=True).fill("Parcours fictif")
                page.get_by_role("button",name="Créer un contact").click()
                row=page.locator('#workbody tr[data-crm-email="chromium@example.invalid"]')
                expect(row).to_have_count(1)
                page.get_by_label("Tags chromium@example.invalid").fill("vip")
                row.get_by_role("button",name="Enregistrer tags").click()
                expect(row).to_contain_text("Révision 2")
                page.once("dialog",lambda dialog:dialog.accept())
                row.get_by_role("button",name="Opposition").click()
                expect(row).to_contain_text("Opposition enregistrée")
                row.get_by_role("button",name="Historique").click()
                expect(page.get_by_label("Historique CRM")).to_contain_text("tags")
                expect(page.get_by_role("status").filter(has_text="Opération enregistrée")).to_be_visible()
                with page.expect_download() as downloaded:
                    page.get_by_role("button",name="Exporter Excel").click()
                assert downloaded.value.suggested_filename=="contacts-demo.xlsx"
                from openpyxl import load_workbook
                # Playwright stores downloads under a temporary extensionless filename.
                with downloaded.value.path().open("rb") as stream:
                    book=load_workbook(stream,read_only=True)
                    try:
                        assert any(r[0]=="chromium@example.invalid" and r[3]=="1" for r in book.active.values)
                    finally: book.close()
                page.get_by_label("Fichier CRM fictif").set_input_files({"name":"fixture.csv","mimeType":"text/csv","buffer":b"email,name,source,opposed\nmerge@example.invalid,Merge fixture,fixture,0\n"})
                page.get_by_role("button",name="Importer",exact=True).click()
                source=page.locator('#workbody tr[data-crm-email="merge@example.invalid"]')
                expect(source).to_have_count(1)
                source.get_by_label("Fusionner vers merge@example.invalid").select_option(label="chromium@example.invalid")
                page.once("dialog",lambda dialog:dialog.accept())
                source.get_by_role("button",name="Fusionner",exact=True).click()
                expect(source).to_have_count(0)
                expect(row).to_contain_text("Opposition enregistrée")
                expect(row).to_contain_text("Révision 3")
                # Verify the real application DB is not the demo DB, even after browser mutations.
                live=DB(cfg.db_path)
                try:
                    assert live.one("SELECT 1 FROM sqlite_master WHERE name=\x27crm_contacts\x27") is None
                    assert live.one("SELECT 1 FROM crm_suppressions WHERE email=?",("chromium@example.invalid",)) is None
                finally: live.conn.close()
                # Enterprise lifecycle: create, attach, edit, detach, archive, and read history.
                page.get_by_label("Nom entreprise fictive",exact=True).fill("Entreprise Chromium")
                page.get_by_label("Secteur nouvelle entreprise").fill("Conseil fictif")
                page.get_by_label("Site nouvelle entreprise").fill("https://chromium.invalid")
                page.get_by_role("button",name="Créer entreprise",exact=True).click()
                # The input value is not textContent; resolve the row by the server-provided stable ID.
                expect(page.get_by_label("Entreprise chromium@example.invalid").locator("option").filter(has_text="Entreprise Chromium")).to_have_count(1)
                oid=page.get_by_label("Entreprise chromium@example.invalid").locator("option").filter(has_text="Entreprise Chromium").get_attribute("value")
                company=page.locator('#workbody tr[data-crm-org="'+oid+'"]')
                expect(company).to_have_count(1)
                row.get_by_label("Entreprise chromium@example.invalid").select_option(oid)
                row.get_by_role("button",name="Modifier",exact=True).click()
                expect(row).to_contain_text("Révision 4")
                expect(company).to_contain_text("1 contact(s) actif(s)")
                expect(company.get_by_role("button",name="Archiver entreprise")).to_be_disabled()
                company.get_by_label("Nom entreprise "+oid).fill("Entreprise Chromium modifiée")
                company.get_by_role("button",name="Modifier entreprise").click()
                expect(company).to_contain_text("Révision 2")
                expect(row.get_by_label("Entreprise chromium@example.invalid").locator("option:checked")).to_have_text("Entreprise Chromium modifiée")
                page.get_by_label("Filtrer par entreprise").select_option(oid)
                expect(page.locator("#workbody tr[data-crm-email]")).to_have_count(1)
                page.get_by_label("Filtrer par entreprise").select_option("")
                expect(page.locator("#workbody tr[data-crm-email]")).to_have_count(2)
                row.get_by_label("Entreprise chromium@example.invalid").select_option("")
                row.get_by_role("button",name="Modifier",exact=True).click()
                expect(row).to_contain_text("Révision 5")
                expect(company.get_by_role("button",name="Archiver entreprise")).to_be_enabled()
                page.once("dialog",lambda dialog:dialog.accept())
                company.get_by_role("button",name="Archiver entreprise").click()
                expect(company).to_contain_text("Archivée")
                company.get_by_role("button",name="Historique entreprise").click()
                expect(page.get_by_label("Historique CRM")).to_contain_text("archived")
                expect(page.get_by_role("status").filter(has_text="Opération enregistrée")).to_be_visible()
                page.get_by_label("État des fiches").select_option("archived")
                expect(page.locator('#workbody tr[data-crm-email="merge@example.invalid"]')).to_have_count(1)
                page.get_by_label("État des fiches").select_option("active")
                live=DB(cfg.db_path)
                try:
                    assert live.one("SELECT 1 FROM sqlite_master WHERE name='crm_organizations'") is None
                finally: live.conn.close()
                page.get_by_label("Recherche globale CRM").fill("chromium@example.invalid")
                page.get_by_role("button",name="Rechercher globalement").click()
                expect(page.get_by_label("Pagination CRM")).to_contain_text("1 résultat(s)")
                expect(page.get_by_role("button",name="Références",exact=True)).to_have_count(1)
                page.get_by_role("button",name="Références",exact=True).click()
                expect(page.get_by_label("Historique CRM")).to_contain_text("documents")
                expect(page.get_by_role("status").filter(has_text="Opération enregistrée")).to_be_visible()
                page.get_by_label("Version des échanges").select_option("2")
                with page.expect_download() as downloaded_v2:
                    page.get_by_role("button",name="Exporter Excel").click()
                assert downloaded_v2.value.suggested_filename=="crm-demo-v2.xlsx"
                with downloaded_v2.value.path().open("rb") as stream:
                    book=load_workbook(stream,read_only=True)
                    try:
                        rows=list(book.active.values)
                        assert rows[0]==("version","record","payload_json")
                        assert any(r[1]=="contact" and json.loads(r[2])["email"]=="chromium@example.invalid" and json.loads(r[2])["opposed"] for r in rows[1:])
                    finally: book.close()
                # Exercise a genuine second editing page, not just the first 25 records.
                page.get_by_label("Version des échanges").select_option("1")
                data="email,name,source,opposed\n"+"".join(f"page{i:02}@example.invalid,Fixture {i},demo,0\n" for i in range(26))
                page.get_by_label("Fichier CRM fictif").set_input_files({"name":"pages.csv","mimeType":"text/csv","buffer":data.encode()})
                page.get_by_role("button",name="Importer",exact=True).click()
                expect(page.get_by_label("Page contacts")).to_contain_text("28 contact(s)")
                page.get_by_role("button",name="Contacts suivants",exact=True).click()
                expect(page.get_by_label("Page contacts")).to_contain_text("Page 2")
                last=page.locator('#workbody tr[data-crm-email="page25@example.invalid"]')
                expect(last).to_have_count(1)
                last.get_by_label("Nom page25@example.invalid",exact=True).fill("Dernière page fictive")
                last.get_by_role("button",name="Modifier",exact=True).click()
                expect(last).to_contain_text("Révision 2")
                page.get_by_label("Rechercher un contact",exact=True).fill("Dernière page fictive")
                expect(page.get_by_label("Page contacts")).to_contain_text("1 contact(s)")
                expect(last).to_have_count(1)
                page.get_by_label("Rechercher un contact",exact=True).fill("")
                expect(page.get_by_label("Page contacts")).to_contain_text("28 contact(s)")
                # Rights dossier from an edited record, real JSON export and V3 workbook.
                row.get_by_role("button",name="Dossier de droits",exact=True).click()
                expect(page.get_by_label("État dossier de droits")).to_contain_text("contacts")
                expect(page.get_by_label("Historique CRM")).to_contain_text("chromium@example.invalid")
                page.get_by_label("Section dossier de droits").select_option("merges")
                expect(page.get_by_label("État dossier de droits")).to_contain_text("merges")
                expect(page.get_by_label("Historique CRM")).to_contain_text("source_id")
                with page.expect_download() as rights_file:
                    page.get_by_role("button",name="Exporter dossier de droits",exact=True).click()
                assert rights_file.value.suggested_filename=="crm-droits.json"
                payload=json.loads(rights_file.value.path().read_bytes())
                assert payload["authorization"] is False
                assert len(payload["sections"]["contacts"])==2
                assert any(c["email"]=="merge@example.invalid" and c["archived"] for c in payload["sections"]["contacts"])
                page.get_by_label("Version des échanges").select_option("3")
                with page.expect_download() as v3_file:
                    page.get_by_role("button",name="Exporter Excel",exact=True).click()
                assert v3_file.value.suggested_filename=="crm-demo-v3.xlsx"
                with v3_file.value.path().open("rb") as stream:
                    book=load_workbook(stream,read_only=True)
                    try:
                        rows=list(book.active.values)
                        assert rows[0]==("version","record","payload_json")
                        assert any(r[1]=="merge" and json.loads(r[2])["source"]=="merge@example.invalid" for r in rows[1:])
                    finally: book.close()
                page.screenshot(path=str(out / "crm-demo-1440.png"), animations="disabled")
                page.locator('[data-page="home"]').click()
                page.locator('[data-page="crm"]').click()
                expect(page.locator('#workbody tr[data-crm-email="chromium@example.invalid"]')).to_have_count(1)
                page.locator('[data-page="pipeline"]').click()
                expect(page.get_by_label("État pipeline")).to_contain_text("Données fictives")
                page.get_by_label("Nouvelle opportunité titre").fill("Opportunité Chromium")
                page.get_by_label("Nouvelle opportunité agent").select_option("ventes")
                page.get_by_label("Nouvelle opportunité montant en centimes").fill("10000")
                page.get_by_label("Nouvelle opportunité date de conclusion").fill("2099-01-01")
                page.get_by_role("button",name="Créer opportunité",exact=True).click()
                card=page.locator('[data-pipeline-opportunity="1"]')
                expect(card).to_contain_text("Révision 1")
                card.drag_to(page.locator('[data-pipeline-stage="2"] h3'))
                expect(page.locator('[data-pipeline-stage="2"] [data-pipeline-opportunity="1"]')).to_have_count(1)
                expect(card).to_contain_text("Révision 2")
                card.get_by_text("Rappels (0)",exact=True).click()
                card.get_by_label("Libellé rappel 1").fill("Revue fictive")
                card.get_by_role("button",name="Créer rappel 1").click()
                expect(card).to_contain_text("Révision 3")
                card.get_by_text("Rappels (1)",exact=True).click()
                card.get_by_role("button",name="Terminer rappel 1").click()
                expect(card).to_contain_text("Révision 4")
                page.get_by_text("Personnaliser les étapes",exact=True).click()
                page.get_by_label("Nom nouvelle étape").fill("Étape Chromium")
                page.get_by_role("button",name="Ajouter étape",exact=True).click()
                expect(page.locator('[data-pipeline-stage="13"]')).to_contain_text("Étape Chromium")
                card.get_by_label("Destination opportunité 1").select_option("13")
                card.get_by_role("button",name="Déplacer opportunité 1").click()
                expect(page.locator('[data-pipeline-stage="13"] [data-pipeline-opportunity="1"]')).to_have_count(1)
                card.get_by_role("button",name="Historique opportunité 1").click()
                expect(page.get_by_label("Historique pipeline")).to_contain_text("reminder_done")
                # Forecast and cohort metrics reflect the same persisted board.
                expect(page.locator('[data-pipeline-horizon="later"]')).to_have_attribute("data-weighted-cents","3000")
                expect(page.locator('[data-pipeline-horizon="later"]')).to_have_attribute("data-amount-cents","10000")
                cohort=page.locator("[data-pipeline-cohort]")
                expect(cohort).to_have_attribute("data-created","1")
                expect(cohort).to_have_attribute("data-open","1")
                expect(page.locator('[data-transition="1-2"]')).to_have_count(1)
                expect(page.locator('[data-transition="2-13"]')).to_have_count(1)
                expect(page.get_by_label("État pipeline")).to_contain_text("Opération enregistrée")
                page.get_by_label("Nouvelle opportunité titre").fill("Vente fictive Chromium")
                page.get_by_label("Nouvelle opportunité montant en centimes").fill("20000")
                page.get_by_role("button",name="Créer opportunité",exact=True).click()
                second=page.locator('[data-pipeline-opportunity="2"]')
                expect(second).to_contain_text("Révision 1")
                second.get_by_label("Destination opportunité 2").select_option("11")
                page.once("dialog",lambda dialog:dialog.accept())
                second.get_by_role("button",name="Déplacer opportunité 2").click()
                expect(page.locator('[data-pipeline-stage="11"] [data-pipeline-opportunity="2"]')).to_have_count(1)
                expect(cohort).to_have_attribute("data-created","2")
                expect(cohort).to_have_attribute("data-won","1")
                expect(cohort).to_have_attribute("data-open","1")
                expect(page.locator('[data-pipeline-horizon="later"]')).to_have_attribute("data-weighted-cents","3000")
                expect(page.locator('[data-pipeline-horizon="undated"]')).to_have_attribute("data-amount-cents","0")
                page.screenshot(path=str(out / "pipeline-demo-1440.png"), animations="disabled")
                live=DB(cfg.db_path)
                try:
                    assert live.one("SELECT 1 FROM sqlite_master WHERE name='crm_opportunities'") is None
                finally: live.conn.close()
                page.locator('[data-page="commercial"]').click()
                expect(page.get_by_label("État devis")).to_contain_text("Données fictives")
                page.get_by_label("Nouvelle offre référence").fill("SERVICE-CHROMIUM")
                page.get_by_label("Nouvelle offre nom").fill("Prestation Chromium")
                page.get_by_label("Nouvelle offre prix centimes").fill("101")
                page.get_by_label("Nouvelle offre taxe points de base").fill("2000")
                page.get_by_role("button",name="Proposer offre",exact=True).click()
                offer=page.locator("[data-commercial-offer]")
                expect(offer).to_have_count(1)
                oid=offer.get_attribute("data-commercial-offer")
                page.once("dialog",lambda d:d.accept())
                offer.get_by_role("button",name="Valider tarif "+oid).click()
                expect(offer).to_contain_text("Tarif validé v1")
                page.get_by_label("Nouveau devis offre 1").select_option(index=1)
                page.get_by_label("Nouveau devis quantité 1").fill("3")
                page.get_by_label("Nouveau devis remise points de base 1").fill("1000")
                page.get_by_label("Nouveau devis frais centimes").fill("25")
                page.get_by_label("Nouveau devis taxe frais points de base").fill("2000")
                page.get_by_role("button",name="Créer devis",exact=True).click()
                quote=page.locator('[data-commercial-quote="1"]')
                expect(quote).to_have_attribute("data-quote-total","358")
                expect(quote).to_have_attribute("data-quote-state","draft")
                with page.expect_download(timeout=120000) as pdf_file:
                    quote.get_by_role("button",name="Télécharger PDF 1",exact=True).click()
                assert pdf_file.value.suggested_filename=="DEV-DEMO-000001-v1.pdf"
                pdf_path=out / "devis-demo.pdf"
                pdf_file.value.save_as(pdf_path)
                assert pdf_path.read_bytes().startswith(b"%PDF-")
                from ai_studio.pdf import page_count
                import subprocess
                assert page_count(pdf_path)>=1
                txt=subprocess.check_output(["pdftotext","-enc","UTF-8",str(pdf_path),"-"],timeout=30).decode("utf-8")
                assert "DEMONSTRATION FICTIVE" in txt and "3,58 EUR" in txt and "DEV-DEMO-000001" in txt
                expect(page.get_by_label("État devis")).to_contain_text("Opération fictive enregistrée")
                for label,state in (("Soumettre 1","submitted"),("Valider devis 1","validated"),("Accepter fictivement 1","accepted")):
                    page.once("dialog",lambda d:d.accept())
                    quote.get_by_role("button",name=label,exact=True).click()
                    expect(quote).to_have_attribute("data-quote-state",state)
                page.once("dialog",lambda d:d.accept())
                quote.get_by_role("button",name="Convertir en commande 1",exact=True).click()
                expect(quote).to_have_attribute("data-quote-state","converted")
                order=page.locator('[data-commercial-order="1"]')
                expect(order).to_contain_text("En attente de paiement simulé")
                order.get_by_role("button",name="Référence mission 1",exact=True).click()
                expect(page.get_by_label("Détails commerciaux")).to_contain_text('"status": "paused"')
                # Versioned options, promotion, estimated margin and opportunity linkage.
                offer.get_by_text("Modifier offre",exact=True).click()
                offer.get_by_text("Variantes, options et promotions",exact=True).click()
                page.get_by_label("Offre "+oid+" coût estimé centimes").fill("60")
                page.get_by_label("Offre "+oid+" variantes JSON").fill(json.dumps([{"code":"PLUS","name":"Variante plus","price_cents":200,"cost_cents":100}]))
                page.get_by_label("Offre "+oid+" options JSON").fill(json.dumps([{"code":"EXTRA","name":"Option extra","price_cents":50,"cost_cents":20}]))
                page.get_by_label("Offre "+oid+" promotions JSON").fill(json.dumps([{"code":"DEMO10","discount_bps":1000,"start_on":"2000-01-01","end_on":"2099-12-31"}]))
                offer.get_by_role("button",name="Proposer nouvelle version "+oid).click()
                expect(offer).to_contain_text("Proposition v2")
                page.once("dialog",lambda d:d.accept())
                offer.get_by_role("button",name="Valider tarif "+oid).click()
                expect(offer).to_contain_text("Tarif validé v2")
                expect(quote).to_have_attribute("data-quote-total","358")
                page.get_by_label("Nouveau devis offre 1").select_option(index=1)
                page.get_by_label("Nouveau devis variante 1").select_option("PLUS")
                page.get_by_label("Nouveau devis options 1").select_option(["EXTRA"])
                page.get_by_label("Nouveau devis promotion 1").select_option("DEMO10")
                page.get_by_label("Nouveau devis quantité 1").fill("2")
                page.get_by_label("Nouveau devis opportunité").select_option(index=1)
                page.get_by_role("button",name="Créer devis",exact=True).click()
                quote2=page.locator('[data-commercial-quote="2"]')
                expect(quote2).to_have_attribute("data-quote-total","540")
                expect(quote2.locator("[data-estimated-margin]")).to_have_attribute("data-estimated-margin","210")
                expect(quote2).to_contain_text("Opportunité #1")
                expect(quote2).to_contain_text("Variante plus")
                expect(quote2).to_contain_text("Option extra")
                expect(quote2).to_contain_text("DEMO10")
                with page.expect_download(timeout=120000) as second_pdf:
                    quote2.get_by_role("button",name="Télécharger PDF 2",exact=True).click()
                pdf2=out / "devis-options-demo.pdf"
                second_pdf.value.save_as(pdf2)
                txt2=subprocess.check_output(["pdftotext","-enc","UTF-8",str(pdf2),"-"],timeout=30).decode("utf-8")
                txt2=" ".join(txt2.split())
                assert "Variante plus" in txt2 and "Option extra" in txt2 and "5,40 EUR" in txt2
                assert "Marge prévisionnelle" not in txt2
                expect(page.get_by_label("État devis")).to_contain_text("Opération fictive enregistrée")
                order.get_by_label("Titre livrable 1").fill("Brouillon fictif")
                order.get_by_label("Texte livrable 1").fill("TODO")
                order.get_by_role("button",name="Soumettre livrable 1").click()
                bad=order.locator('[data-deliverable="1"]')
                expect(bad).to_have_attribute("data-verdict","pending")
                bad.get_by_label("Motif qualité 1").fill("Erreur détectée")
                page.once("dialog",lambda d:d.accept())
                bad.get_by_role("button",name="Valider livrable 1").click()
                expect(page.get_by_label("État devis")).to_contain_text("Erreurs qualité bloquantes")
                page.once("dialog",lambda d:d.accept())
                bad.get_by_role("button",name="Refuser livrable 1").click()
                expect(bad).to_have_attribute("data-verdict","reject")
                order.get_by_label("Titre livrable 1").fill("Version fictive corrigée")
                order.get_by_label("Texte livrable 1").fill("# Rapport fictif\n## Résultat\nContenu vérifié.")
                order.get_by_role("button",name="Soumettre livrable 1").click()
                good=order.locator('[data-deliverable="2"]')
                expect(good).to_have_attribute("data-verdict","pending")
                good.get_by_label("Motif qualité 1").fill("Examen fictif terminé")
                page.once("dialog",lambda d:d.accept())
                good.get_by_role("button",name="Valider livrable 2").click()
                expect(good).to_have_attribute("data-verdict","approve")
                expect(order).to_contain_text("paused")
                # Duplicate the approved offer without activating the copy.
                source=page.locator('[data-commercial-offer="'+oid+'"]')
                def duplicate_dialog(dialog):
                    if dialog.type=="prompt": dialog.accept("COPY-CHROMIUM")
                    else: dialog.accept()
                page.on("dialog",duplicate_dialog)
                source.get_by_role("button",name="Dupliquer offre "+oid,exact=True).click()
                expect(page.locator("[data-commercial-offer]")).to_have_count(2)
                page.remove_listener("dialog",duplicate_dialog)
                copy=page.locator("[data-commercial-offer]").filter(has_text="COPY-CHROMIUM")
                expect(copy).to_contain_text("Aucun tarif validé")
                copy_id=copy.get_attribute("data-commercial-offer")
                copy.get_by_role("button",name="Historique offre "+copy_id,exact=True).click()
                expect(page.get_by_label("Détails commerciaux")).to_contain_text("duplicated_from_")
                source.get_by_role("button",name="Versions offre "+oid,exact=True).click()
                expect(page.get_by_label("Détails commerciaux")).to_contain_text('"seq": 2')
                expect(page.get_by_label("Détails commerciaux")).to_contain_text('"seq": 1')
                page.screenshot(path=str(out / "commercial-demo-1440.png"), animations="disabled")
                live=DB(cfg.db_path)
                try:
                    assert live.one("SELECT 1 FROM sqlite_master WHERE name='crm_demo_orders'") is None
                    assert live.one("SELECT count(*) FROM sales")[0]==0
                    assert live.one("SELECT count(*) FROM objectives")[0]==1
                finally: live.conn.close()
                page.locator('[data-page="billing"]').click()
                expect(page.get_by_label("État facturation")).to_contain_text("Données fictives")
                page.get_by_role("button",name="Préparer facturation 1",exact=True).click()
                bill1=page.locator('[data-billing-document="1"]')
                bill2=page.locator('[data-billing-document="2"]')
                expect(bill1).to_have_attribute("data-billing-total","107")
                expect(bill2).to_have_attribute("data-billing-total","251")
                bill1.get_by_label("Document 1 conditions").fill("Version fictive corrigée")
                bill1.get_by_role("button",name="Enregistrer version facture 1").click()
                expect(bill1).to_contain_text("v2")
                for bill,n in ((bill1,1),(bill2,2)):
                    page.once("dialog",lambda d:d.accept())
                    bill.get_by_role("button",name="Émettre document "+str(n),exact=True).click()
                    expect(bill).to_have_attribute("data-billing-state","issued")
                with page.expect_download(timeout=120000) as invoice_file:
                    bill1.get_by_role("button",name="PDF facture 1",exact=True).click()
                assert invoice_file.value.suggested_filename=="FAC-DEMO-000001-v2.pdf"
                invoice_pdf=out / "facture-acompte-demo.pdf";invoice_file.value.save_as(invoice_pdf)
                assert invoice_pdf.read_bytes().startswith(b"%PDF-") and page_count(invoice_pdf)>=1
                txt=subprocess.check_output(["pdftotext","-enc","UTF-8",str(invoice_pdf),"-"],timeout=30).decode("utf-8")
                assert "FAC-DEMO-000001" in txt and "1,07 EUR" in txt and "DEMONSTRATION FICTIVE" in txt
                expect(page.get_by_label("État facturation")).to_contain_text("Opération fictive enregistrée")
                bill1.get_by_label("Règlement centimes 1").fill("100")
                bill1.get_by_role("button",name="Proposer règlement 1",exact=True).click()
                intent=page.locator('[data-billing-intent="1"]')
                expect(intent).to_have_attribute("data-intent-state","proposed")
                page.once("dialog",lambda d:d.accept())
                intent.get_by_role("button",name="Autoriser règlement 1").click()
                expect(intent).to_have_attribute("data-intent-state","authorized")
                for _ in range(2):
                    intent.get_by_role("button",name="Préparer événement succeeded 1").click()
                    expect(page.get_by_label("Détails facturation")).to_contain_text("evt-demo-1-succeeded")
                    page.once("dialog",lambda d:d.accept())
                    page.get_by_role("button",name="Appliquer événement succeeded 1").click()
                    expect(bill1.locator("[data-billing-received]")).to_have_attribute("data-billing-received","100")
                    expect(page.get_by_label("État facturation")).to_contain_text("Opération fictive enregistrée")
                expect(bill1.locator("[data-billing-due]")).to_have_attribute("data-billing-due","7")
                bill1.get_by_label("Avoir centimes 1").fill("7")
                bill1.get_by_label("Motif avoir 1").fill("Correction fictive")
                bill1.get_by_role("button",name="Préparer avoir 1").click()
                credit=page.locator('[data-billing-document="3"]')
                expect(credit).to_have_attribute("data-billing-kind","credit")
                page.once("dialog",lambda d:d.accept())
                credit.get_by_role("button",name="Émettre document 3",exact=True).click()
                expect(credit).to_have_attribute("data-billing-state","issued")
                expect(bill1.locator("[data-billing-due]")).to_have_attribute("data-billing-due","0")
                with page.expect_download(timeout=120000) as credit_file:
                    credit.get_by_role("button",name="PDF facture 3",exact=True).click()
                assert credit_file.value.suggested_filename=="AV-DEMO-000003-v1.pdf"
                credit_pdf=out / "avoir-demo.pdf";credit_file.value.save_as(credit_pdf)
                assert credit_pdf.read_bytes().startswith(b"%PDF-") and page_count(credit_pdf)>=1
                txt=subprocess.check_output(["pdftotext","-enc","UTF-8",str(credit_pdf),"-"],timeout=30).decode("utf-8")
                assert "AV-DEMO-000003" in txt and "FAC-DEMO-000001" in txt and "0,07 EUR" in txt
                expect(page.get_by_label("État facturation")).to_contain_text("Opération fictive enregistrée")
                bill2.get_by_role("button",name="Proposer règlement 2",exact=True).click()
                i2=page.locator('[data-billing-intent="2"]')
                expect(i2).to_have_attribute("data-intent-state","proposed")
                page.once("dialog",lambda d:d.accept())
                i2.get_by_role("button",name="Autoriser règlement 2").click()
                expect(i2).to_have_attribute("data-intent-state","authorized")
                i2.get_by_role("button",name="Préparer événement succeeded 2").click()
                expect(page.get_by_label("Détails facturation")).to_contain_text("evt-demo-2-succeeded")
                page.once("dialog",lambda d:d.accept())
                page.get_by_role("button",name="Appliquer événement succeeded 2").click()
                expect(bill2.locator("[data-billing-due]")).to_have_attribute("data-billing-due","0")
                expect(page.locator('[data-billing-order="1"] [data-order-due]')).to_have_attribute("data-order-due","0")
                expect(page.locator('[data-billing-order="1"]')).to_contain_text("paused")
                bill2.get_by_label("Avoir après paiement centimes 2").fill("51")
                bill2.get_by_label("Motif avoir après paiement 2").fill("Correction après règlement fictif")
                page.once("dialog",lambda d:d.accept())
                bill2.get_by_role("button",name="Préparer avoir après paiement 2",exact=True).click()
                paid_credit=page.locator('[data-billing-document="4"]')
                expect(paid_credit).to_have_attribute("data-billing-kind","credit")
                page.once("dialog",lambda d:d.accept())
                paid_credit.get_by_role("button",name="Émettre document 4",exact=True).click()
                expect(bill2.locator("[data-billing-refund-due]")).to_have_attribute("data-billing-refund-due","51")
                bill2.get_by_label("Remboursement centimes 2").fill("51")
                bill2.get_by_role("button",name="Proposer remboursement 2",exact=True).click()
                refund=page.locator('[data-billing-intent="3"]')
                expect(refund).to_have_attribute("data-intent-state","proposed")
                page.once("dialog",lambda d:d.accept())
                refund.get_by_role("button",name="Autoriser règlement 3",exact=True).click()
                expect(refund).to_have_attribute("data-intent-state","authorized")
                for event_kind in ("succeeded","succeeded","processing"):
                    refund.get_by_role("button",name="Préparer événement "+event_kind+" 3").click()
                    expect(page.get_by_label("Détails facturation")).to_contain_text("evt-demo-3-"+event_kind)
                    page.once("dialog",lambda d:d.accept())
                    page.get_by_role("button",name="Appliquer événement "+event_kind+" 3").click()
                    expect(page.get_by_label("État facturation")).to_contain_text("Opération fictive enregistrée")
                expect(bill2.locator("[data-billing-refund-due]")).to_have_attribute("data-billing-refund-due","0")
                expect(bill2.locator("[data-billing-refunded]")).to_have_attribute("data-billing-refunded","51")
                page.get_by_label("Type historique facturation").select_option("events")
                page.get_by_role("button",name="Historique facturation",exact=True).click()
                expect(page.get_by_label("Détails facturation")).to_contain_text("evt-demo-3-processing")
                for fmt in ("CSV","JSON"):
                    with page.expect_download() as exported:
                        page.get_by_role("button",name="Exporter historique "+fmt,exact=True).click()
                    path=out / ("facturation-demo-events."+fmt.lower())
                    exported.value.save_as(path)
                    assert "evt-demo-3-succeeded" in path.read_text(encoding="utf-8-sig")
                    expect(page.get_by_label("État facturation")).to_contain_text("Opération fictive enregistrée")
                page.screenshot(path=str(out / "billing-demo-1440.png"), animations="disabled")
                page.get_by_role("button",name="Actualiser les indicateurs commerciaux",exact=True).click()
                for key,value in (("ordered","358"),("issued","358"),("credits","58"),("gross","351"),("refunds","51"),("net","300"),("due","0"),("refund_due","0"),("reconciled","true")):
                    expect(page.locator('[data-indicator="'+key+'"]')).to_have_attribute("data-value",value)
                page.screenshot(path=str(out / "business-indicators-demo-1440.png"), animations="disabled")
                from datetime import date
                today=date.today().isoformat()
                page.get_by_label("Début période indicateurs",exact=True).fill(today)
                page.get_by_label("Fin période indicateurs",exact=True).fill(today)
                page.get_by_role("button",name="Actualiser les indicateurs commerciaux",exact=True).click()
                expect(page.locator('[data-period-metric="net_received_cents"]')).to_have_attribute("data-value","300")
                for fmt in ("CSV","JSON"):
                    with page.expect_download() as exported:
                        page.get_by_role("button",name="Exporter indicateurs "+fmt,exact=True).click()
                    target=out / ("indicateurs-commerciaux-demo."+fmt.lower())
                    exported.value.save_as(target)
                    if fmt=="JSON":
                        data=json.loads(target.read_text(encoding="utf-8"))
                        assert data["periods"]["current"]["flow"]["net_received_cents"]==300
                        assert data["periods"]["current"]["start"]==today
                    else:
                        assert "periods.current.flow.net_received_cents,300" in target.read_text(encoding="utf-8-sig")
                    expect(page.get_by_label("État facturation")).to_contain_text("Opération fictive enregistrée")
                page.screenshot(path=str(out / "business-indicators-period-demo-1440.png"), animations="disabled")
                expect(page.locator("[data-order-cohort-count]")).to_have_attribute("data-order-cohort-count","1")
                expect(page.locator('[data-ageing="future"]')).to_have_attribute("data-value","0")
                panel=page.get_by_label("Indicateurs commerciaux",exact=True)
                assert panel.locator(".indicator-table").count()==8
                expect(panel.locator(".indicator-cell-label").first).not_to_be_visible()
                assert panel.locator(".indicator-table table").evaluate_all("(tables)=>tables.every(t=>getComputedStyle(t).display==='table')")
                panel.screenshot(path=str(out / "business-indicators-complet-1440.png"),animations="disabled")
                page.get_by_label("Début période indicateurs",exact=True).fill("2000-01-01")
                expect(page.locator("[data-indicators-stale]")).to_be_visible()
                expect(page.locator('[data-indicator="net"]')).to_have_count(0)
                page.get_by_label("Début période indicateurs",exact=True).fill(today)
                page.get_by_role("button",name="Actualiser les indicateurs commerciaux",exact=True).click()
                expect(page.locator('[data-indicator="net"]')).to_have_attribute("data-value","300")
                live=DB(cfg.db_path)
                try:
                    assert live.one("SELECT 1 FROM sqlite_master WHERE name='crm_billing_documents'") is None
                    assert live.one("SELECT count(*) FROM sales")[0]==0
                    assert live.one("SELECT count(*) FROM objectives")[0]==1
                finally: live.conn.close()
                page.locator('[data-page="support"]').click()
                support=page.locator('[data-support-order="1"]')
                expect(support).to_be_visible()
                page.once("dialog",lambda d:d.accept())
                support.get_by_role("button",name="Simuler livraison 1",exact=True).click()
                expect(support.locator("[data-support-delivered]")).to_be_visible()
                support.get_by_label("Retour client fictif 1",exact=True).fill("Correction fictive demandée")
                page.once("dialog",lambda d:d.accept())
                support.get_by_role("button",name="Insatisfait 1",exact=True).click()
                expect(support.locator('[data-support-feedback="0"]')).to_be_visible()
                ticket=support.locator('[data-support-ticket="1"]')
                expect(ticket).to_have_attribute("data-ticket-state","open")
                for label,state in (("En cours","in_progress"),("Résolu","resolved"),("Clôturé","closed")):
                    ticket.get_by_label("Motif ticket 1",exact=True).fill("Décision fictive "+label)
                    page.once("dialog",lambda d:d.accept())
                    ticket.get_by_role("button",name=label+" ticket 1",exact=True).click()
                    expect(ticket).to_have_attribute("data-ticket-state",state)
                support.get_by_label("Retour client fictif 1",exact=True).fill("Retour fictif rectifié")
                support.get_by_label("Motif révision support 1",exact=True).fill("Erreur de saisie fictive")
                page.once("dialog",lambda d:d.accept())
                support.get_by_role("button",name="Rectifier satisfait 1",exact=True).click()
                expect(support.locator('[data-support-feedback="1"]')).to_be_visible()
                expect(ticket).to_have_attribute("data-ticket-state","closed")
                expect(support.locator(".support-field")).to_have_count(4)
                for label in ("Retour client fictif 1","Motif révision support 1","Titre ticket 1","Motif ticket 1"):
                    expect(support.locator(".support-field span").filter(has_text=label)).to_be_visible()
                page.screenshot(path=str(out / "support-demo-1440.png"),animations="disabled")
                page.locator('[data-page="commercial"]').click()
                order=page.locator('[data-commercial-order="1"]')
                expect(order).to_be_visible()
                order.get_by_label("Titre livrable 1").fill("Livrable fictif après réclamation")
                order.get_by_label("Texte livrable 1").fill("# Rapport fictif\n## Résultat\nCorrection vérifiée après réclamation.")
                order.get_by_role("button",name="Soumettre livrable 1").click()
                revised=order.locator('[data-deliverable="3"]')
                expect(revised).to_have_attribute("data-verdict","pending")
                revised.get_by_label("Motif qualité 1").fill("Correction fictive vérifiée")
                page.once("dialog",lambda d:d.accept())
                revised.get_by_role("button",name="Valider livrable 3").click()
                expect(revised).to_have_attribute("data-verdict","approve")
                page.locator('[data-page="support"]').click()
                expect(support.locator("[data-support-delivered]")).to_have_attribute("data-deliverable-id","2")
                support.get_by_label("Motif révision support 1",exact=True).fill("Correction fictive livrée")
                page.once("dialog",lambda d:d.accept())
                support.get_by_role("button",name="Simuler redélivrance 1",exact=True).click()
                expect(support.locator("[data-support-delivered]")).to_have_attribute("data-deliverable-id","3")
                expect(support.locator("[data-support-feedback]")).to_have_count(0)
                expect(ticket).to_have_attribute("data-ticket-state","closed")
                page.locator('[data-page="billing"]').click()
                page.get_by_role("button",name="Actualiser les indicateurs commerciaux",exact=True).click()
                expect(page.locator('[data-demo-satisfaction]')).to_have_attribute("data-demo-satisfaction","")
                expect(page.locator('[data-indicator="net"]')).to_have_attribute("data-value","300")
                page.locator('[data-page="support"]').click()
                expect(support.locator("[data-support-delivered]")).to_have_attribute("data-deliverable-id","3")
                support.get_by_label("Retour client fictif 1",exact=True).fill("Correction fictive acceptée")
                support.get_by_label("Motif révision support 1",exact=True).fill("Retour après redélivrance")
                page.once("dialog",lambda d:d.accept())
                support.get_by_role("button",name="Satisfait 1",exact=True).click()
                expect(support.locator('[data-support-feedback="1"]')).to_be_visible()
                expect(ticket).to_have_attribute("data-ticket-state","closed")
                support.get_by_text("Historique des révisions support",exact=True).click()
                expect(support.get_by_text("2 · redelivery · Correction fictive livrée",exact=True)).to_be_visible()
                expect(support.get_by_text("3 · feedback · Retour après redélivrance",exact=True)).to_be_visible()
                page.screenshot(path=str(out / "support-redelivery-demo-1440.png"),animations="disabled")
                page.locator('[data-page="billing"]').click()
                page.get_by_role("button",name="Actualiser les indicateurs commerciaux",exact=True).click()
                expect(page.locator('[data-demo-satisfaction]')).to_have_attribute("data-demo-satisfaction","10000")
                expect(page.locator('[data-indicator="net"]')).to_have_attribute("data-value","300")
                with page.expect_download() as downloaded:
                    page.get_by_role("button",name="Exporter indicateurs JSON",exact=True).click()
                mvp=out/"mvp-indicateurs-demo.json"
                downloaded.value.save_as(mvp)
                mvp_data=json.loads(mvp.read_text(encoding="utf-8"))
                assert mvp_data["support"]["satisfaction_demo_bps"]==10000
                assert mvp_data["finance"]["net_received_cents"]==300
                assert mvp_data["availability"]["customer_satisfaction_bps"] is None
                expect(page.get_by_label("État facturation")).to_contain_text("Opération fictive enregistrée")
                live=DB(cfg.db_path)
                try:
                    assert live.one("SELECT 1 FROM sqlite_master WHERE name='crm_support_deliveries'") is None
                    assert live.one("SELECT count(*) FROM sales")[0]==0
                finally: live.conn.close()
                page.locator('[data-page="marketing"]').click()
                expect(page.get_by_label("État marketing")).to_have_text("Données fictives uniquement.")
                for label,value in (("Nom marque","Marque Chromium fictive"),("Positionnement marque","Service fictif"),("Ton marque","Clair")):
                    page.get_by_label(label,exact=True).fill(value)
                page.once("dialog",lambda d:d.accept())
                page.get_by_role("button",name="Enregistrer marque fictive",exact=True).click()
                brand=page.locator('[data-marketing-kind="brand"]')
                expect(brand).to_have_attribute("data-marketing-state","draft")
                page.once("dialog",lambda d:d.accept())
                brand.get_by_role("button",name="Préparer marque",exact=True).click()
                expect(brand).to_have_attribute("data-marketing-state","prepared")
                for label,value in (("Nom campagne","Campagne Chromium fictive"),("Objectif campagne","Préparer localement"),("Début campagne","2026-11-01"),("Fin campagne","2026-12-31"),("Tag CRM campagne","demo")):
                    page.get_by_label(label,exact=True).fill(value)
                page.once("dialog",lambda d:d.accept())
                page.get_by_role("button",name="Enregistrer campagne fictive",exact=True).click()
                campaign=page.locator('[data-marketing-kind="campaign"]')
                expect(campaign).to_have_attribute("data-marketing-state","draft")
                page.once("dialog",lambda d:d.accept())
                campaign.get_by_role("button",name="Préparer campagne",exact=True).click()
                expect(campaign).to_have_attribute("data-marketing-state","prepared")
                expect(campaign.locator('[data-audience-evidence="declared_only"]')).to_contain_text("non vérifié juridiquement")
                for label,value in (("Titre éditorial","Contenu Chromium fictif"),("Brief éditorial","Brief sans publication"),("Date éditoriale","2026-12-01")):
                    page.get_by_label(label,exact=True).fill(value)
                page.once("dialog",lambda d:d.accept())
                page.get_by_role("button",name="Enregistrer contenu éditorial fictive",exact=True).click()
                item=page.locator('[data-marketing-kind="item"]')
                expect(item).to_have_attribute("data-marketing-state","draft")
                page.once("dialog",lambda d:d.accept())
                item.get_by_role("button",name="Préparer contenu éditorial",exact=True).click()
                expect(item).to_have_attribute("data-marketing-state","prepared")
                item.get_by_role("button",name="Historique contenu éditorial",exact=True).click()
                expect(item.get_by_text("v2 · Préparé (local)",exact=False)).to_be_visible()
                item.get_by_label("Texte éditorial fictif",exact=True).fill("Texte fictif validé sans publication.")
                page.once("dialog",lambda d:d.accept())
                item.get_by_role("button",name="Enregistrer texte fictif",exact=True).click()
                expect(item.locator("[data-content-state]")).to_have_attribute("data-content-state","draft")
                item.get_by_label("Motif décision éditoriale",exact=True).fill("Validation locale fictive")
                page.once("dialog",lambda d:d.accept())
                item.get_by_role("button",name="Approuver texte local",exact=True).click()
                expect(item.locator("[data-content-state]")).to_have_attribute("data-content-state","approved")
                item.get_by_role("button",name="Prévisualiser dossier transfert",exact=True).click()
                dossier=item.get_by_label("Dossier transfert marketing")
                expect(dossier).to_contain_text('"authorization": false')
                transfer=json.loads(dossier.inner_text())
                assert transfer["external_effect"] is False and transfer["media_references"]==[] and transfer["automation_receipts"]==[]
                (out/"marketing-transfer-demo.json").write_text(json.dumps(transfer,ensure_ascii=False,indent=2),encoding="utf-8")
                page.get_by_label("Début filtre calendrier",exact=True).fill("2026-12-01")
                page.get_by_label("Fin filtre calendrier",exact=True).fill("2026-12-01")
                page.get_by_role("button",name="Filtrer calendrier",exact=True).click()
                expect(page.locator("[data-calendar-count]")).to_have_attribute("data-calendar-count","1")
                page.screenshot(path=str(out / "marketing-demo-1440.png"),animations="disabled",full_page=True)
                for width in (375,768):
                    page.set_viewport_size({"width":width,"height":1000})
                    expect(item.get_by_label("Texte éditorial fictif",exact=True)).to_be_visible()
                    item.screenshot(path=str(out / f"marketing-content-{width}.png"),animations="disabled")
                page.set_viewport_size({"width":1440,"height":1000})
                for channel in ("video","web","social"):
                    name="Canal fictif "+channel
                    for label,value in (("Nom campagne",name),("Objectif campagne","Préparation sans publication"),("Début campagne","2026-11-01"),("Fin campagne","2026-12-31"),("Tag CRM campagne","demo")):
                        page.get_by_label(label,exact=True).fill(value)
                    page.get_by_label("Canal campagne",exact=True).select_option(channel)
                    page.once("dialog",lambda d:d.accept())
                    page.get_by_role("button",name="Enregistrer campagne fictive",exact=True).click()
                    card=page.locator('[data-marketing-kind="campaign"]').filter(has=page.get_by_text(name,exact=True))
                    expect(card.locator('[data-audience-evidence="unsupported_channel"]')).to_contain_text("Déclarations CRM indisponibles pour ce canal")
                    expect(card).to_contain_text("Aucun droit d’envoi ni de publication.")
                    card.screenshot(path=str(out / ("marketing-audience-"+channel+".png")),animations="disabled")
                live=DB(cfg.db_path)
                try:
                    assert live.one("SELECT 1 FROM sqlite_master WHERE name='crm_marketing_brands'") is None
                    assert live.one("SELECT count(*) FROM sales")[0]==0
                finally:live.conn.close()
                for key, title in (("sales", "Clients et commandes"), ("studio", "Studio vidéo"),
                                   ("maintenance", "Maintenance"), ("local-ai", "IA locales"), ("settings", "Paramètres"),
                                   ("objectives", "Objectifs")):
                    page.locator(f'[data-page="{key}"]').click()
                    expect(page.locator("#worktitle")).to_have_text(title)
                    expect(page.locator("#workbody")).not_to_contain_text("Chargement…")
                page.locator('[data-page="integrations"]').click()
                expect(page.locator("#workbody")).to_contain_text("Fournisseur de voix par défaut")
                expect(page.locator("#workbody")).to_contain_text("Clé absente")
                page.get_by_role("button", name="Tester la connexion ElevenLabs").click()
                expect(page.locator("#workbody")).to_contain_text("ELEVENLABS_API_KEY absente")
                page.screenshot(path=str(out / "integrations-1440.png"), animations="disabled")
                page.get_by_role("button", name="Configurer les voix").click()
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
                expect(page.locator("#workbody")).to_contain_text("Réglages enregistrés")
                saved = json.loads((Path(tmp) / "config.json").read_text(encoding="utf-8"))["video"]["channels"]["demo-fr"]
                assert saved["voice"] == "cedar" and saved["cadence_per_week"] == 3
                assert saved["active"] is False
                page.screenshot(path=str(out / "studio-reglages-1440.png"), animations="disabled")
                page.get_by_label("Fournisseur de voix").select_option("elevenlabs")
                page.get_by_role("button", name="Charger les voix").click()
                expect(page.locator("#workbody")).to_contain_text("ELEVENLABS_API_KEY")
                expect(page.get_by_role("button", name="Enregistrer les réglages")).to_be_disabled()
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
                    page.locator("#navtoggle").click()
                    page.locator('[data-page="crm"]').click()
                    expect(page.locator("#workbody")).to_contain_text("Entreprise fictive")
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Débordement CRM"
                    page.screenshot(path=str(out / f"crm-demo-{width}.png"), animations="disabled")
                    page.locator("#navtoggle").click()
                    page.locator('[data-page="pipeline"]').click()
                    expect(page.get_by_label("État pipeline")).to_contain_text("Données fictives")
                    expect(page.locator('[data-pipeline-opportunity="1"]')).to_have_count(1)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Débordement pipeline"
                    page.screenshot(path=str(out / f"pipeline-demo-{width}.png"), animations="disabled")
                    page.locator("#navtoggle").click()
                    page.locator('[data-page="billing"]').click()
                    expect(page.get_by_label("État facturation")).to_contain_text("Données fictives")
                    page.get_by_role("button",name="Actualiser les indicateurs commerciaux",exact=True).click()
                    expect(page.locator('[data-indicator="net"]')).to_have_attribute("data-value","300")
                    expect(page.locator("[data-order-cohort-count]")).to_have_attribute("data-order-cohort-count","1")
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Débordement indicateurs"
                    panel=page.get_by_label("Indicateurs commerciaux",exact=True)
                    assert panel.locator(".indicator-table").count()==8
                    # A zero page overflow check alone allowed unreadable columns.
                    # Verify every visible value has a readable labelled row.
                    assert panel.locator(".indicator-table tbody td:not(.empty)").evaluate_all("""cells=>cells.every(c=>{
                        const l=c.querySelector('.indicator-cell-label'),v=c.querySelector('.indicator-cell-value');
                        if(!l||!v||getComputedStyle(c).display!=='grid'||getComputedStyle(l).display==='none')return false;
                        const a=l.getBoundingClientRect(),b=v.getBoundingClientRect();
                        return a.width>=90&&b.width>=90&&a.right<=b.left&&l.scrollWidth<=l.clientWidth+1&&v.scrollWidth<=v.clientWidth+1;
                    })"""), "Cellules indicateurs mobiles fragmentées ou masquées"
                    expect(panel.locator('[data-period-metric="net_received_cents"] .indicator-cell-value')).to_have_text("3,00 €")
                    panel.screenshot(path=str(out / f"business-indicators-complet-{width}.png"),animations="disabled")
                    page.locator("#navtoggle").click()
                    page.locator('[data-page="support"]').click()
                    expect(support.locator("[data-support-delivered]")).to_have_attribute("data-deliverable-id","3")
                    expect(support.locator('[data-support-feedback="1"]')).to_be_visible()
                    expect(support.locator(".support-field")).to_have_count(4)
                    assert support.locator(".support-field").evaluate_all("""fields=>fields.every(f=>{
                        const l=f.querySelector('span'),i=f.querySelector('input');
                        return !!l&&!!i&&l.getBoundingClientRect().height>0&&i.getBoundingClientRect().height>=40&&
                            l.textContent===i.getAttribute('aria-label')&&f.scrollWidth<=f.clientWidth+1;
                    })"""),"Champs support non identifiables ou débordants"
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"),"Débordement support"
                    support.screenshot(path=str(out / f"support-demo-{width}.png"),animations="disabled")
                    page.locator("#navtoggle").click()
                    page.locator('[data-page="home"]').click()
                    expect(page.locator("#toast")).not_to_be_visible()
                    page.screenshot(path=str(out / f"cockpit-{width}.png"), animations="disabled")
                    page.screenshot(path=str(out / f"cockpit-{width}-complet.png"), full_page=True, animations="disabled")
                assert not errors, f"Exceptions JavaScript : {errors}"
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
