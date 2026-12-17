#!/usr/bin/env python3
"""Gera os slides de um carrossel (JPEG 1080x1350, proporcao 4:5) a partir de um roteiro JSON
no mesmo formato dos Reels (cenas hook/point/code/cta). Campos "voz" e "dur" sao ignorados
(dur so precisa existir; se faltar, usa 4.0).

Uso: python3 engine/carrossel.py roteiro.json carrosseis/AAAA-MM-DD-slug/
Cria 01.jpg, 02.jpg, ... na pasta de saida (8 MB no maximo cada; aqui ficam bem abaixo disso).
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render_reel as R

CROP_TOP = 110  # recorta 1920 -> 1350 mantendo o @handle do topo e o conteudo central

s = json.load(open(sys.argv[1]))
out = sys.argv[2]
os.makedirs(out, exist_ok=True)
bg = R.background().convert("RGBA"); bg.alpha_composite(R.chrome(s["handle"]))
ctx = {"cache": {}}
for i, sc in enumerate(s["scenes"], 1):
    ctx["base"] = bg.copy()
    dur = sc.get("dur", 4.0)
    im = R.SCENES[sc["type"]](sc, max(dur, 4.0) * 10, ctx).convert("RGB")  # tempo alto = animacao ja concluida
    im.crop((0, CROP_TOP, R.W, CROP_TOP + 1350)).save(os.path.join(out, f"{i:02d}.jpg"), quality=92)
print(f"{len(s['scenes'])} slides em {out}")
