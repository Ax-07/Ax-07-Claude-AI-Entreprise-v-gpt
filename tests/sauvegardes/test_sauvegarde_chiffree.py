"""Copie externe chiffrée des sauvegardes (ADR-018) : AES-256-GCM par blocs, clé scrypt, BACKUP_PASSPHRASE."""
import os
import unittest.mock
from pathlib import Path

from ai_studio import backup
from ai_studio import backup_crypto as bc
from test_core import Base

SECRET = "phrase de test assez longue"
try:                                     # la CI rejoue ce fichier après installation de cryptography
    import cryptography.hazmat.primitives.ciphers.aead  # noqa: F401
    HAVE_CRYPTO = True
except ImportError:
    HAVE_CRYPTO = False


class SansModule(Base):
    def test_copie_refusee_sans_cryptography(self):
        """Sans le module, aucune copie n'est faite (jamais en clair par défaut) et l'accueil le dit."""
        self.cfg.data["backup"].update(external_dir=str(self.dir / "cle-usb"))
        with unittest.mock.patch.dict(os.environ, {"BACKUP_PASSPHRASE": SECRET}), \
                unittest.mock.patch.dict("sys.modules", {"cryptography.hazmat.primitives.ciphers.aead": None}):
            self.assertIn("cryptography absent", backup.external_problem(self.cfg))
            with self.assertRaisesRegex(backup.BackupError, "non chiffrable"):
                backup.copy_external(self.cfg, backup.make_backup(self.cfg, self.db, "a"))
        self.assertFalse((self.dir / "cle-usb").exists())


