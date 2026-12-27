"""Eine Tonspur auffrischen, ganz ohne Anpassen: Brummen, Pfeifton, Knackser, übersteuerte Spitzen und Rauschen.

Geschrieben wird eine Kopie neben dem Film: Die aufgefrischte Spur steht vorn, die bisherigen bleiben dahinter, Bild und Untertitel werden nur kopiert. Der
Ton bleibt auf den Abtastwert an seinem Platz. Aus einer reinen Tondatei wird wieder eine."""
import os
import tempfile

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


def build(film, rel=0, want=KINDS, level="", out=None, say=lambda f, t="": None):
    """want: Menge aus KINDS, level: Rauschen mindern ("", light, strong). Rückgabe: dict(out, told, film, track, was)"""
    info = ff.probe(film)
    if not 0 <= rel < len(info["audio"]):
        raise ValueError("Diese Tonspur gibt es nicht.")
    a, base = info["audio"][rel], os.path.splitext(film)[0]
    told, picture = [], bool(info["video"])
    out = out or base + " - Ton aufgefrischt" + (".mkv" if picture else ".flac")
    if os.path.abspath(out) == os.path.abspath(film):
        raise ValueError("Die Quelle wird nie überschrieben.")
    with tempfile.TemporaryDirectory(prefix="_auffrischen_", dir=os.path.dirname(os.path.abspath(out))) as td:
        src, k, pre, done = film, a["rel"], tuple(ff.gap_filter(film, a["rel"])), False
        if "clip" in want:
            o = os.path.join(td, "1.mka")
            secs = RS.declip(src, k, a, o, list(pre), lambda f: say(0.25 * f, "Übersteuerte Spitzen werden gesucht"))
            if secs:
                src, k, pre, done = o, 0, (), True
                told.append(f"übersteuerte Spitzen an Stellen von zusammen {secs:.0f} s rekonstruiert")
        say(0.25, "Brummen und Pfeiftöne werden gemessen")
        flt, said = SX.plan(src, k, a, set(want) & {"hum", "whistle", "clicks"}, pre)
        told += said
        if flt:
            o = os.path.join(td, "2.flac")
            SX.apply(src, k, a, flt, o, pre, lambda f: say(0.3 + 0.2 * f, "Fehler der Tonspur werden berichtigt"))
            src, k, pre, done = o, 0, (), True
        if level:
            o = os.path.join(td, "3.flac")
            RS.clean(src, k, a, o, level, pre, lambda f: say(0.5 + 0.35 * f, "Rauschen wird gemindert"))
            src, k, pre, done = o, 0, (), True
            told.append("Rauschen " + ("vorsichtig" if level == "light" else "kräftig") + " gemindert")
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
