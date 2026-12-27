"""Eine Tonspur auffrischen, ganz ohne Anpassen: Brummen, Pfeifton, Knackser, übersteuerte Spitzen und Rauschen.

Geschrieben wird eine Kopie neben dem Film: Die aufgefrischte Spur steht vorn, die bisherigen bleiben dahinter, Bild und Untertitel werden nur kopiert. Der
Ton bleibt auf den Abtastwert an seinem Platz. Aus einer reinen Tondatei wird wieder eine."""
import os
import re
import subprocess
import tempfile
import wave

import numpy as np

from . import ff, restore as RS, soundfix as SX

KINDS = ("hum", "whistle", "clicks", "clip")
SAME = {"ac3": 640, "eac3": 1024, "aac": 512}          # diese Formate bleiben, höchstens mit so vielen kbit/s. Alles andere wird FLAC


def _codec(a):
    """So wird die neue Spur geschrieben: im Format der alten, etwas großzügiger, denn sie wird ein zweites Mal gepackt"""
    if a["codec"] not in SAME or a["channels"] > 6:
        return ["-c:a", "flac", "-compression_level", "5"]
    kb = max(96 * a["channels"], int((a.get("bit_rate") or 0) / 1000 * 1.25))
    steps = (192, 224, 256, 320, 384, 448, 512, 640, 768, 1024)
    return ["-c:a", a["codec"], "-b:a", f"{min(SAME[a['codec']], next((x for x in steps if x >= kb), 1024))}k"]


def _decoded(path, rel, a, out, pre=(), start=None, secs=None, first=None, n=None):
    """Tonspur oder ein Stück davon als FLAC. start und secs in Sekunden, first und n auf den Abtastwert genau"""
    flt = list(pre) + ([f"atrim=start_sample={first}:end_sample={first + n}", "asetpts=PTS-STARTPTS"] if n else [])
    p, r = ff.cached_audio(path, rel)
    ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", *(["-ss", f"{start:.3f}", "-t", f"{secs:.3f}"] if secs else []), "-i", p, "-map", f"0:a:{r}", "-vn", "-sn", "-dn", *(["-af", ",".join(flt)] if flt else []),
            "-ar", str(a["sample_rate"]), "-c:a", "flac", "-sample_fmt", "s32", "-compression_level", "1", out])
    return out


def measured(path, rel, a, want, tones=(), pre=()):
    """Was ist zu tun? (Filter, Sätze). tones: Störtöne von Hand, in Hz"""
    flt, told = SX.plan(path, rel, a, set(want) & {"hum", "whistle", "clicks"}, pre)
    for f in tones:
        if not 20 <= f <= min(20000, a["sample_rate"] / 2 - 100):
            raise ValueError("Ein Störton muss zwischen 20 und 20000 Hz liegen.")
        flt.append(f"bandreject=f={f:.1f}:width_type=h:w={max(6.0, 0.01 * f):.1f}")
        told.append(f"Störton bei {f:.0f} Hz entfernt")
    return flt, told


def _chain(src, k, a, pre, flt, want, level, td, say=lambda f, t="": None):
    """Alles nacheinander auf eine Datei anwenden. Rückgabe: (Datei, Spur, Sätze, wurde etwas getan?)"""
    told, done = [], False
    if "clip" in want:
        o = os.path.join(td, "1.mka")
        secs = RS.declip(src, k, a, o, list(pre), lambda f: say(0.3 * f, "Übersteuerte Spitzen werden gesucht"))
        if secs:
            src, k, pre, done = o, 0, (), True
            told.append(f"übersteuerte Spitzen an Stellen von zusammen {secs:.0f} s rekonstruiert")
    if flt:
        o = os.path.join(td, "2.flac")
        SX.apply(src, k, a, flt, o, pre, lambda f: say(0.3 + 0.2 * f, "Fehler der Tonspur werden berichtigt"))
        src, k, pre, done = o, 0, (), True
    if level:
        o = os.path.join(td, "3.flac")
        RS.clean(src, k, a, o, level, pre, lambda f: say(0.5 + 0.5 * f, "Rauschen wird gemindert"))
        src, k, pre, done = o, 0, (), True
        told.append("Rauschen " + ("vorsichtig" if level == "light" else "kräftig") + " gemindert")
    return src, k, told, done


