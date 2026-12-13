#!/usr/bin/env python3
"""Render a vertical Reel (1080x1920, 30 fps) from a JSON script.

Usage: python3 render_reel.py roteiro.json saida.mp4

Script format:
{
  "handle": "@bryandbernhardt.dev",
  "scenes": [
    {"type": "hook",  "kicker": "ALERTA DEV", "text": "Frase de gancho", "dur": 3.0},
    {"type": "point", "n": 1, "title": "Titulo", "body": "Explicacao curta", "dur": 4.0},
    {"type": "code",  "title": "Rode isso:", "code": "linha 1\\nlinha 2", "dur": 6.0},
    {"type": "cta",   "text": "Salva esse video", "sub": "Siga @bryandbernhardt.dev", "dur": 3.0}
  ]
}
"""
import json, math, os, re, subprocess, sys, tempfile
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
BG0, BG1 = (21, 27, 43), (7, 9, 15)
TEAL, VIOLET = (94, 234, 212), (129, 140, 248)
WHITE, GREY, DIM = (241, 245, 249), (148, 163, 184), (71, 85, 105)
F = "/usr/share/fonts/opentype/inter/"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONOB = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def font(name, size):
    return ImageFont.truetype(name if name.startswith("/") else F + name, size)


def ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def grad_h(w, h):
    g = Image.new("RGB", (w, 1))
    for x in range(w):
        k = x / max(1, w - 1)
        g.putpixel((x, 0), tuple(int(TEAL[i] * (1 - k) + VIOLET[i] * k) for i in range(3)))
    return g.resize((w, h))


