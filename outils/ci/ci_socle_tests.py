"""Matrice socle : aucune réussite silencieuse avec des tests ignorés."""
import argparse
import unittest


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--expected",type=int,required=True)
    parser.add_argument("--couverture",help="fichier JSON des lignes exécutées (Python 3.12+, outils/ci/couverture.py)")
    args=parser.parse_args()
    mesure=None
    if args.couverture:
        from outils.ci import couverture
        mesure=couverture.start()
    suite=unittest.defaultTestLoader.discover("tests")
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if args.couverture:
        couverture.save(mesure,args.couverture)
    if result.testsRun!=args.expected or result.skipped:
        print("Recette incomplète :",result.testsRun,"tests recensés,",len(result.skipped),
              "ignorés ;",args.expected,"exécutions sans exclusion requises.")
        return 1
    return 0 if result.wasSuccessful() else 1


if __name__=="__main__":
    raise SystemExit(main())
