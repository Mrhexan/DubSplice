"""Langfassung als Projekt fürs Schnittprogramm: Die Szenen liegen schon an ihrem Platz, geschnitten ist noch nichts.

Beide Filme kommen als ganze Dateien mit, die andere Fassung schon in Tempo, Bildrate und Ausschnitt des Films. So lässt sich jede Kante im Schnittprogramm
frei ziehen, davor und dahinter ist Material. Ordner und Pfade stehen in keinem der Projekte."""
import gc
import os
import shutil
from fractions import Fraction
from types import SimpleNamespace

import numpy as np

from . import ff, longcut as LC, studio as SD, titles as TT, translate as TR
from .jobs import de_pre, safe_name

HELP = ("Projekt.xml: für DaVinci Resolve und Premiere Pro, dort importieren. Fragt das Programm nach den Dateien, diesen Ordner wählen.", "Projekt.mlt: für Shotcut, einfach öffnen.", "",
        "Oben liegen der Film und die eingesetzten Szenen auf zwei Bildspuren, darunter ihr Ton. Jede Kante lässt sich ziehen: Beide Filme sind ganz dabei.",
        "Bild und Ton einer Szene sind einzelne Clips. Verschiebst du eine Szene, nimm beide zusammen.",
        "Die Marker nennen jede Szene. „Übergang ansehen“ heißt: Dort war das Bild nicht eindeutig.",
        "Die Farben der eingesetzten Szenen sind nicht angeglichen, das macht nur die fertige Langfassung von DubSplice.", "")


def _constant(path, v, fps):
    """Lässt sich das Bild unverändert übernehmen? Nur wenn es gleichmäßig in genau der Bildrate des Projekts läuft"""
    if v["codec"] not in SD.COPY:
        return False
    try:
        return abs(float(Fraction(v.get("fps") or "0")) - float(fps)) < 1e-3
    except (ValueError, ZeroDivisionError):
        return False


def _film(p, look, out, say):
    """Bild des Films als MP4 -> Beginn des Bildes in der Datei (s)"""
    v, fps, dur = p["ie"]["video"][0], look["fps"], p["ie"]["duration"]
    if not look["ref"] and _constant(p["ref"], v, fps):
        SD._picture(p["ref"], v, out, dur, say)
        return max(0.0, (v.get("start_time") if v.get("start_time") is not None else p["ie"]["start_time"]) - p["ie"]["start_time"])
    _encode(p["ref"], f"{look['ref']}fps=fps={fps}:start_time=0:round=near,setsar=1,format=yuv420p", fps, out, dur, say)
    return 0.0


def _encode(src, vf, fps, out, dur, say):
    ff.run_progress([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", src, "-map", "0:V:0", "-an", "-sn", "-dn", "-map_chapters", "-1", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-r", str(fps),
                     "-g", str(max(1, round(fps))), "-bf", "0", "-video_track_timescale", str(fps.numerator if fps.numerator > 1000 else fps.numerator * 1000), "-movflags", "+faststart", out], dur, say)


