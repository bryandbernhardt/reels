#!/usr/bin/env python3
"""Render a vertical Reel (1080x1920, 30 fps) from a JSON script.

Usage: python3 render_reel.py roteiro.json saida.mp4

Narracao: cada cena pode ter "voz": "texto falado em pt-BR". Com Piper instalado
(engine/setup_voz.sh), a fala e gerada e a cena estica ate caber o audio.
Use --exigir-voz para falhar se a voz nao estiver disponivel.

Script format:
{
  "handle": "@bryandbernhardt.dev",
  "scenes": [
    {"type": "hook",  "kicker": "ALERTA DEV", "text": "Frase de gancho", "dur": 3.0},
    {"type": "point", "n": 1, "title": "Titulo", "body": "Explicacao curta", "dur": 4.0},
    {"type": "code",  "title": "Rode isso:", "code": "linha 1\\nlinha 2", "dur": 6.0},
    {"type": "terminal", "title": "Opcional", "code": "$ npm ls vite\\nvite@7.3.7\\n!vulneravel\\n$ npm i -D vite@latest\\n+atualizado", "dur": 6.0},
    {"type": "cta",   "text": "Salva esse video", "sub": "Siga @bryandbernhardt.dev", "dur": 3.0}
  ]
}
"""
import json, math, os, re, subprocess, sys, tempfile
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
# Paleta quente tirada da foto de perfil (laranja / ambar / marrom)
BG0, BG1 = (58, 30, 12), (16, 8, 3)
TEAL, VIOLET = (251, 176, 64), (234, 102, 26)   # TEAL = ambar, VIOLET = laranja
WHITE, GREY, DIM = (250, 243, 234), (205, 176, 146), (128, 98, 74)
CODE_BG, CODE_LINE, GRID = (26, 15, 8, 255), (74, 48, 30, 255), (40, 22, 10)
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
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
        d.line([(x, 0), (x, H)], fill=GRID, width=1)
    for y in range(0, H, 90):
        d.line([(0, y), (W, y)], fill=GRID, width=1)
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
def avatar(size, ring=4):
    """Foto de perfil redonda com anel em gradiente."""
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).ellipse([0, 0, size - 1, size - 1], fill=255)
    out.paste(grad_h(size, size).convert("RGBA"), (0, 0), m)
    inner = size - 2 * ring
    ph = Image.open(os.path.join(ASSETS, "avatar.jpg")).convert("RGBA").resize((inner, inner), Image.LANCZOS)
    mi = Image.new("L", (inner, inner), 0)
    ImageDraw.Draw(mi).ellipse([0, 0, inner - 1, inner - 1], fill=255)
    out.paste(ph, (ring, ring), mi)
    return out


def chrome(handle):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f = font("Inter-SemiBold.otf", 38)
    layer.alpha_composite(avatar(76), (90, 124))
    d.text((184, 141), handle, font=f, fill=GREY)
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
    wd.rounded_rectangle([0, 0, W - 141, win_h - 1], 28, fill=CODE_BG, outline=CODE_LINE, width=2)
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


def scene_terminal(s, t, ctx):
    """Terminal animado: linhas que comecam com "$ " sao comandos (digitados caractere a caractere);
    as demais sao saida e aparecem logo depois do comando. Prefixo "!" = saida em vermelho (problema),
    "+" = saida em verde (ok). Ate 8 linhas de ate 38 caracteres. Campo "title" opcional."""
    fr = ctx["base"].copy()
    y0 = 470
    title = s.get("title")
    if title:
        ti = ctx["cache"].setdefault(("tt", title), text_block(title, font("InterDisplay-Bold.otf", 76), W - 180, WHITE, 1.1))
        place(fr, ti, 90, y0, t, 0.0, 0.4)
        y0 += ti.height + 50
    lines = s["code"].split("\n")
    maxlen = max(len(l.lstrip("!+")) for l in lines)
    fs = int(min(56, (W - 100 - 100) / (0.61 * max(1, maxlen))))
    f, fb = font(MONO, fs), font(MONOB, fs)
    lh = int(fs * 1.75)
    win_h = 120 + lh * len(lines) + 70
    win = Image.new("RGBA", (W - 100, win_h), (0, 0, 0, 0))
    wd = ImageDraw.Draw(win)
    wd.rounded_rectangle([0, 0, W - 101, win_h - 1], 28, fill=CODE_BG, outline=CODE_LINE, width=2)
    for i, c in enumerate([(248, 113, 113), (251, 191, 36), (52, 211, 153)]):
        wd.ellipse([36 + i * 44, 36, 60 + i * 44, 60], fill=c)
    wd.text((W - 101 - 40 - f.getlength("terminal"), 30), "terminal", font=f, fill=DIM)
    # linha do tempo: (inicio, duracao) de cada linha, em segundos "virtuais"
    cps, cur, tl = 16.0, 0.0, []
    for ln in lines:
        if ln.startswith("$ "):
            d = len(ln) / cps
            tl.append((cur, d)); cur += d + 0.35
        else:
            tl.append((cur, 0.0)); cur += 0.25
    avail = max(1.0, s["dur"] * 0.8 - 0.5)
    k = max(1.0, cur / avail)
    tt = max(0.0, (t - 0.5)) * k
    last_vis, typing = -1, False
    for i, (ln, (st, d)) in enumerate(zip(lines, tl)):
        if tt < st:
            break
        y = 110 + i * lh
        if ln.startswith("$ "):
            frac = 1.0 if d == 0 else min(1.0, (tt - st) / d)
            n = int(len(ln) * frac)
            wd.text((44, y), "$ ", font=fb, fill=TEAL)
            wd.text((44 + fb.getlength("$ "), y), ln[2:n], font=f, fill=WHITE)
            typing = frac < 1.0
            endx = 44 + fb.getlength("$ ") + f.getlength(ln[2:n])
        else:
            col, txt = GREY, ln
            if ln.startswith("!"): col, txt = (248, 113, 113), ln[1:]
            elif ln.startswith("+"): col, txt = (52, 211, 153), ln[1:]
            wd.text((44, y), txt, font=fb if col != GREY else f, fill=col)
            typing = False
            endx = 44 + f.getlength(txt)
        last_vis = i
    if last_vis >= 0 and (typing or int(t * 2) % 2 == 0):
        cy = 110 + last_vis * lh
        wd.rectangle([endx + 6, cy + 4, endx + 6 + fs * 0.55, cy + fs + 6], fill=TEAL)
    place(fr, win, 50, y0, t, 0.15, 0.4)
    return fr


