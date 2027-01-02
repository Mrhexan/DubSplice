"""Eine Fassung, von der nur der Ton gebraucht wird: Das Bild wird klein, die Datei braucht einen Bruchteil des Platzes.

Die Bild-Fingerabdrücke des vollen Bildes liegen als Anhang bei. So passt DubSplice sie genau gleich an wie die ganze Datei. Aus dem kleinen Bild
allein käme ein anderer Schnittplan heraus, denn schon die schwarzen Balken lassen sich darin nicht mehr so genau messen."""
import os
import subprocess
import tempfile

import numpy as np

from . import ff

TAG = "DUBSPLICE_KLEIN"
HEIGHT = 240
NAME = "fingerabdruck.npz"


def is_small(info):
    """Ist das eine solche Datei? info: wie von ff.probe"""
    return TAG in info["tags"]


def shrink(path, out, say=lambda f: None, tags=()):
    """path klein nach out schreiben, Ton, Untertitel und Kapitel bleiben, wie sie sind"""
    from . import video as VID
    info = ff.probe(path)
    fp = VID.fingerprints(path, info, lambda f: say(0.4 * f))
    v = info["video"][0]
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        side, tmp = os.path.join(td, NAME), out + ".teil"
        np.savez_compressed(side, times=fp["times"], frames=fp["frames"], crop=np.array(fp["crop"] or (), int), faulty=np.array(fp["faulty"]), size=np.array([v["width"], v["height"]]))
        try:
            ff.run_progress([ff.FFMPEG, "-v", "error", "-y", "-nostdin", "-hwaccel", "auto", *ff.inp(path), "-map", "0:V:0", "-map", "0:a?", "-map", "0:s?", "-c", "copy",
                             "-vf", f"scale='trunc(oh*dar/2)*2':{HEIGHT},setsar=1", "-c:v", "libx264", "-preset", "superfast", "-crf", "25", "-pix_fmt", "yuv420p", "-fps_mode", "passthrough",
                             "-attach", side, "-metadata:s:t:0", "mimetype=application/octet-stream", "-metadata:s:t:0", f"filename={NAME}", "-metadata", f"{TAG}=1",
                             *(x for t in tags for x in ("-metadata", t)), "-f", "matroska", tmp], info["duration"], lambda f: say(0.4 + 0.6 * f))
            if abs(ff.probe(tmp)["duration"] - info["duration"]) > 2:
                raise RuntimeError("Das Verkleinern ist nicht bis zum Ende gekommen.")
            os.replace(tmp, out)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    return out


def prints(path, info):
    """Die beigelegten Fingerabdrücke wie von video.fingerprints, oder None"""
    if not is_small(info):
        return None
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        side = os.path.join(td, NAME)
        subprocess.run([ff.FFMPEG, "-v", "error", "-y", "-nostdin", "-dump_attachment:t:0", side, *ff.inp(path), "-map", "0:V:0", "-t", "0", "-f", "null", "-"], capture_output=True, check=False, **ff._POPEN_KW)
        try:
            with np.load(side, allow_pickle=False) as z:
                v, (w, h) = info["video"][0], z["size"]
                crop = [int(x) for x in z["crop"]]
                fx, fy = v["width"] / w, v["height"] / h
                return dict(times=z["times"], frames=z["frames"], faulty=int(z["faulty"]), crop=(round(crop[0] * fx), round(crop[1] * fy), round(crop[2] * fx), round(crop[3] * fy)) if crop else None)
        except (OSError, ValueError, KeyError) as e:
            ff.dbg(f"[Bild] Die beigelegten Fingerabdrücke sind nicht lesbar: {e}")
            return None