def _around(u, w, dur):
    """Gemessen wird auch bei einer kurzen Stelle an gut einer Minute, sonst lassen sich Töne nicht von Musik unterscheiden"""
    more = max(0.0, 75.0 - (w - u)) / 2
    a = max(0.0, min(u - more, dur - 75.0))
    return a, min(dur, max(w + more, a + 75.0)) - a


def _raw(path, a):
    r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-i", path, "-map", "0:a:0", "-ac", str(a["channels"]), "-ar", str(a["sample_rate"]), "-f", "f32le", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW).stdout
    return np.frombuffer(r[:len(r) // (4 * a["channels"]) * 4 * a["channels"]], np.float32).reshape(-1, a["channels"])


def _patch(film, rel, a, pre, spans, want, level, tones, td, say):
    """Nur die Abschnitte spans bearbeiten, alles andere bleibt auf den Abtastwert gleich. An den Rändern wird 50 ms überblendet"""
    sr, ch = a["sample_rate"], a["channels"]
    say(0.05, "Tonspur wird gelesen")
    full = _decoded(film, rel, a, os.path.join(td, "ganz.flac"), pre)
    dur, told, fixed = ff.probe(full)["duration"], [], []
    for n, (u, w) in enumerate(spans):
        u, w = max(0.0, u), min(dur, w)
        if w - u < 0.3:
            raise ValueError("Ein Abschnitt muss mindestens 0,3 Sekunden lang sein und im Film liegen.")
        say(0.15 + 0.6 * n / len(spans), f"Abschnitt {n + 1} von {len(spans)}")
        with tempfile.TemporaryDirectory(dir=td) as sub:
            near = _decoded(full, 0, a, os.path.join(sub, "nah.flac"), (), *_around(u, w, dur))
            flt, said = measured(near, 0, a, want, tones)
            lead = min(2.0, u)
            first, n_ = int((u - lead) * sr), int((w - u + lead + 2.0) * sr)
            cut = _decoded(full, 0, a, os.path.join(sub, "stueck.flac"), first=first, n=n_)
            src, _, more, done = _chain(cut, 0, dict(a, duration=n_ / sr), (), flt, want, level, sub)
            told += [f"{ff.fmt_time(u, ms=False)}–{ff.fmt_time(w, ms=False)}: " + ", ".join(said + more)]
            if done:
                k = int(u * sr) - first
                fixed.append((int(u * sr), _raw(src, a)[k:k + int((w - u) * sr)].copy()))
    if not fixed:
        return full, told, False
    out, f = os.path.join(td, "geflickt.flac"), int(0.05 * sr)
    r = ff.popen([ff.FFMPEG, "-v", "error", "-nostdin", "-i", full, "-f", "f32le", "pipe:1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
    w = ff.popen([ff.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "-i", "pipe:0", "-c:a", "flac", "-sample_fmt", "s32", "-compression_level", "3", out], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
    at, size = 0, 10 * sr * ch * 4
    try:
        while b := r.stdout.read(size):
            x = np.frombuffer(b, np.float32).reshape(-1, ch).copy()
            for p, y in fixed:
                lo, hi = max(at, p), min(at + len(x), p + len(y))
                if lo < hi:
                    i = np.arange(lo - p, hi - p)
                    g = np.clip(np.minimum(i + 1, len(y) - i) / min(f, len(y) // 2), 0, 1).astype(np.float32)[:, None]
                    x[lo - at:hi - at] = x[lo - at:hi - at] * (1 - g) + y[i] * g
            w.stdin.write(x.tobytes())
            at += len(x)
            say(0.75 + 0.1 * min(1.0, at / sr / dur), "Abschnitte werden eingesetzt")
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
        w.stdin.close()
        if w.wait():
            raise RuntimeError("Die Tonspur konnte nicht geschrieben werden.")
    finally:
        for p in (r, w):
            if p.poll() is None:
                ff.kill(p)
                p.wait()
        r.stdout.close()
    return out, told, True


def sample(film, rel, want, level, t, folder, tones=(), length=12.0, spans=(), say=lambda f, t="": None, known=None):
    """Hörprobe ab t, ohne den Film zu schreiben: vorher.wav, nachher.wav und entfernt.wav (was dazwischen verschwunden ist, lauter gemacht).
    known: Ergebnis von measured vom letzten Mal. Rückgabe: dict(told, known, louder = so viel lauter ist entfernt.wav, in dB)"""
    info = ff.probe(film)
    if not 0 <= rel < len(info["audio"]):
        raise ValueError("Diese Tonspur gibt es nicht.")
    a, dur = info["audio"][rel], info["duration"] or 0.0
    t = max(0.0, min(t, dur - length))
    lead = min(t, 40.0)                         # das Entrauschen lernt aus der Umgebung
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        say(0.05, "Brummen und Pfeiftöne werden gemessen")
        if known is None:
            hit = next(((u, w) for u, w in spans if u <= t + length and w >= t), None)
            if spans and hit is None:
                raise ValueError("Die Hörprobe liegt außerhalb der gewählten Abschnitte.")
            known = measured(_decoded(film, a["rel"], a, os.path.join(td, "nah.flac"), (), *_around(*hit, dur)), 0, a, want, tones) if hit else measured(film, a["rel"], a, want, tones, tuple(ff.gap_filter(film, a["rel"])))
        say(0.6, "Hörprobe wird gerechnet")
        cut = _decoded(film, a["rel"], a, os.path.join(td, "stueck.flac"), (), t - lead, lead + length + 40.0)
        src, _, more, done = _chain(cut, 0, dict(a, duration=lead + length + 40.0), (), known[0], want, level, td)
        x, y = _raw(cut, a), _raw(src, a)
    if not done:
        raise ValueError("An dieser Tonspur gibt es nichts zu tun: " + ", ".join(known[1]) + ".")
    i, n = int(lead * a["sample_rate"]), int(length * a["sample_rate"])
    x, y = x[i:i + n], y[i:i + n]
    if len(x) < a["sample_rate"] or len(x) != len(y):
        raise ValueError("An dieser Stelle gibt es keinen Ton.")
    x, y = (z if z.shape[1] <= 2 else np.stack([z[:, 0] + 0.7 * z[:, 2], z[:, 1] + 0.7 * z[:, 2]], 1) for z in (x, y))
    top = min(4.0, 0.9 / max(0.02, float(np.abs(x).max())))         # beide gleich verstärkt
    gone = x - y
    up = min(30.0, 0.5 / max(1e-4, float(np.percentile(np.abs(gone), 99.9))))
    for name, z in (("vorher", x * top), ("nachher", y * top), ("entfernt", gone * up)):
        with wave.open(os.path.join(folder, name + ".wav"), "wb") as f:
            f.setnchannels(z.shape[1])
            f.setsampwidth(2)
            f.setframerate(a["sample_rate"])
            f.writeframes((np.clip(z, -1, 1) * 32767).astype("<i2").tobytes())
    say(1.0, "Fertig")
    return dict(told=known[1] + more, known=known, louder=max(0, round(20 * np.log10(up / top))))


def build(film, rel=0, want=KINDS, level="", out=None, say=lambda f, t="": None, tones=(), spans=()):
    """want: Menge aus KINDS, level: Rauschen mindern ("", light, strong), tones: eigene Störtöne in Hz, spans: nur diese Abschnitte [(von, bis)] in Sekunden.
    Rückgabe: dict(out, told, film, track, was)"""
    info = ff.probe(film)
    if not 0 <= rel < len(info["audio"]):
        raise ValueError("Diese Tonspur gibt es nicht.")
    a, base = info["audio"][rel], os.path.splitext(film)[0]
    picture = bool(info["video"])
    out = out or base + " - Ton aufgefrischt" + (".mkv" if picture else ".flac")
    if os.path.abspath(out) == os.path.abspath(film):
        raise ValueError("Die Quelle wird nie überschrieben.")
    with tempfile.TemporaryDirectory(prefix="_auffrischen_", dir=os.path.dirname(os.path.abspath(out))) as td:
        pre, k = tuple(ff.gap_filter(film, a["rel"])), 0
        if spans:
            src, told, done = _patch(film, a["rel"], a, pre, sorted(spans), want, level, tones, td, say)
        else:
            say(0.02, "Brummen und Pfeiftöne werden gemessen")
            flt, told = measured(film, a["rel"], a, want, tones, pre)
            src, k, more, done = _chain(film, a["rel"], a, pre, flt, want, level, td, lambda f, t="": say(0.1 + 0.75 * f, t))
            told += more
        if not done:
            raise ValueError("An dieser Tonspur gibt es nichts zu tun: " + ", ".join(told) + ".")
        say(0.88, "Datei wird geschrieben")
        part = out + ".neu" + os.path.splitext(out)[1]
        try:
            if not picture:
                ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", src, "-c:a", "flac", part])
            else:
                new = os.path.join(td, "neu.mka")
                ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", src, "-map", f"0:a:{k}", *_codec(a), new])
                late = a["start_time"] - info["start_time"]
                cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", film, "-itsoffset", f"{late:.6f}", "-i", new, "-map", "0:V?", "-map", "1:a", "-map", "0:a", "-map", "0:s?", "-map", "0:t?", "-c", "copy", "-map_chapters", "0",
                       "-metadata:s:a:0", f"language={a.get('lang') or 'und'}", "-metadata:s:a:0", "title=" + ((a.get("title") or "").strip() + " (aufgefrischt)").strip(), "-disposition:a:0", "default"]
                for n in range(len(info["audio"])):
                    cmd += [f"-disposition:a:{n + 1}", "0"]
                ff.run(cmd + ["-default_mode", "infer_no_subs", part])
            os.replace(part, out)
        finally:
            if os.path.exists(part):
                os.remove(part)
    say(1.0, "Fertig")
    return dict(out=out, told=told, track=0, was=rel + 1 if picture else None, film=film)


def text(r):
    s = ", ".join(r["told"])
    return s[:1].upper() + s[1:] + ". Gespeichert neben dem Film, die bisherige Tonspur ist noch dabei." if r["was"] is not None else s[:1].upper() + s[1:] + ". Gespeichert neben der Tondatei."


def tones(t):
    """„440, 9000“ -> [440.0, 9000.0]"""
    try:
        return [float(x.replace(",", ".")) for x in re.split(r"[;\s]+|,\s+|,(?=\d{3,})", str(t or "").replace("Hz", " ").strip()) if x][:12]
    except ValueError:
        raise ValueError("Störtöne bitte als Zahlen in Hz angeben, zum Beispiel 9000.") from None


def spans(t):
    """„0:10:00-0:12:30, 1:02:03-1:02:09“ -> [(600.0, 750.0), …]"""
    from . import clip as CL
    out = []
    for x in filter(None, re.split(r"\s*[,;\n]\s*", str(t or "").strip())):
        u, *w = [CL.parse(y.strip()) for y in re.split(r"\s*(?:-|–|bis)\s*", x)]
        if len(w) != 1 or u is None or w[0] is None or w[0] <= u:
            raise ValueError("Abschnitte bitte so angeben: 0:10:00-0:12:30, mehrere mit Komma.")
        out.append((float(u), float(w[0])))
    if any(b[0] < a[1] for a, b in zip(sorted(out), sorted(out)[1:])):
        raise ValueError("Die Abschnitte dürfen sich nicht überschneiden.")
    return out
