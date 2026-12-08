"""Clip Creative dans un projet de montage sans mission ni commande (périmètre libre, 08/12/2026).

Même fixture que les recettes B1 : fournisseur fictif « demo », vrais octets, aucun réseau.
"""
from copy import deepcopy

from outils.recettes import recette_integration_b as recette_b
from outils.recettes.recette_integration_b2 import draft_body
from ai_studio.multimedia.contracts import Conflict
from ai_studio.multimedia.source_authorization import FREE_SCOPE, revoke_source
from ai_studio.studio.creative_draft import save_creative_draft
from ai_studio.studio.mission import bind_owner
from ai_studio.studio.models import StudioError
from ai_studio.studio.provenance import history
from ai_studio.studio.repository import EMPTY_LICENSE


PNG = recette_b.PNG


# La classe de la recette est référencée par son module : importée sous son nom, unittest la rejouerait ici.
class CreativeProjetLibreTest(recette_b.NativeB):
    def setUp(self):
        super().setUp()
        # Projet ordinaire, sans rattachement : c'est le cas de tous les projets créés dans le studio.
        self.bound_pid = self.pid
        self.project = self.store.create("Montage libre")
        self.pid = self.project["id"]

    def draft(self, body):
        return save_creative_draft(self.cfg, self.store, self.db, self.repo, session=self.session, **body)

    def test_clip_importe_et_utilise_sans_mission(self):
        ref = self.done("libre", PNG)
        receipt = self.consent(ref)
        self.assertEqual(receipt["binding"], FREE_SCOPE)
        self.assertEqual(receipt["project_id"], self.pid)
        self.assertFalse(receipt["rights_granted"])
        result = self.transfer(ref)
        asset = result["asset"]
        self.assertEqual(asset["license"], EMPTY_LICENSE)
        self.assertFalse(result["rights_granted"])
        saved = self.draft(draft_body(self.project, asset))
        self.assertEqual(saved["revision"], 2)

    def test_revocation_toujours_restrictive(self):
        ref = self.done("libre-revoque", PNG)
        self.consent(ref)
        asset = self.transfer(ref)["asset"]
        revoke_source(self.cfg, self.db, ref, expected_version=1, session=self.session, confirmed=True)
        with self.assertRaises((Conflict, StudioError)):
            self.draft(draft_body(self.project, asset))
        with self.store.transaction() as conn:
            self.assertEqual(history(conn, asset["id"])["versions"][-1]["license"]["status"], "unknown")

    def test_rattachement_ulterieur_change_le_perimetre(self):
        ref = self.done("libre-puis-mission", PNG)
        self.consent(ref)
        asset = self.transfer(ref)["asset"]
        objective = self.db.add_objective("Mission ajoutée après coup")
        bind_owner(self.cfg, self.store, self.db, self.pid, objective, confirmed=True)
        body = draft_body(self.project, asset)
        with self.assertRaises((Conflict, StudioError)):
            self.draft(body)
        self.assertEqual(self.store.get(self.pid)["revision"], 1)

    def test_projet_archive_refuse(self):
        ref = self.done("libre-archive", PNG)
        doc = deepcopy(self.project["document"])
        doc["archived"] = True
        self.store.change(self.pid, self.project["revision"], "save", doc)
        with self.assertRaises(Conflict):
            self.consent(ref)


# Seules les vérifications ci-dessus appartiennent à ce fichier : les cas hérités de la recette B1 y sont
# rejoués par outils/recettes/recette_integration_b.py, pas ici.
for _name in dir(recette_b.NativeB):
    if _name.startswith("test_") and _name not in vars(CreativeProjetLibreTest):
        setattr(CreativeProjetLibreTest, _name, None)
