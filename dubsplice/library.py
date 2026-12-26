"""Viele Filme: Dateien zweier Ordner einander zuordnen, Ordner überwachen, Zielordner benennen, Prüfsummen schreiben, Medienserver Bescheid geben.

Quelldateien werden nur gelesen. Nichts wird verschoben oder gelöscht."""
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import numpy as np

from . import ff, namesearch as N
from .season import MEDIA_EXT, episode_key

VIDEO_EXT = MEDIA_EXT - {".ac3", ".eac3", ".ec3", ".dts", ".thd", ".mka", ".mp3", ".aac", ".m4a", ".flac", ".wav", ".opus", ".ogg", ".wma"}
OURS = re.compile(r"(?i)[ ._-][A-Z]{2}-angepasst|_Testclip")
CLOSE, FAR = 0.09, 0.25  # Abstand der Laufzeiten: üblich | höchstens, und nur bei gleichem Jahr (lange Fassungen)


# ---------------------------------------------------------------------------- Paare finden
def describe(path):
    """Was der Name verrät: dict(path, title, year, dur=None)"""
    base = os.path.splitext(os.path.basename(path))[0]
    p = N.parse_release(base)
    year = str(p["year"] or "")
    if not year:                                    # Kurznamen wie „Ma-DaDu97“ oder „Sta94Vo“
        m = re.search(r"(?<=[A-Za-z.])([4-9]\d)(?!\d)", base)
        year = "19" + m[1] if m else ""
    return dict(path=path, title=p["title"], year=year, dur=None)


def films(folder, deep=2):
    """Filmdateien eines Ordners und seiner Unterordner, ohne Serienfolgen und ohne Ergebnisse von DubSplice."""
    out = []
    root = os.path.abspath(folder)
    for d, subs, files in os.walk(root):
        subs[:] = sorted(s for s in subs if not s.startswith((".", "_"))) if d[len(root):].count(os.sep) < deep else []
        for f in sorted(files):
            if os.path.splitext(f)[1].lower() in VIDEO_EXT and not f.startswith(".") and not OURS.search(f) and episode_key(f) is None and "sample" not in f.lower():
                out.append(os.path.join(d, f))
    return out


def _words(s):
    return set(re.findall(r"\w{2,}", s.lower())) - {"the", "der", "die", "das", "and", "und", "of", "ein", "eine"}


def likely(a, b):
    """Wie gut passen zwei Beschreibungen zusammen? 0 = ausgeschlossen. Die Laufzeit entscheidet mit, der Name ist nur ein Hinweis: Deutsche
    Titel heißen oft ganz anders."""
    if a["dur"] and b["dur"]:
        gap = min(abs(a["dur"] * r / b["dur"] - 1) for r in (1.0, 25 / 24000 * 1001, 24000 / 1001 / 25))
        if gap > (FAR if a["year"] and a["year"] == b["year"] else CLOSE):
            return 0.0
        s = max(0.0, 1.0 - gap / CLOSE)
    else:
        s = 0.3
    if a["year"] and b["year"]:
        y = abs(int(a["year"]) - int(b["year"]))
        if y > 1:
            return 0.0
        s += 1.0 if y == 0 else 0.5
    x, y = _words(a["title"]), _words(b["title"])
    if x and y:
        s += 2.0 * len(x & y) / min(len(x), len(y))
    return s


