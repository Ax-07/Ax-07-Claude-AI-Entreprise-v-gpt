"""Reconstruit ai_studio/web/index.html à partir de index_source.html et des icônes de la maquette (icons.json).

Usage : python outils/tableau/build.py   (après toute modification de index_source.html)
"""
import json
import hashlib
import base64
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
src = (HERE / "index_source.html").read_text(encoding="utf-8")
icons = json.loads((HERE / "icons.json").read_text(encoding="utf-8"))
out = HERE.parent.parent / "ai_studio" / "web" / "index.html"
html = src.replace("__ICONS__", json.dumps(icons, ensure_ascii=False))
scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
if len(scripts) != 1:
    raise RuntimeError("Cockpit : exactement un script embarqué attendu")
digest = base64.b64encode(hashlib.sha256(scripts[0].encode("utf-8")).digest()).decode("ascii")
out.write_text(html, encoding="utf-8", newline="\n")
(out.parent / "dashboard-csp.sha256").write_text(digest + "\n", encoding="ascii", newline="\n")
print(f"Écrit : {out} et empreinte CSP")