def background():
    small = Image.new("RGB", (W // 8, H // 8))
    cx, cy, r = small.width / 2, small.height * 0.35, small.height * 0.8
    px = small.load()
    for y in range(small.height):
        for x in range(small.width):
            k = min(1.0, math.hypot(x - cx, y - cy) / r)
            px[x, y] = tuple(int(BG0[i] * (1 - k) + BG1[i] * k) for i in range(3))
    bg = small.resize((W, H), Image.BICUBIC)
    d = ImageDraw.Draw(bg)
    for x in range(0, W, 90):
        d.line([(x, 0), (x, H)], fill=(24, 30, 44), width=1)
    for y in range(0, H, 90):
        d.line([(0, y), (W, y)], fill=(24, 30, 44), width=1)
    return Image.blend(small.resize((W, H), Image.BICUBIC), bg, 0.35)


def wrap(text, fnt, maxw):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split(" "):
            test = (cur + " " + word).strip()
            if fnt.getlength(test) <= maxw:
                cur = test
            else:
                if cur:
                    lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


def text_block(text, fnt, maxw, color, spacing=1.18, align="left", accent_words=()):
    lines = wrap(text, fnt, maxw)
    asc, desc = fnt.getmetrics()
    lh = int((asc + desc) * spacing)
    img = Image.new("RGBA", (maxw, lh * len(lines) + desc), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        x = 0 if align == "left" else (maxw - fnt.getlength(ln)) / 2
        d.text((x, i * lh), ln, font=fnt, fill=color)
    return img


def fade(el, a):
    if a >= 1:
        return el
    el = el.copy()
    el.putalpha(el.getchannel("A").point(lambda v: int(v * a)))
    return el


def place(frame, el, x, y, t, delay=0.0, dur=0.45, dy=40):
    k = ease((t - delay) / dur)
    if k <= 0:
        return
    frame.alpha_composite(fade(el, k), (int(x), int(y + (1 - k) * dy)))


# ---------- static chrome ----------
def chrome(handle):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f = font("Inter-SemiBold.otf", 36)
    # avatar dot + handle at bottom
    d.ellipse([90, 130, 150, 190], outline=TEAL, width=4)
    d.text((105, 140), "bb", font=font(MONOB, 26), fill=WHITE)
    d.text((170, 140), handle, font=f, fill=GREY)
    return layer


# ---------- scenes ----------
def scene_hook(s, t, ctx):
    fr = ctx["base"].copy()
    kicker = s.get("kicker", "")
    y = 560
    if kicker:
        fk = font("Inter-Bold.otf", 40)
        tw = int(fk.getlength(kicker)) + 56
        pill = Image.new("RGBA", (tw, 76), (0, 0, 0, 0))
        g = grad_h(tw, 76).convert("RGBA")
        m = Image.new("L", (tw, 76), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, tw - 1, 75], 38, fill=255)
        pill.paste(g, (0, 0), m)
        ImageDraw.Draw(pill).text((28, 14), kicker, font=fk, fill=BG1)
        place(fr, pill, 90, y, t, 0.0, 0.35, 20)
        y += 130
    el = ctx["cache"].setdefault(("hook", s["text"]), text_block(s["text"], font("InterDisplay-Black.otf", 104), W - 180, WHITE, 1.08))
    place(fr, el, 90, y, t, 0.15, 0.5, 60)
    # underline bar grows
    k = ease((t - 0.6) / 0.6)
    if k > 0:
        bw = int(360 * k)
        fr.alpha_composite(grad_h(max(1, bw), 14).convert("RGBA"), (90, y + el.height + 30))
    return fr


def scene_point(s, t, ctx):
    fr = ctx["base"].copy()
    n = str(s.get("n", ""))
    y = 520
    if n:
        fn = font("InterDisplay-Black.otf", 220)
        num = Image.new("RGBA", (260, 260), (0, 0, 0, 0))
        mask = Image.new("L", (260, 260), 0)
        ImageDraw.Draw(mask).text((0, -20), n, font=fn, fill=255)
        num.paste(grad_h(260, 260).convert("RGBA"), (0, 0), mask)
        place(fr, num, 80, y, t, 0.0, 0.4, 30)
        y += 270
    ti = ctx["cache"].setdefault(("pt", s["title"]), text_block(s["title"], font("InterDisplay-Bold.otf", 84), W - 180, WHITE, 1.1))
    place(fr, ti, 90, y, t, 0.15, 0.45)
    y += ti.height + 40
    if s.get("body"):
        bo = ctx["cache"].setdefault(("pb", s["body"]), text_block(s["body"], font("Inter-Regular.otf", 52), W - 180, GREY, 1.3))
        place(fr, bo, 90, y, t, 0.45, 0.45)
    return fr


KW = r"\b(?:def|return|import|from|const|let|await|async|function|if|else|for|in|class|export|sudo|npm|npx|pip|git|grep|curl|echo|cat)\b"


def draw_code_line(d, x, y, line, f, fb):
    if line.lstrip().startswith(("#", "//")):
        d.text((x, y), line, font=f, fill=DIM)
        return
    pos = 0
    tokens = re.split(r"(\".*?\"|'.*?'|" + KW + r")", line)
    for tok in tokens:
        if not tok:
            continue
        col, ff = WHITE, f
        if tok[:1] in "\"'":
            col = TEAL
        elif re.fullmatch(KW, tok):
            col, ff = VIOLET, fb
        d.text((x + pos, y), tok, font=ff, fill=col)
        pos += f.getlength(tok)


def scene_code(s, t, ctx):
    fr = ctx["base"].copy()
    ti = ctx["cache"].setdefault(("ct", s["title"]), text_block(s["title"], font("InterDisplay-Bold.otf", 76), W - 180, WHITE, 1.1))
    place(fr, ti, 90, 420, t, 0.0, 0.4)
    code = s["code"]
    lines = code.split("\n")
    maxlen = max(len(l) for l in lines)
    fs = int(min(46, (W - 140 - 100) / (0.61 * max(1, maxlen))))
    f, fb = font(MONO, fs), font(MONOB, fs)
    lh = int(fs * 1.55)
    win_y = 420 + ti.height + 60
    win_h = 120 + lh * len(lines) + 60
    win = Image.new("RGBA", (W - 140, win_h), (0, 0, 0, 0))
    wd = ImageDraw.Draw(win)
    wd.rounded_rectangle([0, 0, W - 141, win_h - 1], 28, fill=(13, 17, 28, 255), outline=(40, 48, 66, 255), width=2)
    for i, c in enumerate([(248, 113, 113), (251, 191, 36), (52, 211, 153)]):
        wd.ellipse([36 + i * 44, 36, 60 + i * 44, 60], fill=c)
    wd.text((W - 141 - 40 - f.getlength(s.get("lang", "terminal")), 30), s.get("lang", "terminal"), font=f, fill=DIM)
    # typing
    type_start, type_dur = 0.5, max(1.0, s["dur"] * 0.55)
    nchars = int(len(code) * ease((t - type_start) / type_dur) if t > type_start else 0)
    shown = code[:nchars]
    for i, ln in enumerate(shown.split("\n")):
        draw_code_line(wd, 44, 110 + i * lh, ln, f, fb)
    # cursor
    if int(t * 2) % 2 == 0 or nchars < len(code):
        sl = shown.split("\n")
        cx = 44 + f.getlength(sl[-1])
        cy = 110 + (len(sl) - 1) * lh
        wd.rectangle([cx + 4, cy + 4, cx + 4 + fs * 0.55, cy + fs + 6], fill=TEAL)
    place(fr, win, 70, win_y, t, 0.15, 0.4)
    return fr


def scene_cta(s, t, ctx):
    fr = ctx["base"].copy()
    el = ctx["cache"].setdefault(("cta", s["text"]), text_block(s["text"], font("InterDisplay-Black.otf", 96), W - 180, WHITE, 1.1, "center"))
    y = 700
    place(fr, el, 90, y, t, 0.0, 0.45, 50)
    y += el.height + 70
    sub = s.get("sub", "")
    if sub:
        fs = font("Inter-Bold.otf", 50)
        tw = int(fs.getlength(sub)) + 90
        btn = Image.new("RGBA", (tw, 110), (0, 0, 0, 0))
        m = Image.new("L", (tw, 110), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, tw - 1, 109], 55, fill=255)
        btn.paste(grad_h(tw, 110).convert("RGBA"), (0, 0), m)
        ImageDraw.Draw(btn).text((45, 26), sub, font=fs, fill=BG1)
        pulse = 1 + 0.03 * math.sin(max(0, t - 0.8) * 6) if t > 0.8 else 1
        if pulse != 1:
            btn = btn.resize((int(tw * pulse), int(110 * pulse)), Image.BICUBIC)
        place(fr, btn, (W - btn.width) / 2, y - (btn.height - 110) / 2, t, 0.4, 0.4, 30)
    return fr


SCENES = {"hook": scene_hook, "point": scene_point, "code": scene_code, "cta": scene_cta}


def main(script_path, out_path):
    script = json.load(open(script_path, encoding="utf-8"))
    scenes = script["scenes"]
    total = sum(s["dur"] for s in scenes)
    bg = background().convert("RGBA")
    bg.alpha_composite(chrome(script.get("handle", "@bryandbernhardt.dev")))
    ctx = {"cache": {}}
    tmp = tempfile.mkdtemp(prefix="reel_")
    parts, elapsed = [], 0.0
    bar_bg = Image.new("RGBA", (W - 180, 8), (255, 255, 255, 40))
    for idx, s in enumerate(scenes):
        nfr = int(round(s["dur"] * FPS))
        part = os.path.join(tmp, f"s{idx:02d}.tmp.mp4")
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
               "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS), part]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for i in range(nfr):
            t = i / FPS
            base = bg.copy()
            prog = (elapsed + t) / total
            base.alpha_composite(bar_bg, (90, 90))
            pw = max(1, int((W - 180) * prog))
            base.alpha_composite(grad_h(pw, 8).convert("RGBA"), (90, 90))
            ctx["base"] = base
            fr = SCENES[s["type"]](s, t, ctx)
            # fade out last 0.2s of each scene except final
            p.stdin.write(fr.convert("RGB").tobytes())
        p.stdin.close()
        if p.wait() != 0:
            sys.exit("ffmpeg failed on scene %d" % idx)
        final = part.replace(".tmp.mp4", ".mp4")
        os.rename(part, final)
        parts.append(final)
        elapsed += s["dur"]
    lst = os.path.join(tmp, "list.txt")
    open(lst, "w").write("".join(f"file '{x}'\n" for x in parts))
    joined = os.path.join(tmp, "joined.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined], check=True)
    audio = script.get("audio")
    if audio and os.path.exists(audio):
        a_in = ["-i", audio]
    else:
        a_in = ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", joined] + a_in +
                   ["-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest",
                    "-movflags", "+faststart", out_path], check=True)
    print(out_path, f"{total:.1f}s")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