def pair(refs, adjs, confirm, probe=None, progress=None, tries=3):
    """Filme zuordnen. confirm(ref, adj) -> "same" | "unsure" | "different" (Schnelltest am Ton). Rückgabe: (Paare, übrige Referenzen, übrige andere).
    Paare: [dict(ref, adj, sure)]. Bei jedem Film werden höchstens tries Gegenstücke geprüft, das wahrscheinlichste zuerst."""
    probe = probe or (lambda p: ff.probe(p)["duration"])
    A, B = [describe(p) for p in refs], [describe(p) for p in adjs]
    for x in A + B:
        try:
            x["dur"] = probe(x["path"])
        except (RuntimeError, OSError, ValueError, KeyError):
            x["dur"] = None
    if tries == 3 and len(A) > 5 and np.median([x["dur"] or 0 for x in A + B]) < 3900:
        tries = 12                                                  # Serienfolgen sind alle gleich lang: Hier hilft nur der Ton
    order = sorted(((likely(a, b), i, k) for i, a in enumerate(A) for k, b in enumerate(B)), reverse=True)
    order = [o for o in order if o[0] > 0.4]
    out, used_a, used_b, tried = [], set(), set(), {}
    for n, (score, i, k) in enumerate(order):
        if progress:
            progress(n / max(1, len(order)), f"{os.path.basename(B[k]['path'])} wird geprüft")
        if i in used_a or k in used_b or tried.get(k, 0) >= tries:
            continue
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        tried[k] = tried.get(k, 0) + 1
        v = confirm(A[i]["path"], B[k]["path"])
        if v == "same" or v == "unsure" and score >= 2.8:           # Name, Jahr und Länge passen, nur der Ton gibt wenig her
            out.append(dict(ref=A[i]["path"], adj=B[k]["path"], sure=v == "same"))
            used_a.add(i)
            used_b.add(k)
    return (sorted(out, key=lambda x: x["ref"].lower()), [a["path"] for i, a in enumerate(A) if i not in used_a],
            [b["path"] for k, b in enumerate(B) if k not in used_b])


# ---------------------------------------------------------------------------- Ordner überwachen
class Watch:
    """Zwei Ordner beobachten. look() liefert neue Dateien, die sich seit dem letzten Blick nicht mehr verändert haben (fertig kopiert)."""

    def __init__(self, ref, adj):
        self.ref, self.adj = ref, adj
        self.size, self.seen, self.tested = {}, set(), set()

    def look(self):
        """(Referenzen, andere): alle fertigen Dateien, und ob seit dem letzten Mal etwas dazukam."""
        out, fresh = [], False
        for folder in (self.ref, self.adj):
            ready = []
            for p in films(folder) if os.path.isdir(folder) else []:
                try:
                    s = os.stat(p)
                except OSError:
                    continue
                key = (s.st_size, int(s.st_mtime))
                if self.size.get(p) == key and s.st_size > 1 << 20:
                    ready.append(p)
                    if p not in self.seen:
                        self.seen.add(p)
                        fresh = True
                self.size[p] = key
            out.append(ready)
        return out[0], out[1], fresh

    def left(self, refs, adjs, done):
        """Ohne die, die schon verarbeitet sind. done: Menge der Pfade."""
        return [p for p in refs if p not in done], [p for p in adjs if p not in done]


# ---------------------------------------------------------------------------- Ziel
def folder_for(out_dir, name, rule):
    """Zielordner nach Regel: "" = wie gewählt | "film" = eigener Ordner „Titel (Jahr)“ darin."""
    if rule != "film":
        return out_dir
    x = describe(name + ".mkv")
    title = " ".join(x["title"].split()) or OURS.sub("", name).strip(" .-_")
    year = x["year"] if N.parse_release(name)["year"] else ""         # nur ein ausgeschriebenes Jahr gehört in den Ordnernamen
    title = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in title).strip(" .") or "Film"
    sub = f"{title} ({year})" if year and year not in title else title
    return out_dir if os.path.basename(os.path.normpath(out_dir)).lower() == sub.lower() else os.path.join(out_dir, sub)


def checksum(path, progress=None):
    """SHA-256 neben die Datei schreiben, im Format von sha256sum. Rückgabe: Pfad der Prüfsummen-Datei."""
    h, n, size = hashlib.sha256(), 0, max(1, os.path.getsize(path))
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 22)
            if not b:
                break
            h.update(b)
            n += len(b)
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            if progress:
                progress(n / size)
    out = path + ".sha256"
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"{h.hexdigest()}  {os.path.basename(path)}\n")
    return out


MP4_AUDIO = {"aac", "ac3", "eac3", "mp3", "alac", "opus", "flac", "dts"}
MP4_VIDEO = {"h264", "hevc", "av1", "mpeg4", "mpeg2video"}
MP4_TEXT = {"subrip", "ass", "ssa", "mov_text", "webvtt", "text"}


