"""Kurzer Ausschnitt aus beiden Dateien rund um eine Stelle, zum Mitschicken bei einer Meldung.

Bild klein, Ton verlustfrei und mit allen Spuren der anzupassenden Fassung, dazu ein Schnittplan, der zu den Ausschnitten passt. Wer die Meldung bekommt, kann die
Stelle damit nachrechnen, ohne den ganzen Film zu haben. In den Dateien stehen weder Titel noch Namen."""
import json
import os

from . import ff, projectfile as PF

SIDE, MORE = 30.0, 15.0         # s: so viel vom Film davor und danach, und so viel mehr von der anderen Fassung
FILM, DUB = "film.mkv", "synchron.mkv"


def _cut(src, at, secs, out, tracks):
    info = ff.probe(src)
    cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-ss", f"{at:.3f}", "-i", src, "-t", f"{secs:.3f}"]
    if info["video"]:
        cmd += ["-map", "0:V:0", "-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-pix_fmt", "yuv420p", "-vf", "scale='trunc(min(854,iw)/2)*2':-2"]
    for k in tracks:
        cmd += ["-map", f"0:a:{k}"]
    # Der Ton beginnt genau beim Schnitt: Manche Fassungen von ffmpeg lassen vorn sonst einige Millisekunden weg, und der Schnittplan läge daneben
    ff.run(cmd + ["-af", "aresample=async=1:first_pts=0", "-c:a", "flac", "-ac", "2", "-ar", "48000", "-sn", "-dn", "-map_metadata", "-1", "-map_metadata:s:v", "-1", "-map_metadata:s:a", "-1", "-map_chapters", "-1", out])
    return info


def cut(project, t, folder):
    """Ausschnitte und Schnittplan zur Zeit t des Films nach folder schreiben. -> [Dateien]"""
    with open(project, encoding="utf-8") as f:
        p = json.load(f)
    j, r = p["job"], p["ratio"][0] / p["ratio"][1]
    for k in ("en_path", "de_path"):
        if not os.path.isfile(j[k]):
            raise ValueError("Für einen Ausschnitt müssen beide Dateien noch an ihrem Platz liegen.")
    ie, ig = ff.probe(j["en_path"]), ff.probe(j["de_path"])
    oe = ie["audio"][j["en_track"]]["start_time"] - ie["start_time"]
    og = ig["audio"][j["de_track"]]["start_time"] - ig["start_time"]
    a, b = max(0.0, t - SIDE), min(p["E_dur"], t + SIDE)
    de = [s for s in p["segs"] if s["src"] == "de" and not s.get("alt")]
    if not de or b - a < 1:
        raise ValueError("Hier gibt es nichts auszuschneiden.")
    d = min(de, key=lambda s: max(s["a"] - t, t - s["b"], 0))["d"]                 # so liegt die andere Fassung an dieser Stelle
    u, v = max(0.0, a + d - MORE), min(p["G_dur"], b + d + MORE)
    if v - u < 1:
        raise ValueError("Hier gibt es nichts auszuschneiden.")
    film, dub = os.path.join(folder, FILM), os.path.join(folder, DUB)
    _cut(j["en_path"], a + max(0.0, oe), b - a, film, [j["en_track"]])
    _cut(j["de_path"], u / r + max(0.0, og), (v - u) / r, dub, range(len(ig["audio"])))
    segs = []
    for s in p["segs"]:
        x, y = max(s["a"], a), min(s["b"], b)
        if y - x < 0.01:
            continue
        s = dict({k: w for k, w in s.items() if k in ("src", "gain", "xf")}, a=round(x - a, 4), b=round(y - a, 4), **({"d": s["d"] + a - u} if s["src"] == "de" else {}))
        if s["src"] == "de" and not 0 <= s["a"] + s["d"] <= s["b"] + s["d"] <= v - u + 0.05:        # dieses Stück kommt von ganz woanders, davon ist nichts dabei
            s = dict(src="en", a=s["a"], b=s["b"], gain=0.0, xf=0.03)
        segs.append(s)
    small = {k: w for k, w in j.items() if isinstance(w, (int, float, bool)) or k in ("ref_lang", "adj_lang", "fmt", "channels", "sensitivity", "err_mode")}
    plan = os.path.join(folder, "ausschnitt" + PF.END)
    with open(plan, "w", encoding="utf-8") as f:
        json.dump(dict(version=p.get("version", 1), program="DubSplice", job=dict(small, en_path=FILM, de_path=DUB, en_track=0, out_dir=""), ratio=p["ratio"], tempo_name=p.get("tempo_name", ""), E_dur=round(b - a, 4), G_dur=round(v - u, 4),
                       plan=[], segs=segs, stelle=round(t - a, 3), beginn_film=round(a, 3), beginn_synchron=round(u, 3)), f, ensure_ascii=False, indent=1)
    return [film, dub, plan]
