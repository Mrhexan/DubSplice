"""Fertigen Film reparieren: Die Synchronspur wird gegen den Originalton derselben Datei neu ausgerichtet, Aussetzer werden gefüllt.

Das ist ein gewöhnlicher Auftrag, bei dem Referenz und anzupassende Fassung in einer Datei liegen. Nur das Bild darf nicht mitreden: Es ist für
beide dasselbe und würde jeden Versatz für richtig halten. Die Datei selbst bleibt unverändert, das Ergebnis liegt daneben."""
import os

from . import doctor as DO, ff, output as O, translate as TR
from .jobs import Job, safe_name

FIXABLE = ("liegt der Ton", "ganze Spur liegt", "Aussetzer", "setzt der Dialog", "dB lauter", "dB leiser", "sind vertauscht")


def fixable(items):
    """Befunde des Dub Doctors, bei denen das Neuausrichten etwas bringen kann"""
    return [x["title"] for x in items if x["level"] and any(w in x["title"] for w in FIXABLE)]


def job(path, items=(), dub=None, orig=None, out_dir="", **more):
    """Auftrag zum Reparieren. RuntimeError, wenn es nicht geht."""
    info = ff.probe(path)
    dub, orig = DO.tracks(info, dub, orig)
    if orig is None:
        raise RuntimeError("Zum Reparieren braucht die Datei neben der Synchronspur den Originalton.")
    if not info["video"]:
        raise RuntimeError("Repariert werden Filme mit Bild.")
    a = info["audio"][dub]
    code = lambda k, other: TR.lang_from_tag(info["audio"][k]["lang"]) or other
    old = {x["rel"]: x for x in O.track_list(info) if x["kind"] == "audio"}
    tracks = [dict(kind="new", rel=0, default=x["default"], title=x["title"], lang=x["lang"] or None, flags=old[x["rel"]]["flags"]) if x["rel"] == dub else
              dict(kind="audio", rel=x["rel"], default=x["default"], title=x["title"], flags=x["flags"]) for x in old.values()]
    if not any(t["default"] for t in tracks):
        tracks[0]["default"] = True
    tracks += [dict(kind="sub", rel=x["rel"], default=x["default"], title=x["title"], flags=x["flags"]) for x in O.track_list(info) if x["kind"] == "sub"]
    swap = "1,0" if any("sind vertauscht" in x["title"] for x in items) and a["channels"] == 2 else ""
    return Job(**dict(dict(en_path=path, en_track=orig, de_path=path, de_track=dub, out_dir=out_dir or os.path.dirname(os.path.abspath(path)), out_name=safe_name(os.path.splitext(os.path.basename(path))[0]) + " (repariert)",
                           ref_lang=code(orig, "en"), adj_lang=code(dub, "de"), tracks=O.clean_tracks(tracks, info), video_match=False, tv_recording=False, tempo_auto=True, channel_map=swap), **more))
