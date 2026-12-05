#!/usr/bin/env bash
# Lance le moteur et le tableau de bord, et les relance automatiquement s'ils s'arrêtent.
# Code 75 : arrêt volontaire pour la sauvegarde native du jour (stores Studio, Automation, Cloud),
# exécutée moteur arrêté avant la relance immédiate.
cd "$(dirname "$0")"
export AI_STUDIO_LANCEUR=1
python3 -m ai_studio run --tableau
code=$?
while true; do
  if [ "$code" -eq 75 ]; then
    echo "Sauvegarde native du jour (moteur arrêté)..."
    python3 -m ai_studio maintenance-native
    python3 -m ai_studio run --tableau --sans-navigateur
  else
    echo "Le moteur s'est arrêté. Redémarrage dans 30 s (Ctrl+C pour annuler)..."
    sleep 30
    python3 -m ai_studio run --tableau --sans-navigateur
  fi
  code=$?
done
