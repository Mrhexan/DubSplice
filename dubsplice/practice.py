"""Übungsfilm: zwei kurze Fassungen desselben Films, an denen man Kontrolle und Editor gefahrlos lernt.

Alles entsteht hier, nichts wird geladen und nichts stammt aus einem echten Film: gezeichnete Szenen mit einer Figur, deren Mund sich im Takt ihrer Stimme
bewegt. So sieht man, ob der Ton zum Bild passt. Die Stimme besteht aus Vokalen und Zischlauten ohne Sinn. Im Original ist sie tief, in der Synchronfassung
hoch, Musik und Geräusche sind gleich. Eingebaute Fehler: Der Synchronfassung fehlt eine Szene, in einer anderen bleibt die Figur stumm, und einmal kommt
ihre Stimme zu spät."""
import os
import subprocess

import numpy as np

from . import ff

SR, FPS, W, H = 48000, 25, 640, 360
SCENE = 14.0            # s
COLORS = [(38, 70, 83), (42, 111, 104), (120, 88, 40), (133, 66, 44), (74, 62, 110), (46, 84, 58), (110, 50, 70), (40, 66, 120), (92, 92, 48)]
# je Szene: wann die Figur spricht (von, bis)
TALK = [[(3.0, 6.0), (8.5, 12.0)], [(2.0, 5.5), (7.0, 9.0), (10.5, 12.5)], [(2.5, 6.5), (8.0, 11.5)], [(2.0, 5.0), (6.5, 11.0)], [(3.0, 7.0), (9.0, 12.0)], [(2.0, 4.5), (6.0, 10.5)], [(2.5, 7.5), (9.5, 12.5)], [(2.0, 6.0), (8.0, 12.0)], [(3.0, 6.0), (8.0, 10.0)]]
MISSING, MUTE, LATE = 3, 5, 7            # Szenen, ab 0 gezählt
VOWELS = [((730, 90, 1), (1090, 110, .6), (2440, 160, .3)), ((270, 60, 1), (2290, 120, .4), (3010, 200, .3)), ((530, 70, 1), (1840, 120, .5), (2480, 160, .3)),
          ((570, 80, 1), (840, 90, .7), (2410, 160, .2)), ((300, 60, 1), (870, 90, .5), (2240, 160, .2))]


# ---------------------------------------------------------------------------- Ton
def _vowel(f0, form, n, rng):
    t = np.arange(n) / SR
    pitch = f0 * (1 + .02 * np.sin(2 * np.pi * 5 * t + rng.uniform(0, 6))) * np.linspace(1.06, .94, n)
    ph, x = 2 * np.pi * np.cumsum(pitch) / SR, np.zeros(n)
    for k in range(1, int(5000 / f0)):
        x += sum(a / (1 + ((f0 * k - c) / w) ** 2) for c, w, a in form) * np.sin(k * ph) / k ** .3
    return x * np.minimum(1, np.minimum(np.arange(n) / 900, (n - np.arange(n)) / 1500))


def babble(secs, f0, seed):
    """Silben ohne Sinn, für die Spracherkennung klingt es wie Sprache"""
    rng, out, n = np.random.default_rng(seed), [], 0
    while n < secs * SR:
        c = int(rng.uniform(.03, .07) * SR)
        hiss = np.diff(rng.normal(size=c) * np.hanning(c) * .5, prepend=0)
        part = [hiss, _vowel(f0 * rng.uniform(.9, 1.15), VOWELS[rng.integers(5)], int(rng.uniform(.09, .22) * SR), rng) * .9, np.zeros(int(rng.uniform(0, .03) * SR))]
        out += part
        n += sum(map(len, part))
    x = np.concatenate(out)[:int(secs * SR)]
    return x / np.abs(x).max() * .35


def _music(k, n):
    """Ein ruhiger Akkord je Szene, dazu ein paar Geräusche: Daran findet DubSplice beide Fassungen zusammen"""
    rng, t = np.random.default_rng(100 + k), np.arange(n) / SR
    root = 110 * 2 ** (rng.integers(0, 12) / 12)
    x = sum(np.sin(2 * np.pi * root * m * t + rng.uniform(0, 6)) * a for m, a in ((1, .5), (1.5, .3), (2, .3), (2.5, .2)))
    x *= .05 * (1 + .4 * np.sin(2 * np.pi * rng.uniform(.2, .5) * t))
    for at in rng.uniform(.3, n / SR - .4, 9):
        i, m = int(at * SR), int(rng.uniform(.05, .25) * SR)
        hit = rng.normal(size=m) * np.exp(-np.arange(m) / (m / 5)) * rng.uniform(.05, .16)
        x[i:i + m] += np.convolve(hit, np.ones(rng.integers(1, 12)), "same")[:len(x[i:i + m])] / 3
    return x + rng.normal(size=n) * .0015