def scene_cta(s, t, ctx):
    fr = ctx["base"].copy()
    av = ctx["cache"].setdefault("av_big", avatar(260, 8))
    place(fr, av, (W - 260) / 2, 470, t, 0.0, 0.4, 30)
    el = ctx["cache"].setdefault(("cta", s["text"]), text_block(s["text"], font("InterDisplay-Black.otf", 96), W - 180, WHITE, 1.1, "center"))
    y = 800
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


SCENES = {"hook": scene_hook, "point": scene_point, "code": scene_code, "terminal": scene_terminal, "cta": scene_cta}


VOICE_MODEL = os.path.join(ASSETS, "voz", "pt_BR-faber-medium.onnx")


def tts_available():
    try:
        import piper  # noqa: F401
    except ImportError:
        return False
    return os.path.exists(VOICE_MODEL)


def synth(texts, tmp):
    """Gera um wav por cena com Piper. Retorna lista de (caminho|None, duracao)."""
    import wave
    from piper import PiperVoice
    voice = PiperVoice.load(VOICE_MODEL)
    out = []
    for i, txt in enumerate(texts):
        if not txt:
            out.append((None, 0.0))
            continue
        path = os.path.join(tmp, f"v{i:02d}.wav")
        with wave.open(path, "wb") as wf:
            if hasattr(voice, "synthesize_wav"):
                voice.synthesize_wav(txt, wf)
            else:
                voice.synthesize(txt, wf)
        with wave.open(path, "rb") as wf:
            out.append((path, wf.getnframes() / wf.getframerate()))
    return out


def build_voice_track(voices, durs, tmp):
    """Junta as falas, cada uma comecando 0.25s apos o inicio da sua cena."""
    inputs, filt, labels = [], [], []
    for i, ((path, _), d) in enumerate(zip(voices, durs)):
        if path:
            inputs += ["-i", path]
        else:
            inputs += ["-f", "lavfi", "-t", str(d), "-i", "anullsrc=r=22050:cl=mono"]
        filt.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=mono,adelay=250,apad,atrim=0:{d:.3f}[a{i}]")
        labels.append(f"[a{i}]")
    filt.append("".join(labels) + f"concat=n={len(durs)}:v=0:a=1,loudnorm=I=-16:TP=-1.5[out]")
    path = os.path.join(tmp, "voz.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error"] + inputs +
                   ["-filter_complex", ";".join(filt), "-map", "[out]", "-ac", "2", path], check=True)
    return path


def main(script_path, out_path, require_voice=False):
    script = json.load(open(script_path, encoding="utf-8"))
    scenes = script["scenes"]
    tmp = tempfile.mkdtemp(prefix="reel_")
    voice_track = None
    texts = [s.get("voz", "") for s in scenes]
    if any(texts):
        if tts_available():
            voices = synth(texts, tmp)
            for s, (_, vd) in zip(scenes, voices):
                if vd:
                    s["dur"] = max(s["dur"], round(vd + 0.6, 2))
            voice_track = build_voice_track(voices, [s["dur"] for s in scenes], tmp)
        elif require_voice:
            sys.exit("VOZ_INDISPONIVEL: rode engine/setup_voz.sh (precisa de rede para pypi.org e huggingface.co)")
        else:
            print("aviso: Piper indisponivel, video sai sem narracao", file=sys.stderr)
    total = sum(s["dur"] for s in scenes)
    bg = background().convert("RGBA")
    bg.alpha_composite(chrome(script.get("handle", "@bryandbernhardt.dev")))
    ctx = {"cache": {}}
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
    music = script.get("audio")
    music = music if music and os.path.exists(music) else None
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", joined]
    if voice_track and music:
        cmd += ["-i", voice_track, "-stream_loop", "-1", "-i", music, "-filter_complex",
                "[2:a]volume=0.12[m];[1:a][m]amix=inputs=2:duration=first:normalize=0[a]", "-map", "0:v", "-map", "[a]"]
    elif voice_track or music:
        cmd += ["-i", voice_track or music, "-map", "0:v", "-map", "1:a"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-map", "0:v", "-map", "1:a"]
    cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}", "-movflags", "+faststart", out_path]
    subprocess.run(cmd, check=True)
    print(out_path, f"{total:.1f}s", "com voz" if voice_track else "sem voz")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    main(args[0], args[1], require_voice="--exigir-voz" in sys.argv)