def _wav(m, pad, out):
    """PCM als WAV, vorn um pad Sekunden aufgefüllt oder gekürzt, damit Bild und Ton denselben Nullpunkt haben"""
    ch, k = m.shape[1], int(round(pad * LC.SR))
    w = ff.popen([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-f", "s16le", "-ar", str(LC.SR), "-ac", str(ch), "-i", "pipe:0", "-c:a", "pcm_s16le", "-rf64", "auto", out], stdin=LC.subprocess.PIPE, stderr=LC.subprocess.DEVNULL, **ff._POPEN_KW)
    try:
        while k > 0:
            n = min(k, LC.SR * 10)
            w.stdin.write(np.zeros((n, ch), "<i2").tobytes())
            k -= n
        for i in range(-k, len(m), LC.SR * 30):
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            w.stdin.write(np.ascontiguousarray(m[i:i + LC.SR * 30]).tobytes())
        w.stdin.close()
        if w.wait():
            raise RuntimeError("Eine Tondatei ließ sich nicht schreiben.")
    finally:
        if w.poll() is None:
            ff.kill(w)
            w.wait()


def build(project, pick=None, trim=None, out=None, say=lambda f, t="": None):
    """Paket schreiben. pick, trim wie in longcut.build. out: Zielordner, sonst neben den Film. -> dict(folder, scenes, seconds, size, text)"""
    p = LC.load(project)
    xs, _ = LC._prepare(p, lambda f, t="": say(2.0 * f, t), pick=pick)
    if not xs:
        raise ValueError(("Die anzupassende Fassung hat keine zusätzlichen Szenen, die sich einsetzen lassen. " + LC._there(p["known"])).strip())
    look = LC.looks(p)
    fps, r = look["fps"], p["r"]
    xs, _, box, _ = LC._fitted(p, xs, trim)
    line = LC.timeline(xs, float(p["data"]["E_dur"]), fps)
    v = p["ie"]["video"][0]
    w, h = v["width"] // 2 * 2, v["height"] // 2 * 2
    base = out or os.path.dirname(os.path.abspath(p["ref"]))
    title, year = TT.label(os.path.basename(p["ref"]))
    name = (safe_name(title) or "Film") + (f" ({year})" if year else "")
    folder, k = os.path.join(base, f"{name} - Langfassung Schnittprojekt"), 1
    while os.path.exists(folder):
        k += 1
        folder = os.path.join(base, f"{name} - Langfassung Schnittprojekt {k}")
    long = p["ie"]["duration"] + p["ig"]["duration"] * r
    need = os.path.getsize(p["ref"]) * 1.2 + os.path.getsize(p["adj"]) * 2 + long * LC.SR * 2 * 2 * 3
    if shutil.disk_usage(base).free < need + 1e9:
        raise ValueError(f"Dafür braucht es etwa {need / 1e9:.0f} GB freien Platz. Wähle einen anderen Ordner oder räume auf.")
    other, ref = TR.lang_name(p["job"].get("adj_lang") or "de"), TR.lang_name(p["job"].get("ref_lang") or "en")
    F = dict(film="Film.mp4", adj="Andere Fassung.mp4", dub=f"Film {other}.wav", orig=f"Film {ref}.wav", adjs="Andere Fassung.wav")
    at = lambda k: os.path.join(folder, F[k])
    os.makedirs(folder)
    made = False
    try:
        zero = _film(p, look, at("film"), lambda f: say(0.25 + 0.25 * f, "Bild des Films"))
        _encode(p["adj"], f"{look['adj']}setpts=PTS*{r:.8f},fps=fps={fps}:start_time=0:round=near,{LC._place(p, box, 'auto', w, h)},setsar=1,format=yuv420p", fps, at("adj"), p["ig"]["duration"], lambda f: say(0.5 + 0.3 * f, "Bild der anderen Fassung"))
        say(0.8, "Ton wird ausgelesen")
        with ff.workdir("dubsplice_lang_", None) as tmp:
            own = adjs = None
            try:
                da, tracks = p["ig"]["audio"][p["job"]["de_track"]], p["ie"]["audio"]
                tempo = de_pre(SimpleNamespace(channel_map=p["job"].get("channel_map") or "", keep_pitch=p["job"].get("keep_pitch", False), de_track=p["job"]["de_track"], _de_ts="mpegts" in p["ig"]["format_name"]), Fraction(*p["data"]["ratio"]), da)
                own, adjs = LC._pcm(p["ref"], 0, os.path.join(tmp, "a.pcm"), 2), LC._pcm(p["adj"], p["job"]["de_track"], os.path.join(tmp, "b.pcm"), 2, tempo)
                gain = LC._levels(p, xs, own, adjs)
                _wav(own, p["oe"] - zero, at("dub"))
                _wav(adjs, p["og"] * r, at("adjs"))
                own = adjs = None
                gc.collect()
                rel = next((k for k, t in enumerate(tracks) if k and TR.lang_from_tag(t["lang"]) == (p["job"].get("ref_lang") or "en")), None)
                if rel is not None:
                    own = LC._pcm(p["ref"], rel, os.path.join(tmp, "c.pcm"), 2)
                    _wav(own, tracks[rel]["start_time"] - p["ie"]["start_time"] - zero, at("orig"))
            finally:
                own = adjs = None
                gc.collect()
        say(0.96, "Projekt wird geschrieben")
        q = float(fps)
        A, B = [s for s in line if s["kind"] == "ref"], [s for s in line if s["kind"] == "adj"]
        T = lambda ss, names, db=None: [(s["n0"] / q, s["n1"] / q, db[s["x"]] if db else 0.0, names(i, s)) for i, s in enumerate(ss, 1)]
        film_at, secs, adj_secs = [s["a"] + p["oe"] - zero for s in A], p["ie"]["duration"] - zero, p["ig"]["duration"] * r
        scene = lambda i, s: f"Szene {s['x'] + 1}"
        dbs = [20 * float(np.log10(g)) if g > 0 else 0.0 for g in gain]
        tr = [dict(name="Film", file=F["film"], ch=0, on=True, video=True, secs=secs, starts=film_at, clips=T(A, lambda i, s: f"Film {i}")),
              dict(name="Eingesetzte Szenen", file=F["adj"], ch=0, on=True, video=True, secs=adj_secs, starts=[xs[s["x"]]["p0"] * r for s in B], clips=T(B, scene)),
              dict(name=f"Film {other}", file=F["dub"], ch=2, on=True, secs=secs, starts=film_at, clips=T(A, lambda i, s: f"Film {i}")),
              dict(name="Eingesetzte Szenen, Ton", file=F["adjs"], ch=2, on=True, secs=adj_secs, starts=[s["a"] + p["og"] * r for s in B], clips=T(B, scene, dbs))]
        if rel is not None:
            tr.append(dict(name=f"Film {ref}, zum Vergleich", file=F["orig"], ch=2, on=False, secs=secs, starts=film_at, clips=T(A, lambda i, s: f"Film {i}")))
        end = line[-1]["n1"] / q
        marks = [dict(a=s["n0"] / q, b=s["n1"] / q, name=scene(0, s), note="" if xs[s["x"]]["exact"] == 3 else "Übergang ansehen", color=SD.BLUE if xs[s["x"]]["exact"] == 3 else SD.YELLOW) for s in B]
        for f, t in (("Projekt.xml", SD.xmeml(name, fps, end, tr, marks, (w, h))), ("Projekt.mlt", SD.shotcut(name, fps, end, tr, marks, (w, h)))):
            with open(os.path.join(folder, f), "w", encoding="utf-8", newline="") as g:
                g.write(t)
        from .wording import english
        for f, tell in (("Liesmich.txt", str), ("Readme.txt", english)):
            with open(os.path.join(folder, f), "w", encoding="utf-8", newline="") as g:
                g.write("\r\n".join([f"{name}, Langfassung", "", *(tell(t) if t else "" for t in HELP)]))
        made = True
    finally:
        if not made:
            ff.remove_tree(folder)
    size, secs = sum(os.path.getsize(os.path.join(folder, f)) for f in os.listdir(folder)), sum((s["n1"] - s["n0"]) / q for s in B)
    say(1.0, "Fertig")
    gb = f"{size / 1e9:.1f}".replace(".", ",")
    return dict(folder=folder, scenes=len(B), seconds=secs, size=size, line=line, xs=xs, text=f"{len(B)} Szene{'n' if len(B) != 1 else ''} eingesetzt, zusammen {ff.fmt_time(secs, ms=False)}. Das Projekt für DaVinci Resolve, Premiere Pro und Shotcut liegt im Ordner {os.path.basename(folder)} ({gb} GB).")