def _voice(k, f0, seed, talk, late=0.0):
    x = np.zeros(int(SCENE * SR))
    for j, (a, b) in enumerate(talk):
        i, y = int((a + late) * SR), babble(b - a, f0, seed + 10 * k + j)
        x[i:i + len(y)] += y[:len(x) - i]
    return x


# ---------------------------------------------------------------------------- Bild
def _frames(k, n0, mouth, label):
    """Bilder einer Szene als rohe Farbwerte"""
    from PIL import Image, ImageDraw, ImageFont
    base = Image.new("RGB", (W, H), COLORS[k])
    d = ImageDraw.Draw(base)
    try:
        big, small = ImageFont.load_default(64), ImageFont.load_default(20)
    except TypeError:                               # ältere Pillow: nur eine Größe
        big = small = ImageFont.load_default()
    d.text((28, 20), f"{k + 1}", font=big, fill=(255, 255, 255))
    d.text((W - 130, H - 34), label, font=small, fill=(230, 230, 230))
    for j in range(k + 2):                          # jede Szene sieht anders aus
        x = 40 + (j * 97 + k * 53) % (W - 80)
        d.rectangle((x, H - 60 - 13 * ((j * 7 + k * 5) % 9), x + 26, H), fill=tuple(min(255, c + 24 + 9 * j) for c in COLORS[k]))
    cx = 230 + 24 * (k % 5) * (1 if k % 2 else -1)
    for i in range(int(SCENE * FPS)):
        im = base.copy()
        d = ImageDraw.Draw(im)
        x, y = cx + 6 * np.sin(i / 17), 178 + 3 * np.sin(i / 11)
        d.ellipse((x - 78, y - 92, x + 78, y + 92), fill=(236, 200, 170))
        blink = 2 if (i + 13 * k) % 90 < 4 else 11
        for s in (-1, 1):
            d.ellipse((x + s * 30 - 9, y - 26 - blink, x + s * 30 + 9, y - 26 + blink), fill=(40, 40, 46))
        m = 3 + 25 * float(mouth[min(len(mouth) - 1, n0 + i)])
        d.ellipse((x - 27, y + 42 - m / 2, x + 27, y + 42 + m / 2), fill=(120, 34, 40))
        ball = 460 + 110 * np.sin(i / 23 + k), 120 + 60 * np.cos(i / 31 + 2 * k)
        d.ellipse((ball[0] - 16, ball[1] - 16, ball[0] + 16, ball[1] + 16), fill=(244, 200, 66))
        yield im.tobytes()


def _write(path, scenes, sound, mouth, label, lang, say, lo, hi):
    raw = path + ".ton"
    np.clip(sound, -1, 1).astype("<f4").tofile(raw)
    cmd = [ff.FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", raw, "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-g", "50", "-c:a", "ac3", "-b:a", "192k", "-ac", "2", "-metadata:s:a:0", f"language={lang}", "-shortest", path]
    p = ff.popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **ff._POPEN_KW)
    try:
        for i, k in enumerate(scenes):
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            say(lo + (hi - lo) * i / len(scenes), "Der Übungsfilm wird gezeichnet")
            for b in _frames(k, int(i * SCENE * FPS), mouth, label):
                p.stdin.write(b)
        p.stdin.close()
        err = p.stderr.read().decode("utf-8", "replace")
        if p.wait():
            raise RuntimeError("Der Übungsfilm ließ sich nicht schreiben: " + ff.anon(err)[-300:])
    finally:
        if p.poll() is None:
            ff.kill(p)
            p.wait()
        p.stderr.close()
        os.remove(raw)


def _mouth(x):
    n = SR // FPS
    e = np.sqrt((x[:len(x) // n * n].reshape(-1, n) ** 2).mean(1))
    return np.clip(e / .11, 0, 1)


def build(folder, say=lambda f, t="": None):
    """Schreibt beide Fassungen. -> (Original, Synchronfassung)"""
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, "Übungsfilm Original.mkv"), os.path.join(folder, "Übungsfilm Synchronfassung.mkv")
    if all(os.path.isfile(p) and os.path.getsize(p) for p in out):
        return out
    scenes, n = range(len(TALK)), int(SCENE * SR)
    say(0.02, "Der Übungsfilm wird vertont")
    bed = [_music(k, n) for k in scenes]
    low = [_voice(k, 112, 1000, TALK[k]) for k in scenes]
    dub = [k for k in scenes if k != MISSING]
    high = {k: _voice(k, 205, 5000, TALK[k][:1] if k == MUTE else TALK[k], 1.6 if k == LATE else 0.0) for k in dub}
    A, B = np.concatenate([a + b for a, b in zip(bed, low)]), np.concatenate([bed[k] + high[k] for k in dub])
    # Der Mund folgt immer dem Original: So sieht man in der Synchronfassung, wo sie zu spät kommt
    _write(out[0], scenes, A, _mouth(np.concatenate(low)), "Original", "eng", say, 0.05, 0.55)
    _write(out[1], dub, B, _mouth(np.concatenate([low[k] for k in dub])), "Dub", "ger", say, 0.55, 1.0)
    return out
