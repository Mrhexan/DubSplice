"""Werkzeuge zum Finden: stille Stellen, Untertitel, die zu schnell wechseln, eine Szene nach ihrem Bild. Dazu eine kleine Fassung fürs Handy."""
import os
import re
import subprocess

import numpy as np

from . import ff, filetools as FT, output as O

SR, STEP = 8000, 0.1
W, H = 32, 18


# ---------------------------------------------------------------------------- Stille
def quiet_spans(level, least, floor=-60.0, step=STEP):
    """[(von, bis)] aus dem Pegel je Schritt in dB. Ein einzelner Knacks unterbricht die Stille nicht"""
    q = np.asarray(level) < floor
    for i in range(1, len(q) - 1):
        q[i] |= q[i - 1] and q[i + 1]
    d = np.flatnonzero(np.diff(np.concatenate([[0], q.astype(int), [0]])))
    return [(a * step, b * step) for a, b in zip(d[::2], d[1::2]) if (b - a) * step >= least]


def silent(path, q, say):
    info = ff.probe(path)
    a, least = FT._track(info, q.get("track")), FT._num(q.get("secs") or 2, "Ab Sekunden", 0.3, 600)
    n = int(SR * STEP)
    p = ff.popen([ff.FFMPEG, "-v", "error", "-nostdin", "-i", path, "-map", f"0:a:{a['rel']}", "-ac", "1", "-ar", str(SR), "-f", "f32le", "pipe:1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
    lv, rest = [], b""
    try:
        while b := p.stdout.read(4 * SR * 60):
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            rest += b
            k = len(rest) // (4 * n)
            x = np.frombuffer(rest[:k * 4 * n], np.float32).reshape(k, n)
            rest = rest[k * 4 * n:]
            lv.append(20 * np.log10(np.sqrt((x ** 2).mean(1)) + 1e-7))
            say(min(0.99, sum(map(len, lv)) * STEP / max(1.0, info["duration"])), "Ton wird gelesen")
    finally:
        ff.kill(p)
        p.stdout.close()
        p.wait()
    if not lv:
        raise FT.ToolError("Diese Tonspur ließ sich nicht lesen.")
    lv = np.concatenate(lv)
    got = quiet_spans(lv, least)
    end = len(lv) * STEP
    where = lambda x, y: "am Anfang" if x < 1 else "am Ende" if y > end - 1 else "mitten im Film"
    if not got:
        return dict(text=f"Keine Stille ab {least:g} Sekunden.".replace(".", ",", 1) if least % 1 else f"Keine Stille ab {least:g} Sekunden.")
    return dict(text="Eine stille Stelle." if len(got) == 1 else f"{len(got)} stille Stellen, zusammen {sum(y - x for x, y in got):.0f} Sekunden.", lines=[f"{ff.fmt_time(x, ms=False)}: {y - x:.1f} s, {where(x, y)}" for x, y in got[:60]] + ([f"und {len(got) - 60} weitere"] if len(got) > 60 else []))


# ---------------------------------------------------------------------------- Lesetempo
def letters(t):
    return len(re.sub(r"\s+", " ", re.sub(r"<[^>]+>|\{[^}]*\}", "", t)).strip())


def slower(cues, most, least=1.0, gap=0.08):
    """Zu kurze Zeilen stehen länger, soweit vor der nächsten Platz ist: (Zeilen, [(Zeit, Zeichen je Sekunde vorher, nachher, Text)])"""
    out, told = [], []
    for i, (a, b, t) in enumerate(cues):
        n, dur = letters(t), max(0.05, b - a)
        want = max(n / most, min(least, dur + 0.5))
        if n / dur > most * 1.02 or dur < least * 0.8:
            room = cues[i + 1][0] - gap if i + 1 < len(cues) else a + want
            new = max(b, min(a + want, room))
            told.append((a, n / dur, n / (new - a), t))
            b = new
        out.append((a, b, t))
    return out, told


def pace(path, q, say):
    import tempfile
    from .subtools import _read
    most = FT._num(q.get("most") or 20, "Zeichen je Sekunde", 8, 40)
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        cues, _lang, stem = _read(path, q, td, say)
    cues = sorted(cues)
    new, told = slower(cues, most)
    if not told:
        return dict(text="Alle Zeilen stehen lange genug.", out=None)
    fast = sorted(told, key=lambda x: -x[1])[:15]
    lines = [f"{ff.fmt_time(a, ms=False)}: {x:.0f} Zeichen je Sekunde" + (f", danach {y:.0f}" if q.get("fix") else "") + " – " + " / ".join(t.splitlines())[:70] for a, x, y, t in sorted(fast)]
    left = sum(y > most * 1.02 for _, _, y, _ in told)
    longer = sum(x - y > 0.5 for _, x, y, _ in told)
    if not q.get("fix"):
        return dict(text=f"{len(told)} von {len(cues)} Zeilen wechseln zu schnell. Bei {len(told) - left} davon ist genug Platz, sie länger zu zeigen.", out=None, lines=lines)
    p = FT.fresh(stem + ".lesbar.srt")
    O.write_srt(new, p)
    return dict(text=f"{longer} Zeilen stehen jetzt länger. {left} bleiben zu schnell, weil gleich die nächste kommt.", out=p, lines=lines)


# ---------------------------------------------------------------------------- Handy
def phone(path, q, say):
    info = ff.probe(path)
    if not info["video"]:
        raise FT.ToolError("Diese Datei hat kein Bild.")
    a = FT._time(q["start"], "Beginn") if str(q.get("start") or "").strip() else 0.0
    n = FT._num(q.get("mins") or 0, "Minuten", 0, 600) * 60 or info["duration"] - a
    n = min(n, info["duration"] - a)
    if n <= 0:
        raise FT.ToolError("Der Beginn liegt hinter dem Ende des Films.")
    snd = ["-map", f"0:a:{FT._track(info, q.get('track'))['rel']}", "-c:a", "aac", "-b:a", "96k", "-ac", "2"] if info["audio"] else []
    out = FT._make(["-ss", f"{a:.3f}", "-i", path, "-t", f"{n:.2f}", "-map", "0:V:0", *snd, "-vf", "yadif=deint=interlaced,scale='min(854,iw*sar)':-2,setsar=1,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-profile:v", "main",
                    "-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart"], FT.beside(path, "fürs Handy", ".mp4"), n, say, "Kleine Fassung wird geschrieben", 0.9 * n)
    return dict(text=f"{n / 60:.0f} Minuten in {os.path.getsize(out) / 1e6:.0f} MB.", out=out)


# ---------------------------------------------------------------------------- Szene nach Bild
def _plain(x):
    """Schwarze Ränder weg, dann klein, ohne Helligkeit und Kontrast: So passen auch Fotos vom Bildschirm und Bilder anderer Auflösung"""
    from PIL import Image
    x = np.asarray(x, np.float32)
    for _ in range(2):
        rows, cols = np.flatnonzero(x.max(1) > 28), np.flatnonzero(x.max(0) > 28)
        if len(rows) > 0.4 * x.shape[0] and len(cols) > 0.4 * x.shape[1]:
            x = x[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    v = np.asarray(Image.fromarray(x.clip(0, 255).astype(np.uint8)).resize((W, H), Image.BOX), np.float32).ravel()
    v = v - v.mean()
    s = float(np.linalg.norm(v))
    return v / s if s > 60 else None


def _frames(path, rel, args, say=None, dur=0.0, every=0.0):
    """[(Zeit, Merkmal)] der gewählten Bilder, höchstens eines je every Sekunden"""
    thin = f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{every})'," if every else ""
    w, h, out = 160, 90, []
    p = ff.popen([ff.FFMPEG, "-hide_banner", "-nostdin", *args, "-copyts", "-i", path, "-map", f"0:V:{rel}", "-vf", f"{thin}scale={w}:{h}:flags=area,format=gray,showinfo=checksum=0", "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, **ff._POPEN_KW)
    import threading
    ts = []
    t = threading.Thread(target=lambda: [ts.append(float(m[1])) for l in p.stderr if (m := re.search(rb"pts_time:\s*([\d.]+)", l))], daemon=True)
    t.start()
    try:
        while len(b := p.stdout.read(w * h)) == w * h:
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            out.append(_plain(np.frombuffer(b, np.uint8).reshape(h, w)))
            if say and ts and len(out) % 40 == 0:
                say(min(0.9, 0.9 * ts[-1] / max(1.0, dur)), "Bilder werden verglichen")
    finally:
        ff.kill(p)
        p.wait()
        t.join(5)
        p.stdout.close()
        p.stderr.close()
    return [(x, v) for x, v in zip(ts, out) if v is not None]


def _hits(path, rel, want, got, say):
    """Die besten Stellen, danach Bild für Bild genau bestimmt: [(Zeit, Ähnlichkeit)]"""
    best, fine = [], []
    s = np.array([float(v @ want) for _, v in got])
    for i in np.argsort(-s):
        if all(abs(got[i][0] - t) > 4 for t, _ in best):
            best.append((got[i][0], float(s[i])))
        if len(best) == 6:
            break
    for k, (t, _) in enumerate(best):
        say(0.9 + 0.1 * k / len(best), "Treffer werden genau bestimmt")
        a = max(0.0, t - 3)
        near = _frames(path, rel, ["-ss", f"{a:.3f}", "-to", f"{t + 3:.3f}"])
        if near:
            x, v = max(near, key=lambda z: float(z[1] @ want))
            fine.append((x, float(v @ want)))
    return sorted(fine, key=lambda x: -x[1])


def scene(path, q, say):
    from PIL import Image
    pic = str(q.get("picture") or "")
    if not os.path.isfile(pic):
        raise FT.ToolError("Wähle zuerst ein Bild aus der gesuchten Szene.")
    try:
        with Image.open(pic) as im:
            want = _plain(im.convert("L").resize((320, max(20, round(320 * im.height / im.width)))))
    except OSError:
        raise FT.ToolError("Dieses Bild lässt sich nicht öffnen.") from None
    if want is None:
        raise FT.ToolError("Auf diesem Bild ist zu wenig zu erkennen.")
    info = ff.probe(path)
    if not info["video"]:
        raise FT.ToolError("Diese Datei hat kein Bild.")
    rel, dur = info["video"][0]["rel"], info["duration"]
    fine = _hits(path, rel, want, _frames(path, rel, ["-skip_frame", "nointra"], say, dur, 0.4), say)
    if not fine or fine[0][1] < 0.965:                      # kurze Einstellungen haben oft kein Schlüsselbild: noch einmal, zwei Bilder je Sekunde
        fine = sorted(fine + _hits(path, rel, want, _frames(path, rel, ["-skip_frame", "noref"], say, dur, 0.4), say), key=lambda x: -x[1])
    out = []
    for t, v in fine:
        if all(abs(t - u) > 2 for u, _ in out):
            out.append((t, v))
    name = lambda v: "sehr wahrscheinlich" if v > 0.95 else "wahrscheinlich" if v > 0.85 else "möglich"
    good = [x for x in out if x[1] > 0.7][:4]
    if not fine:
        raise FT.ToolError("In diesem Film ließ sich kein Bild auswerten.")
    if not good:
        return dict(text="Diese Szene kommt in dem Film nicht erkennbar vor.")
    return dict(text=f"Am besten passt {ff.fmt_time(good[0][0], ms=False)}, {name(good[0][1])}.", lines=[f"{ff.fmt_time(t, ms=False)}: {name(v)}, Ähnlichkeit {v * 100:.0f} %" for t, v in good])


F = FT.F
TOOLS = dict(
    silent=dict(name="Stille Stellen finden", group="Prüfen", text="Nennt alle Stellen, an denen eine Tonspur ganz verstummt, etwa nach Aussetzern oder wo ein Stück fehlt.", run=silent, go="Suchen", fields=[F("track", "Tonspur", "track"), F("secs", "Ab Sekunden", "number", value=2)]),
    pace=dict(name="Lesetempo prüfen", group="Untertitel", text="Nennt Zeilen, die zu schnell wieder verschwinden, und zeigt sie auf Wunsch länger, soweit vor der nächsten Platz ist.", run=pace, go="Prüfen", subs=True,
              fields=[F("track", "Nummer der Untertitelspur", "number", value=1), F("most", "Höchstens so viele Zeichen je Sekunde", "number", value=20), F("fix", "Zeilen länger zeigen und neu speichern", "flag")]),
    phone=dict(name="Kleine Fassung fürs Handy", group="Film", text="Schreibt den Film oder einen Teil davon klein als MP4, zum Ansehen unterwegs oder zum Zeigen.", run=phone, go="Schreiben",
               fields=[F("track", "Tonspur", "track"), F("start", "Beginn, leer für den Anfang", "text", hint="0:10:00"), F("mins", "Minuten, 0 für den ganzen Film", "number", value=0)]),
    scene=dict(name="Szene nach Bild finden", group="Prüfen", text="Du hast ein Standbild oder Bildschirmfoto und suchst die Stelle im Film? DubSplice nennt die Zeit. Das Bild bleibt auf deinem Rechner.", run=scene, go="Suchen", fields=[F("picture", "Bild aus der Szene", "file")]),
)
FT.TOOLS.update(TOOLS)