class Chiffrement(Base):
    def setUp(self):
        super().setUp()
        env = unittest.mock.patch.dict(os.environ, {"BACKUP_PASSPHRASE": SECRET})
        env.start()
        self.addCleanup(env.stop)
        self.ext = self.dir / "cle-usb"
        self.cfg.data["backup"].update(external_dir=str(self.ext), keep=2)

    def sans_module(self):
        """Python sans cryptography (tests du socle, avant son installation) : la copie est refusée, rien n'est écrit."""
        self.assertIn("cryptography absent", backup.external_problem(self.cfg))
        with self.assertRaisesRegex(backup.BackupError, "non chiffrable"):
            backup.copy_external(self.cfg, backup.make_backup(self.cfg, self.db, "a"))
        self.assertFalse(self.ext.exists())

    def test_aller_retour_par_blocs_et_alterations(self):
        if not HAVE_CRYPTO:
            return self.sans_module()
        src = self.dir / "clair.bin"
        src.write_bytes(os.urandom(bc.CHUNK * 2 + 123))
        enc, out = self.dir / "c.aesbak", self.dir / "retour.bin"
        plain = bc.encrypt_file(src, enc, SECRET)
        self.assertEqual(bc.decrypt_file(enc, out, SECRET), plain)
        self.assertEqual(out.read_bytes(), src.read_bytes())
        self.assertNotIn(src.read_bytes()[:64], enc.read_bytes())
        with self.assertRaisesRegex(bc.CryptoError, "incorrecte ou sauvegarde modifiée"):
            bc.decrypt_file(enc, None, "une autre phrase longue")
        data = enc.read_bytes()
        for label, altered in (("bit modifié", data[:200] + bytes([data[200] ^ 1]) + data[201:]),
                               ("dernier bloc retiré", data[:bc.HEADER + 2 * (4 + bc.CHUNK + 16)]),
                               ("octets en trop", data + b"x"),
                               ("en-tête inconnu", b"X" + data[1:])):
            with self.subTest(label):
                bad = self.dir / "alteree.aesbak"
                bad.write_bytes(altered)
                with self.assertRaises(bc.CryptoError):
                    bc.decrypt_file(bad, None, SECRET)
        empty = self.dir / "vide"
        empty.write_bytes(b"")
        bc.encrypt_file(empty, enc, SECRET)
        self.assertEqual(bc.decrypt_file(enc, None, SECRET), plain_empty := bc.hashlib.sha256(b"").hexdigest())
        self.assertTrue(plain_empty)

    def test_phrase_secrete_exigee(self):
        if not HAVE_CRYPTO:
            return self.sans_module()
        with unittest.mock.patch.dict(os.environ, {"BACKUP_PASSPHRASE": ""}):
            self.assertIn("BACKUP_PASSPHRASE", backup.external_problem(self.cfg))
            with self.assertRaisesRegex(backup.BackupError, "non chiffrable"):
                backup.copy_external(self.cfg, backup.make_backup(self.cfg, self.db, "a"))
        with unittest.mock.patch.dict(os.environ, {"BACKUP_PASSPHRASE": "courte"}):
            self.assertIn("trop courte", backup.external_problem(self.cfg))
        self.assertIsNone(backup.external_problem(self.cfg))
        self.assertFalse(self.ext.exists(), "rien n'est copié sans chiffrement")

    def test_copie_externe_chiffree_retention_et_restauration(self):
        if not HAVE_CRYPTO:
            return self.sans_module()
        self.db.add_objective("Objectif à retrouver")
        copies = [backup.copy_external(self.cfg, backup.make_backup(self.cfg, self.db, n)) for n in ("a", "b", "c")]
        root = self.ext / "AI-Enterprise-Studio-chiffre"
        self.assertEqual(sorted(p.name for p in root.iterdir()), ["b.aesbak", "c.aesbak"])     # keep=2
        self.assertEqual(copies[-1], root / "c.aesbak")
        self.assertFalse((self.ext / "AI-Enterprise-Studio").exists())
        self.assertFalse(list(backup._crypto_workdir(self.cfg).glob("*")), "aucune archive en clair laissée")
        with self.assertRaisesRegex(backup.BackupError, "Nom de sauvegarde invalide|existe déjà"):
            backup.restore_external(self.cfg, copies[-1])                    # « c » existe en local
        lost = self.dir / "c-copie.aesbak"
        lost.write_bytes(copies[-1].read_bytes())
        dest = backup.restore_external(self.cfg, lost)
        self.assertEqual(dest, backup.backup_dir(self.cfg) / "c-copie")
        self.assertEqual(backup.verify(self.cfg, "c-copie"), [])
        self.assertIn("c-copie", [b["name"] for b in backup.list_backups(self.cfg)])
        with self.assertRaisesRegex(backup.BackupError, ".aesbak attendu"):
            backup.restore_external(self.cfg, self.dir / "c-copie.zip")

    def test_extraction_refuse_les_chemins_hors_dossier(self):
        if not HAVE_CRYPTO:
            return self.sans_module()
        import zipfile
        z = self.dir / "piege.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("../evade.txt", "x")
        enc = self.dir / "piege.aesbak"
        bc.encrypt_file(z, enc, SECRET)
        with self.assertRaisesRegex(bc.CryptoError, "Chemin interdit"):
            bc.decrypt_tree(enc, self.dir / "piege", self.dir / "travail", SECRET)
        self.assertFalse((self.dir / "evade.txt").exists())
        self.assertFalse((self.dir / "piege").exists())

    def test_tableau_de_bord_et_mode_en_clair(self):
        if not HAVE_CRYPTO:
            return self.sans_module()
        from ai_studio.server import _backup_external_problem
        self.assertIsNone(_backup_external_problem(self.cfg))
        with unittest.mock.patch.dict(os.environ, {"BACKUP_PASSPHRASE": ""}):
            self.assertIn("BACKUP_PASSPHRASE", _backup_external_problem(self.cfg))
            self.cfg.data["backup"]["external_encrypt"] = False                 # choix explicite : en clair
            self.assertIsNone(_backup_external_problem(self.cfg))
            self.assertEqual(backup.external_root(self.cfg), Path(self.ext) / "AI-Enterprise-Studio")
