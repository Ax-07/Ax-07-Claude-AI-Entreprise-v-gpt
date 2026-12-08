"""Recette individuelle locale : profil neuf privé, fournisseur fictif, zéro réseau sortant Python.

Ne jamais utiliser les clés, la configuration ou les données de l'installation.
Le résultat est une fixture, pas une production IA réelle.
"""
import argparse
import json
import os
import sys
from unittest.mock import patch

from .demo_locale import new_profile_root, refuse_network


class FixtureProvider:
    provider = "anthropic"

    def complete(self, model, system, messages, tools=None, max_tokens=2000):
        if tools:
            raise AssertionError("Aucun outil autorisé dans la recette individuelle")
        return {"content": [{"type": "text",
                             "text": "RECETTE FICTIVE — résultat de contrôle local, sans appel fournisseur."}],
                "stop_reason": "end_turn", "usage": {"input_tokens": 40, "output_tokens": min(40, max_tokens)}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0, help="0 : port local libre")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("port invalide")
    # Même liste fermée que la recette locale consolidée, avant import du socle.
    allowed = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR",
               "USERPROFILE", "HOME", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA",
               "LANG", "LC_ALL", "PYTHONUTF8", "PYTHONIOENCODING"}
    for key in list(os.environ):
        if key.upper() not in allowed:
            del os.environ[key]
    sys.addaudithook(refuse_network)
    root = new_profile_root()
    config = {"provider": "anthropic", "company": {"name": "Command HQ — RECETTE FICTIVE"},
              "budget": {"monthly_usd": 1.0, "daily_usd": 0.5, "per_task_usd": 0.05},
              "notifications": {"windows": False}, "backup": {"enabled": False, "external_dir": ""},
              "commerce": {"realtime_inbox": False},
              "security": {"daily_review": False}, "finance": {"daily_review": False}}
    # Ni secret ni activation persistante. L'opt-in n'existe que dans ce processus.
    (root / "config.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    from ai_studio.config import load_config
    from ai_studio import auth
    from ai_studio.server import make_server
    cfg = load_config(root)
    cfg.data["runtime"]["selected_text_enabled"] = True
    os.environ["ANTHROPIC_API_KEY"] = "fixture-only-never-sent"
    with patch("ai_studio.llm.make_llm", return_value=FixtureProvider()):
        srv = make_server(cfg, args.port)
        try:
            base = f"http://127.0.0.1:{srv.server_port}"
            print("RECETTE FICTIVE — fournisseur simulé, aucune facture réelle.", flush=True)
            print("Profil neuf conservé :", root, flush=True)
            print("Ouvrir uniquement sur ce PC :", auth.login_url(cfg, base), flush=True)
            print("Ctrl+C pour arrêter. Aucun moteur général.", flush=True)
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()


if __name__ == "__main__":
    main()
