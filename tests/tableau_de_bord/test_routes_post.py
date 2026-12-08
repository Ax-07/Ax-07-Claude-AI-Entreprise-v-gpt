"""Table des routes POST propriétaire : Origin exacte par défaut, exceptions historiques nommées."""
from ai_studio.server import POST_ROUTES, PostRoute
from test_server import ServerBase

# Routes historiques sans Origin exacte (contrôles communs seulement). Ajouter une route ici demande une
# raison : toute nouvelle route doit garder l'Origin exacte par défaut.
LEGACY = {
    "approvals/<id>", "approvals/<id>/resolve", "objectives", "map", "chat", "missions/<nom>/<nom>",
    "video/sample", "video/channel/<nom>", "video/captures", "agent-rules/<id>/remove", "chat/threads",
    "objectives/<id>", "tasks/<id>/retry",
}


class RoutesPost(ServerBase):
    def test_origin_exacte_par_defaut(self):
        self.assertTrue(PostRoute("x", None).exact_origin)
        relaxed = {"/".join(r.pattern) for r in POST_ROUTES if not r.exact_origin}
        self.assertEqual(relaxed, LEGACY)
        patterns = ["/".join(r.pattern) for r in POST_ROUTES]
        self.assertEqual(len(patterns), len(set(patterns)), "route déclarée deux fois")

    def test_correspondance(self):
        route = PostRoute("tasks/<id>/execute-text", None)
        self.assertEqual(route.match(["tasks", "12", "execute-text"]), [12])
        self.assertIsNone(route.match(["tasks", "x", "execute-text"]))
        self.assertIsNone(route.match(["tasks", "12"]))
        self.assertEqual(PostRoute("video/channel/<nom>", None).match(["video", "channel", "demo-fr"]), ["demo-fr"])

    def test_chaque_route_stricte_refuse_sans_origin(self):
        for route in POST_ROUTES:
            if not route.exact_origin:
                continue
            # Le mode « texte sélectionné » n'ouvre que ses propres routes : activé pour elles seules.
            self.cfg.data["runtime"]["selected_text_enabled"] = route.flag == "selected_text_enabled"
            path = "/api/" + "/".join("1" if p == "<id>" else p for p in route.pattern)
            status, body, _ = self.req("POST", path, {}, {"X-AI-Studio": "1"})
            self.assertEqual((status, body), (403, {"error": "Origine explicite requise"}), path)

    def test_route_desactivee_et_inconnue(self):
        status, body, _ = self.req("POST", "/api/tasks", {}, {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual((status, body), (404, {"error": "Route inconnue"}))
        for path in ("/api/missions/autre/1", "/api/missions/objectif/x", "/api/nulle-part"):
            self.assertEqual(self.post(path, {})[0], 404, path)
