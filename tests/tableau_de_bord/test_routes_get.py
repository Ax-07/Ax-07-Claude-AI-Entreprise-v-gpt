"""Table des routes GET propriétaire (plan d'audit, étape 3) : motifs, formes de réponse, routes joignables."""
from ai_studio.server import GET_ROUTES, GetRoute
from test_server import ServerBase

# Chemins concrets pour les motifs paramétrés ; video/voices interroge un fournisseur : non appelée ici.
EXAMPLES = {"missions/<nom>/<nom>": "missions/objectif/1", "video/sample/<nom>": "video/sample/essai.mp3",
            "approvals/<id>/livrable/<reste>": "approvals/1/livrable/index.html"}
NOT_CALLED = {"video/voices"}


class RoutesGet(ServerBase):
    def test_table(self):
        patterns = ["/".join(r.pattern) for r in GET_ROUTES]
        self.assertEqual(len(patterns), len(set(patterns)), "route déclarée deux fois")
        self.assertEqual({r.kind for r in GET_ROUTES}, {"json", "preview", "download"})
        with self.assertRaises(ValueError):
            GetRoute("x", None, "html")

    def test_correspondance(self):
        livrable = GetRoute("approvals/<id>/livrable/<reste>", None)
        self.assertEqual(livrable.match(["approvals", "4", "livrable"]), [4, ""])
        self.assertEqual(livrable.match(["approvals", "4", "livrable", "site", "index.html"]), [4, "site/index.html"])
        self.assertIsNone(livrable.match(["approvals", "x", "livrable"]))
        self.assertIsNone(livrable.match(["approvals", "4"]))
        self.assertEqual(GetRoute("missions/<nom>/<nom>", None).match(["missions", "objectif", "3"]), ["objectif", "3"])

    def test_chaque_route_est_joignable(self):
        for route in GET_ROUTES:
            pattern = "/".join(route.pattern)
            if pattern in NOT_CALLED:
                continue
            path = "/api/" + EXAMPLES.get(pattern, pattern.replace("<id>", "1"))
            status, body, _ = self.req("GET", path)
            with self.subTest(path=path, status=status):
                self.assertNotEqual(body, {"error": "Route inconnue"})
                self.assertNotEqual(status, 500, body)

    def test_inconnues(self):
        for path in ("/api/nulle-part", "/api/missions/autre/1", "/api/missions/objectif/x", "/api/tasks/x",
                     "/api/approvals/1/autre"):
            status, body, _ = self.req("GET", path)
            self.assertEqual((status, body), (404, {"error": "Route inconnue"}), path)
