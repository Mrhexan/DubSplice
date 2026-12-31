"""Eigene Filmordner im Blick behalten: Sind alle Dateien noch da und unverändert, lassen sie sich lesen, stimmt der Name mit dem Inhalt überein?
Welche Tonquelle passt zu welchem Film? Dazu Sicherung der Einstellungen. Filme werden nur gelesen."""
import hashlib
import json
import os
import re
import subprocess
import time
import zipfile

from . import branding as B, ff, library as LI, projectfile as PF, techinfo as TI, translate as TR
from .season import MEDIA_EXT

MEMO = "dubsplice-archiv.json"
SETTINGS = ("verlauf.json", "profile.json", "begutachtung.json", "browser_einstellungen.json")       # ohne die Schlüssel der Medienserver
HEIGHTS = {"2160p": 2160, "1080p": 1080, "1080i": 1080, "720p": 720, "576p": 576, "480p": 480}
CODECS = {"h264": r"x264|h\.?264|avc", "hevc": r"x265|h\.?265|hevc", "av1": r"av1", "mpeg4": r"xvid|divx", "mpeg2video": r"mpeg-?2"}


def media(folder):
    return sorted(os.path.join(d, f) for d, _, fs in os.walk(folder) for f in fs if os.path.splitext(f)[1].lower() in MEDIA_EXT and not f.startswith(".") and "_tmp" not in d)


def sha256(path, tick=lambda n: None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 22):
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            h.update(b)
            tick(len(b))
    return h.hexdigest()


def readable(path):
    """Alle Pakete lesen. Rückgabe: '' oder was ffmpeg bemängelt."""
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-i", path, "-map", "0:v?", "-map", "0:a?", "-c", "copy", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", check=False, **ff._POPEN_KW)
    bad = [x for x in p.stderr.splitlines() if x.strip() and "non monotonically" not in x and "Last message repeated" not in x]
    return ff.anon(bad[0])[:160] if bad else "" if p.returncode == 0 else "Die Datei lässt sich nicht lesen."


def contradictions(path, t):
    """Was der Dateiname behauptet, die Datei aber nicht hält. t: techinfo.read"""
    n, v, out = os.path.basename(path).lower(), t["video"], []
    if not v:
        return out
    for k, h in HEIGHTS.items():
        if re.search(rf"(?<![a-z0-9]){k}(?![a-z0-9])", n):
            w = h * 16 / 9
            if v["height"] > h * 1.1 or v["height"] < h * 0.9 and v["width"] < w * 0.9:           # Breitbild hat weniger Zeilen, aber die volle Breite
                out.append(f"Der Name sagt {k}, das Bild hat {v['width']} × {v['height']}")
    said = [c for c, r in CODECS.items() if re.search(rf"(?<![a-z0-9])(?:{r})(?![a-z0-9])", n)]
    if said and v["codec"] in CODECS and v["codec"] not in said:
        out.append(f"Der Name sagt {said[0].upper()}, gespeichert ist {v['codec'].upper()}")
    if re.search(r"(?<![a-z0-9])(hdr|hdr10|dv|dolby\.?vision)(?![a-z0-9])", n) and not v["hdr"]:
        out.append("Der Name sagt HDR, das Bild hat kein HDR")
    if re.search(r"(?<![0-9])5\.1(?![0-9])", n) and t["audio"] and max(a["channels"] for a in t["audio"]) < 6:
        out.append("Der Name sagt 5.1, der Ton hat höchstens " + str(max(a["channels"] for a in t["audio"])) + " Kanäle")
    if re.search(r"(?<![a-z0-9])(dl|dual|multi)(?![a-z0-9])", n) and len(t["audio"]) == 1:
        out.append("Der Name verspricht mehrere Sprachen, es gibt nur eine Tonspur")
    return out


