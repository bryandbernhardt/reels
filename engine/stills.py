import json, sys
sys.argv = sys.argv
import render_reel as R
from PIL import Image
s = json.load(open(sys.argv[1]))
bg = R.background().convert("RGBA"); bg.alpha_composite(R.chrome(s["handle"]))
ctx = {"cache": {}}
ims = []
for sc in s["scenes"]:
    ctx["base"] = bg.copy()
    ims.append(R.SCENES[sc["type"]](sc, sc["dur"] - 0.1, ctx).convert("RGB").resize((360, 640)))
sheet = Image.new("RGB", (360 * len(ims), 640))
for i, im in enumerate(ims): sheet.paste(im, (i * 360, 0))
sheet.save(sys.argv[2])