def to_mp4(src, dst):
    """MKV ohne Neukodieren in eine MP4 umpacken. Rückgabe: Liste dessen, was MP4 nicht aufnehmen kann."""
    info = ff.probe(src)
    v = info["video"][0]
    if v["codec"] not in MP4_VIDEO:
        raise RuntimeError(f"Das Bildformat {v['codec']} passt nicht in eine MP4-Datei. Bitte MKV wählen.")
    lost, args, n = [], ["-map", "0:V:0"], 0
    for a in info["audio"]:
        if a["codec"] in MP4_AUDIO:
            args += ["-map", f"0:a:{a['rel']}"]
            n += 1
        else:
            lost.append(f"Tonspur {a['rel'] + 1} ({a['codec']})")
    if not n:
        raise RuntimeError("Keine der Tonspuren passt in eine MP4-Datei. Bitte AC3, E-AC3 oder AAC als Tonformat wählen, oder MKV.")
    subs = info["subs"]
    for s in subs:
        if s["codec"] in MP4_TEXT:
            args += ["-map", f"0:s:{s['rel']}"]
        else:
            lost.append(f"Untertitel {s['rel'] + 1} ({s['codec']})")
    tag = ["-tag:v", "hvc1"] if v["codec"] == "hevc" else []
    ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", src, *args, "-map_chapters", "0", "-map_metadata", "0", "-c", "copy", "-c:s", "mov_text", *tag, "-strict", "-2",
            "-movflags", "+faststart", dst])
    return lost


def transient(text):
    """Klingt der Fehler nach etwas, das sich von selbst erledigt (Netzlaufwerk kurz weg, Datei noch geöffnet)?"""
    return bool(re.search(r"Input/output error|Stale NFS|Resource temporarily|timed out|Network is (down|unreachable)|Host is down|not connected|"
                          r"Device not configured|WinError (32|53|59|64|121)\b|being used by another process", text or "", re.I))


# ---------------------------------------------------------------------------- Bescheid geben
SERVERS = ("jellyfin", "emby", "plex", "webhook", "ntfy")


def check_server(d):
    """Angaben prüfen: dict(kind, url, token). ValueError mit verständlichem Text."""
    kind, url, token = str(d.get("kind") or ""), str(d.get("url") or "").strip().rstrip("/"), str(d.get("token") or "").strip()
    if kind not in SERVERS:
        raise ValueError("Unbekannter Medienserver.")
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("Die Adresse muss mit http:// oder https:// beginnen, zum Beispiel http://192.168.1.10:8096.")
    if kind not in ("webhook", "ntfy") and not token:
        raise ValueError("Der Medienserver braucht einen Schlüssel (API-Key).")
    return dict(kind=kind, url=url, token=token)


def notify(server, facts, timeout=10):
    """Medienserver neu einlesen lassen oder eine Nachricht (JSON) an eine eigene Adresse schicken. Rückgabe: None oder Fehlertext."""
    kind, url, token = server["kind"], server["url"], server["token"]
    head = {"User-Agent": "DubSplice"}
    if kind in ("jellyfin", "emby"):
        req = urllib.request.Request(url + "/Library/Refresh", b"", {**head, "X-Emby-Token": token}, method="POST")
    elif kind == "plex":
        req = urllib.request.Request(url + "/library/sections/all/refresh", None, {**head, "X-Plex-Token": token})
    elif kind == "ntfy":                    # reiner Text, der als Meldung auf dem Handy erscheint
        text = facts["summary"] if "minutes" not in facts else f"{facts['file']}: {facts['summary']} ({facts['minutes']:.0f} min)"
        req = urllib.request.Request(url, text.encode(), {**head, "Title": {"waiting": "DubSplice wartet auf dich", "note": "DubSplice", "failed": "Auftrag fehlgeschlagen", "progress": "DubSplice rechnet"}.get(facts["event"], "Film fertig"), **({"Authorization": "Bearer " + token} if token else {})}, method="POST")
    else:
        body = json.dumps(facts, ensure_ascii=False).encode()
        req = urllib.request.Request(url, body, {**head, "Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})}, method="POST")
    try:
        from .download import open_url
        with open_url(req, timeout=timeout) as r:
            r.read(1000)
        return None
    except urllib.error.HTTPError as e:
        return "Der Schlüssel wurde abgelehnt." if e.code in (401, 403) else f"Der Server antwortet mit Fehler {e.code}."
    except (OSError, ValueError) as e:
        return f"Der Server ist nicht erreichbar ({getattr(e, 'reason', e)})."


def facts(output, light, why, secs):
    """Was eine eigene Adresse (Webhook) erfährt."""
    return dict(event="finished", program="DubSplice", file=os.path.basename(output), light=light, summary=why, minutes=round(secs / 60, 1), time=time.strftime("%Y-%m-%dT%H:%M:%S"))
