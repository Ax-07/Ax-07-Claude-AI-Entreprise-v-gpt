"""Texte littéral, police locale configurée, noms de fichiers internes."""
from pathlib import Path
import shutil
from ...video import find_font
from ..models import require
from ..effects import validate_caption


def prepare(cfg, plan, folder):
    captions=[(n,c) for n,c in enumerate(plan["clips"]) if c["kind"] in ("text","subtitle")]
    if not captions:
        return
    font=find_font(cfg)
    require(font and Path(font).is_file() and Path(font).stat().st_size<=16*1024*1024,
            "Police locale de rendu indisponible")
    with open(font,"rb") as source,(folder/"caption-font.ttf").open("xb") as target:
        shutil.copyfileobj(source,target,128*1024)
    for n,c in captions:
        with (folder/f"caption-{n}.txt").open("x",encoding="utf-8") as out:
            out.write(validate_caption(c["text"]))
