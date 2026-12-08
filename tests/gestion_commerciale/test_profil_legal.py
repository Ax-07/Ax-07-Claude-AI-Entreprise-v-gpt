"""Profil légal (Paramètres) : validation, éléments manquants, mentions des devis et factures."""
import json
import unittest

from ai_studio.business import legal_profile as lp
from test_server import ServerBase

COMPLET = {**lp.DEFAULTS, "name": "Jean Dupont", "siret": "12345678900012", "address": "1 rue de Paris, 75001 Paris",
           "email": "contact@exemple.fr", "clientele": "mixte", "mediator": "Médiateur Exemple",
           "mediator_url": "https://mediateur.exemple.fr"}


class Regles(unittest.TestCase):
    def test_profil_vide_liste_ce_qui_manque(self):
        gaps = lp.missing(dict(lp.DEFAULTS))
        for label in ("nom et prénom", "SIREN ou SIRET", "adresse", "email de contact", "type de clientèle"):
            self.assertTrue(any(label in g for g in gaps), label)
        with self.assertRaisesRegex(ValueError, "incomplet"):
            lp.mentions(dict(lp.DEFAULTS), document="devis", client="pro")

    def test_mediateur_exige_avec_des_particuliers(self):
        legal = {**COMPLET, "mediator": ""}
        self.assertTrue(any("médiateur" in g for g in lp.missing(legal)))
        self.assertEqual(lp.missing({**legal, "clientele": "pro"}), [])

    def test_assujetti_exige_un_numero_de_tva(self):
        legal = {**COMPLET, "vat_exempt": False}
        self.assertIn("numéro de TVA intracommunautaire", lp.missing(legal))
        mentions = lp.mentions({**legal, "vat_number": "FR12123456789"}, document="facture", client="pro")
        self.assertIn("N° de TVA intracommunautaire : FR12123456789", mentions)
        self.assertNotIn(lp.VAT_MENTION, mentions)

    def test_mentions_devis_professionnel_en_franchise(self):
        m = lp.mentions(COMPLET, document="devis", client="pro")
        self.assertEqual(m[0], "Jean Dupont EI")
        self.assertIn("SIRET : 12345678900012", m)
        self.assertIn(lp.VAT_MENTION, m)
        self.assertTrue(any("valable 30 jours" in x for x in m))
        self.assertTrue(any("40 €" in x for x in m))
        self.assertFalse(any("médiateur" in x for x in m))
        self.assertFalse(any("Escompte" in x for x in m))          # escompte : factures seulement

    def test_mentions_facture_particulier(self):
        m = lp.mentions(COMPLET, document="facture", client="particulier")
        self.assertTrue(any("médiateur de la consommation : Médiateur Exemple (https://mediateur.exemple.fr)" in x for x in m))
        self.assertFalse(any("40 €" in x for x in m))
        self.assertFalse(any("valable" in x for x in m))

    def test_client_hors_clientele_declaree(self):
        with self.assertRaisesRegex(ValueError, "hors de la clientèle"):
            lp.mentions({**COMPLET, "clientele": "pro"}, document="devis", client="particulier")

    def test_validation(self):
        self.assertEqual(lp.validate({"siret": "123 456 789 00012"})["siret"], "12345678900012")
        self.assertEqual(lp.validate({"vat_number": "fr 12 123456789"})["vat_number"], "FR12123456789")
        for bad in ({"siret": "123"}, {"inconnu": 1}, {"clientele": "tous"}, {"payment_days": 90},
                    {"vat_exempt": "oui"}, {"email": "pas-un-email"}, {"mediator_url": "http://x.fr"}, {}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                lp.validate(bad)


class ReglageDepuisParametres(ServerBase):
    def post(self, body, origin=True):
        headers = {"X-AI-Studio": "1"}
        if origin:
            headers["Origin"] = f"http://127.0.0.1:{self.port}"
        return self.req("POST", "/api/settings/company", body, headers)

    def test_lecture_et_enregistrement(self):
        self.assertEqual(self.req("GET", "/api/settings/company", session=False)[0], 401)
        status, data, _ = self.req("GET", "/api/settings/company")
        self.assertEqual(status, 200)
        self.assertFalse(data["ready"])
        cfg_file = self.cfg.root / "config.json"
        cfg_file.write_text(json.dumps({"provider": "openai", "company": {"name": "Mon studio"}}), encoding="utf-8")
        self.assertEqual(self.post({"name": "X"}, origin=False)[0], 403)
        self.assertEqual(self.post({"siret": "12"})[0], 400)
        changes = {k: COMPLET[k] for k in ("name", "siret", "address", "email", "clientele", "mediator")}
        status, data, _ = self.post(changes)
        self.assertEqual(status, 200, data)
        self.assertTrue(data["ready"], data["missing"])
        saved = json.loads(cfg_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["provider"], "openai")                      # reste du fichier conservé
        self.assertEqual(saved["company"]["name"], "Mon studio")
        self.assertEqual(saved["company"]["legal"]["siret"], "12345678900012")
        self.assertTrue(self.req("GET", "/api/settings/company")[1]["ready"])   # configuration en mémoire à jour
        self.assertFalse((self.cfg.root / "config.json.en-cours").exists())
