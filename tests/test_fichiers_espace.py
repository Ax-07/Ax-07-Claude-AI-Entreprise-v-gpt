"""Liste des fichiers de l'espace de travail (audit, constat 9) : plus récents d'abord, plafond, liens ignorés."""
import os
import time

from ai_studio.server import files
from test_core import Base


class FichiersEspace(Base):
    def test_plus_recents_plafond_et_sous_dossiers(self):
        ws = self.cfg.workspace
        (ws / "a" / "b").mkdir(parents=True, exist_ok=True)
        now = time.time()
        for i in range(12):
            f = ws / ("a/b" if i % 2 else "a") / f"f{i:02d}.txt"
            f.write_text(str(i), encoding="utf-8")
            os.utime(f, (now - 100 + i, now - 100 + i))
        out = files(self.cfg, self.db, limit=5)
        self.assertEqual([x["path"] for x in out], ["a/b/f11.txt", "a/f10.txt", "a/b/f09.txt", "a/f08.txt", "a/b/f07.txt"])
        self.assertEqual(out[0]["size"], 2)
        self.assertTrue(out[0]["modified"].endswith("+00:00"))
        self.assertEqual(len(files(self.cfg, self.db)), len(list(p for p in ws.rglob("*") if p.is_file())))

    def test_dossier_lie_non_parcouru(self):
        outside = self.dir / "dehors"
        outside.mkdir()
        (outside / "secret.txt").write_text("x", encoding="utf-8")
        self.cfg.workspace.mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(outside, self.cfg.workspace / "lien", target_is_directory=True)
        except OSError:                       # Windows sans droit de lien : rien à vérifier de plus
            return
        self.assertNotIn("lien/secret.txt", [x["path"] for x in files(self.cfg, self.db)])
