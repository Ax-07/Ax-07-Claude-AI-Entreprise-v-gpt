"""Recette I1 du Studio sur le socle intégré : cas d'origine inchangés, rejoués par le lanceur des modules.

Origine : tests/modules/studio/recette_studio_socle.py (ancien studio/outils/tableau/), écrite pour l'assemblage éphémère I1
(ci_studio_socle.py, socle épinglé). Depuis l'intégration, le montage tourne sur la vraie base :
ces classes passent telles quelles sur le code intégré et sont reprises ici (lot 7, 08/12/2026)
pour que la relecture propriétaire, la liaison aux missions et commandes, le transfert d'images
du socle et la révocation des sources soient testés à chaque PR.

Non repris : NativeCandidateProbe, qui vérifiait qu'un candidat de capture native refusait une
barrière P0 imbriquée ; la capture native adoptée (ADR, maintenance_native.py) a remplacé ce
contrat, testé par tests/sauvegardes/test_maintenance_native.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "studio"))

from recette_studio_socle import (  # noqa: E402,F401  (classes reprises telles quelles)
    CrossContractTest,
    MissionAndRightsTest,
    NativeCandidateRoundtrip,
    ReviewHTTPTest,
    TransferAndCoordinationTest,
)
