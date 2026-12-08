"""Montage → Centre de décisions (refonte du studio, étape 3b) : copie vérifiée, dossier juridique, droits, doublons."""
import hashlib
import io
import json
import tempfile
import unittest
import wave
from pathlib import Path

from ai_studio import legal, studio_publication as sp
from ai_studio.api.fichiers import video_preview
from ai_studio.config import load_config
from ai_studio.db import DB


def silence(seconds=2):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
        w.writeframes(b"\0\0" * 8000 * seconds)
    return buf.getvalue()


class PublicationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = load_config(Path(tmp.name))
        self.db = DB(self.cfg.db_path)
        self.addCleanup(self.db.conn.close)

    def export(self, license_status="owned", text=True):
        """Export « rendu » sans FFmpeg : job réel de la file, terminé avec un fichier fictif et son empreinte."""
        from ai_studio.studio import media
        from ai_studio.studio.render.jobs import Queue
        from ai_studio.studio.repository import EMPTY_LICENSE, Store
        store = Store(self.cfg)
        raw = silence()
        asset = media.import_stream(self.cfg, store, io.BytesIO(raw), "voix-off.wav", len(raw))
        if license_status != "unknown":
            store.set_license(asset["id"], {**EMPTY_LICENSE, "status": license_status, "holder": "Moi"}, EMPTY_LICENSE)
        project = store.create("Teaser fictif")
        tracks = [{"id": "1" * 32, "type": "audio", "name": "Audio 1", "locked": False, "muted": False, "hidden": False,
                   "clips": [{"id": "2" * 32, "asset_id": asset["id"], "start": 0, "source_in": 0,
                              "duration": asset["duration_ticks"]}]}]
        if text:
            tracks.append({"id": "3" * 32, "type": "text", "name": "Texte 1", "locked": False, "muted": False, "hidden": False,
                           "clips": [{"id": "4" * 32, "asset_id": None, "start": 0, "source_in": 0, "duration": 240000,
                                      "text": "Offre de lancement"}]})
        doc = dict(project["document"], schema_version=2, asset_ids=[asset["id"]], tracks=tracks)
        saved = store.change(project["id"], project["revision"], "save", doc)
        queue = Queue(store)
        job = queue.enqueue(project["id"], saved["revision"], "draft")
        queue.claim()
        folder = store.root / "exports" / job["id"]
        folder.mkdir()
        data = b"\x00\x00\x00\x18ftypmp42 montage fictif"
        (folder / "result.mp4").write_bytes(data)
        queue.finish(job["id"], result={"sha256": hashlib.sha256(data).hexdigest(), "size": len(data), "duration": 2.0,
                                        "filename": job["id"] + "/result.mp4"})
        self.store = store
        return job["id"], data

    def body(self, export_id, **extra):
        return {"export_id": export_id, "channel": "promo-fr", "title": "Mon teaser", "description": "Présentation.",
                "tags": "teaser, studio", "privacy": "unlisted", "confirm": True, **extra}

    def test_export_propose_au_centre_de_decisions(self):
        eid, data = self.export()
        r = sp.propose(self.cfg, self.db, self.body(eid))
        a = self.db.approval(r["approval_id"])
        self.assertEqual((a["agent"], a["action"], a["status"]), ("proprietaire", "youtube_upload", "pending"))
        p = json.loads(a["payload"])
        f = Path(p["file"])
        self.assertEqual(f, Path(self.cfg.data_dir) / "videos" / str(r["video_id"]) / "video.mp4")
        self.assertEqual(f.read_bytes(), data)
        self.assertEqual(p["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual((p["privacy"], p["tags"], p["montage_export"]), ("unlisted", ["teaser", "studio"], eid))
        self.assertIn("AI Enterprise Studio", p["description"])          # pied de description de la chaîne
        scenes = p["storyboard_snapshot"]["scenes"]
        self.assertEqual({s.get("texte_a_l_ecran") for s in scenes if s["type"] == "text"}, {"Offre de lancement"})
        self.assertEqual([s["licence"] for s in scenes if "media" in s], ["droits détenus"])
        v = self.db.one("SELECT * FROM videos WHERE id=?", (r["video_id"],))
        self.assertEqual((v["status"], v["slug"], v["approval_id"]), ("proposed", "montage-" + eid, r["approval_id"]))
        # Relecture juridique obligatoire, sur un dossier relisible ; aperçu exact pour le propriétaire.
        self.assertTrue(legal.needs_review(self.cfg, a))
        self.assertTrue(legal.material_supported(a))
        self.assertEqual(video_preview(self.cfg, self.db, r["approval_id"]), data)
        self.assertEqual(sp.status(self.db, [eid])[eid]["status"], "proposed")

    def test_pas_de_double_envoi_mais_renvoi_apres_refus(self):
        eid, _ = self.export()
        first = sp.propose(self.cfg, self.db, self.body(eid))
        with self.assertRaises(sp.Conflict):
            sp.propose(self.cfg, self.db, self.body(eid))
        self.db.run("UPDATE videos SET status='rejected' WHERE id=?", (first["video_id"],))
        second = sp.propose(self.cfg, self.db, self.body(eid, title="Mon teaser v2"))
        self.assertNotEqual(first["video_id"], second["video_id"])

    def test_droits_non_declares_refuses(self):
        eid, _ = self.export(license_status="unknown")
        with self.assertRaisesRegex(ValueError, "voix-off.wav"):
            sp.propose(self.cfg, self.db, self.body(eid))
        self.assertIsNone(self.db.one("SELECT id FROM videos"))

    def test_fichier_modifie_depuis_le_rendu(self):
        eid, _ = self.export()
        (self.store.root / "exports" / eid / "result.mp4").write_bytes(b"autre contenu")
        with self.assertRaises(sp.Conflict):
            sp.propose(self.cfg, self.db, self.body(eid))
        self.assertEqual(self.db.q("SELECT id FROM approvals"), [])

    def test_parametres_controles(self):
        eid, _ = self.export(text=False)
        for change in ({"confirm": False}, {"privacy": "secret"}, {"title": ""}, {"title": "<b>x</b>"},
                       {"channel": "inconnue"}, {"tags": ["x"] * 31}, {"export_id": "../../etc"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                sp.propose(self.cfg, self.db, {**self.body(eid), **change})
        with self.assertRaises(ValueError):
            sp.propose(self.cfg, self.db, {**self.body(eid), "file": "/tmp/x.mp4"})
        self.assertEqual(self.db.q("SELECT id FROM approvals"), [])

    def test_avis_juridique_sur_demande_du_proprietaire(self):
        """« corrections » ne renvoie pas la demande à un agent inexistant : elle arrive bloquée au propriétaire."""
        eid, _ = self.export()
        r = sp.propose(self.cfg, self.db, self.body(eid))
        self.db.set_approval(r["approval_id"], status="review")
        result = legal._apply_verdict(self.cfg, self.db, self.db.approval(r["approval_id"]), "corrections", "Ajouter la mention.")
        a = self.db.approval(r["approval_id"])
        self.assertEqual((a["status"], a["legal_block"]), ("pending", 1))
        self.assertIn("ta demande", a["review"])
        self.assertIn("transmise au propriétaire", result)
        self.assertIsNone(self.db.one("SELECT id FROM tasks WHERE agent='proprietaire'"))

    def test_route_status_et_actions_inconnues(self):
        eid, _ = self.export(text=False)
        self.assertEqual(sp.handle(self.cfg, self.db, {"action": "status", "exports": [eid, "x"]}), {})
        with self.assertRaises(ValueError):
            sp.handle(self.cfg, self.db, {"action": "publish"})


if __name__ == "__main__":
    unittest.main()