def inspect(folder, say=lambda t: None, expect=()):
    """Ordner prüfen und den Stand als dubsplice-archiv.json darin merken. expect: Sprachen, die jeder Film haben soll. Rückgabe: Zeilen."""
    memo = PF.memo(folder, MEMO)
    try:
        with open(memo, encoding="utf-8") as f:
            old = json.load(f)["files"]
    except (OSError, ValueError, KeyError, TypeError):
        old = {}
    files, now, out = media(folder), {}, []
    for n, p in enumerate(files, 1):
        name = os.path.relpath(p, folder).replace(os.sep, "/")
        say(f"[{n}/{len(files)}] {name}")
        got = []
        try:
            st = os.stat(p)
            h = sha256(p)
            t = TI.read(p)
        except (OSError, RuntimeError, ValueError, KeyError) as e:
            out.append(f"✗ {name}: nicht lesbar ({ff.anon(str(e)).splitlines()[0][:120]})")
            if name in old:
                now[name] = old[name]
            continue
        o = old.get(name)
        if o and o["sha256"] != h:
            got.append("Der Inhalt hat sich geändert" + (", obwohl Größe und Datum gleich sind: möglicher Schaden am Datenträger" if (o["size"], o["mtime"]) == (st.st_size, int(st.st_mtime)) else f" (zuletzt geprüft {o['seen']})"))
        if os.path.isfile(p + ".sha256"):
            with open(p + ".sha256", encoding="utf-8", errors="replace") as f:
                want = (f.read().split() or [""])[0].lower()
            if want != h:
                got.append("Die Prüfsumme daneben stimmt nicht")
        bad = readable(p)
        if bad:
            got.append(f"Lesefehler: {bad}")
        got += contradictions(p, t)
        have = {a["lang"] for a in t["audio"]}
        if t["video"] and t["audio"]:
            got += [f"{TR.lang_name(x)} fehlt" + (", eine Tonspur hat keine Sprachangabe" if None in have else "") for x in expect if x not in have]
        now[name] = dict(sha256=h, size=st.st_size, mtime=int(st.st_mtime), seen=time.strftime("%Y-%m-%d"), duration=t["duration"], audio=[a["lang"] for a in t["audio"]], subs=t["subs"],
                         video=f"{t['video']['width']} × {t['video']['height']} {t['video']['codec']}" if t["video"] else "")
        out.append(("✗ " if got else "✓ ") + name + ("" if o or not old else "  (neu)") + "".join(f"\n    {g}" for g in got))
    gone = [k for k in old if k not in now]
    by = {v["sha256"]: k for k, v in now.items()}
    for k in gone:
        out.append(f"– {k}: umbenannt in {by[old[k]['sha256']]}" if old[k]["sha256"] in by else f"✗ {k}: nicht mehr da")
    same = {}
    for k, v in now.items():
        same.setdefault(v["sha256"], []).append(k)
    out += [f"– Doppelt vorhanden: {', '.join(v)}" for v in same.values() if len(v) > 1]
    try:
        with open(memo, "w", encoding="utf-8") as f:
            json.dump(dict(program="DubSplice", files=now), f, ensure_ascii=False, indent=1)
    except OSError as e:
        out.append(f"Der Stand ließ sich nicht merken: {e.strerror}")
    return out or ["Hier liegen keine Filme oder Tonspuren."]


def matrix(refs, adjs, test, say=lambda t: None, most=40):
    """Welche Tonquelle passt zu welchem Film? test(ref, adj) -> check_pair-Ergebnis. Rückgabe: Zeilen."""
    pairs = [(r, a) for a in adjs for r in refs if os.path.abspath(r) != os.path.abspath(a)]
    if not pairs:
        return ["Nichts zu vergleichen."]
    if len(pairs) > most:
        raise ValueError(f"Das wären {len(pairs)} Vergleiche zu je etwa 20 Sekunden, auf einmal gehen {most}. Nimm kleinere Ordner.")
    out, last = [], None
    for n, (r, a) in enumerate(pairs, 1):
        say(f"[{n}/{len(pairs)}] {os.path.basename(a)} zu {os.path.basename(r)}")
        if a != last:
            out.append(os.path.basename(a))
            last = a
        try:
            x = test(r, a)
        except (RuntimeError, OSError, ValueError, IndexError) as e:
            out.append(f"    –    {os.path.basename(r)}: nicht vergleichbar ({ff.anon(str(e)).splitlines()[0][:100]})")
            continue
        out.append(f"  {x['fit']['gesamt']:3d} %  {os.path.basename(r)}: " + {"same": "derselbe Film", "different": "ein anderer Film", "unsure": "unsicher"}[x["verdict"]]
                   + ((", läuft verschieden schnell" if x.get("odd") else ", läuft verschieden schnell (PAL)") if x["verdict"] == "same" and x["tempo"] != 1 else ""))
    return out


