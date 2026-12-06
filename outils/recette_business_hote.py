"""Rejouer les 15 recettes HTTP CRM originales sur le serveur composé.

Aucun montage de source, aucune modification du test d'origine. Le seul
adaptateur est l'ouverture explicite du store de démonstration côté serveur.
"""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests"))
sys.path.insert(0,str(ROOT/"qualification/integration-v3/business/tests"))
from ai_studio import server
from test_business_demo_api import DemoApiTest

def main():
    with patch("test_server.make_server",side_effect=lambda cfg,port:server.make_server(cfg,port,demo_mode=True)):
        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(DemoApiTest))
    return 0 if result.testsRun==15 and result.wasSuccessful() and not result.skipped else 1

if __name__=="__main__":
    raise SystemExit(main())