def duplicates(folder, test, say=lambda t: None, most=40):
    """Derselbe Film unter verschiedenen Namen? Länge und Jahr grenzen ein, der Ton entscheidet. Rückgabe: Zeilen."""
    xs = [LI.describe(p) for p in LI.films(folder)]
    for x in xs:
        try:
            x["dur"] = ff.probe(x["path"])["duration"]
        except (RuntimeError, OSError, ValueError, KeyError):
            x["dur"] = None
    cand = sorted(((LI.likely(a, b), i, k) for i, a in enumerate(xs) for k, b in enumerate(xs[:i])), reverse=True)
    cand = [c for c in cand if c[0] > 0.4]
    out = []
    for n, (_, i, k) in enumerate(cand[:most], 1):
        a, b = xs[k]["path"], xs[i]["path"]
        say(f"[{n}/{min(most, len(cand))}] {os.path.basename(a)} und {os.path.basename(b)}")
        try:
            if test(a, b)["verdict"] == "same":
                out.append(f"Derselbe Film: {os.path.relpath(a, folder)} und {os.path.relpath(b, folder)}")
        except (RuntimeError, OSError, ValueError, IndexError) as e:
            out.append(f"Nicht vergleichbar: {os.path.basename(b)} ({ff.anon(str(e)).splitlines()[0][:100]})")
    if len(cand) > most:
        out.append(f"Nur die {most} wahrscheinlichsten von {len(cand)} möglichen Paaren wurden angehört.")
    return out or ["Kein Film ist doppelt."]


def catalog(folder, words=""):
    """Den zuletzt geprüften Bestand durchsuchen, ohne die Filme zu lesen (geht auch, wenn das Laufwerk fehlt und nur die Liste da ist)."""
    p = folder if os.path.isfile(folder) else PF.memo(folder, MEMO)
    try:
        with open(p, encoding="utf-8") as f:
            files = json.load(f)["files"]
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("Hier gibt es noch keinen Bestand. Lege ihn mit --archive ORDNER an.") from None
    name = lambda c: TR.lang_name(c) if c else "ohne Angabe"
    out = []
    for k, v in sorted(files.items(), key=lambda x: x[0].lower()):
        line = f"{k}  {ff.fmt_time(v.get('duration') or 0, ms=False)}, {v.get('video') or 'nur Ton'}, Ton: {', '.join(name(c) for c in v.get('audio') or []) or 'keiner'}" + \
               (f", Untertitel: {', '.join(name(c) for c in v['subs'])}" if v.get("subs") else "")
        if all(w in line.lower() for w in words.lower().split()):
            out.append(line)
    return out or ["Nichts gefunden."]


def tools():
    """Was kann das installierte ffmpeg? Rückgabe: (Zeilen, alles Nötige da)"""
    ask = lambda what: subprocess.run([ff.FFMPEG, "-hide_banner", what], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, **ff._POPEN_KW).stdout
    enc, flt = ({x.split()[1] for x in ask(w).splitlines() if len(x.split()) > 1} for w in ("-encoders", "-filters"))
    out, good = [], True
    for names, have, must, why in (("flac pcm_s24le ac3 aac libx264", enc, True, "Tonformate und Vorschau"), ("pan aresample aformat atrim adelay ebur128 yadif scale", flt, True, "Lesen und Messen"),
                                   ("eac3 dca libopus libmp3lame", enc, False, "weitere Zielformate"), ("rubberband", flt, False, "Tonhöhe beim Tempowechsel")):
        for n in names.split():
            ok = n in have
            good &= ok or not must
            out.append(f"{'✓' if ok else '✗' if must else '–'} {n:12} {why}" + ("" if ok else ", fehlt" + ("" if must else " (nicht unbedingt nötig)")))
    return out, good


def backup(path):
    """Verlauf, Profile, Stand der Befunde und Einstellungen sichern, ohne Schlüssel. Rückgabe: Dateinamen."""
    got = [n for n in SETTINGS if os.path.isfile(os.path.join(B.data_dir(), n))]
    if not got:
        raise ValueError("Es gibt noch nichts zu sichern.")
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as z:
        for n in got:
            z.write(os.path.join(B.data_dir(), n), n)
    return got


def restore(path):
    """Sicherung zurückspielen. Was jetzt da ist, bleibt als „….vorher“ liegen. Rückgabe: Dateinamen."""
    done = []
    with zipfile.ZipFile(path) as z:
        data = {n: z.read(n) for n in z.namelist() if n in SETTINGS and z.getinfo(n).file_size < 50_000_000}
    for b in data.values():
        json.loads(b)
    if not data:
        raise ValueError("Das ist keine Sicherung von DubSplice.")
    os.makedirs(B.data_dir(), exist_ok=True)
    for n, b in data.items():
        p = os.path.join(B.data_dir(), n)
        if os.path.exists(p):
            os.replace(p, p + ".vorher")
        with os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
            f.write(b)
        done.append(n)
    return done
