"""Tonspuren bewerten: Was taugt diese Spur, und welche von mehreren ist die beste?

Gemessen wird an vielen kurzen Stücken über den ganzen Film verteilt, Lautheit und Dynamik an der ganzen Spur. Jede Bewertung besteht aus
einzelnen, begründeten Abzügen, damit nachvollziehbar bleibt, warum eine Spur vor einer anderen steht."""
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import azimuth as AZ, ff, losses as LS, translate as TR

SR = 48000
PIECES, SECS = 36, 6.0


def _piece(path, rel, ch, t):
    r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{t:.2f}", "-t", str(SECS), "-i", path, "-map", f"0:a:{rel}", "-vn", "-sn", "-dn", "-ar", str(SR),
                        "-f", "f32le", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW)
    if ff.CANCEL.is_set():
        raise ff.Cancelled()
    x = np.frombuffer(r.stdout[:len(r.stdout) // (4 * ch) * 4 * ch], np.float32).reshape(-1, ch)
    return x if len(x) > SR else None


def _whole(path, rel):
    """Lautheit, Dynamik (LRA) und Spitzenpegel der ganzen Spur."""
    p = ff.popen([ff.FFMPEG, "-hide_banner", "-nostats", "-nostdin", *ff.inp(path), "-map", f"0:a:{rel}", "-vn", "-sn", "-dn", "-af",
                          "ebur128=framelog=verbose:peak=true", "-f", "null", "-"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **ff._POPEN_KW)
    try:
        while True:
            try:
                text = p.communicate(timeout=0.5)[1].decode("utf-8", "replace")
                break
            except subprocess.TimeoutExpired:
                if ff.CANCEL.is_set():
                    raise ff.Cancelled() from None
    finally:
        if p.poll() is None:
            ff.kill(p)
            p.wait()

    def last(pat):
        m = re.findall(pat, text)
        try:
            v = float(m[-1])
            return v if abs(v) < 200 else None
        except (IndexError, ValueError):
            return None
    return last(r"I:\s+(-?[\d.]+) LUFS"), last(r"LRA:\s+([\d.]+) LU"), last(r"Peak:\s+(-?[\d.]+) dBFS")


def _spectrum(pieces):
    """Mittlere Spektren in dB: an lauten Stellen, an leisen Stellen (dort bleibt nur das Rauschen), dazu die Frequenzen."""
    n, rows = 4096, []
    w = np.hanning(n).astype(np.float32)
    for x in pieces:
        m = x[:, 0] if x.shape[1] == 1 or x[:, 0].std() >= x[:, 1].std() else x[:, 1]       # nicht mischen: verdrehte Kanäle löschen sich aus
        k = len(m) // n
        rows.append(np.abs(np.fft.rfft(m[:k * n].reshape(k, n) * w, axis=1)) ** 2)
    S = np.concatenate(rows)
    f = np.fft.rfftfreq(n, 1 / SR)
    e = 10 * np.log10(S[:, (f > 200) & (f < 4000)].mean(1) + 1e-20)
    ok = e > -80                                                                             # ganz stille Stellen sagen nichts über das Rauschen
    if ok.sum() < 20:
        return None
    S, e = S[ok], e[ok]
    db = lambda s: np.convolve(10 * np.log10(s.mean(0) + 1e-20), np.ones(9) / 9, "same")
    return db(S[e >= np.percentile(e, 60)]), db(S[e <= np.percentile(e, 8)]), f


def _treble(sp):
    """Bis zu welcher Frequenz an lauten Stellen mehr da ist als Rauschen (Hz)"""
    if not sp:
        return 0.0
    loud, quiet, f = sp
    up = np.flatnonzero((loud > loud[(f > 300) & (f < 3000)].mean() - 60) & (loud > quiet + 6) & (f < 23500))
    return float(f[up[-1]]) if len(up) else 0.0


def measure(path, rel=0, progress=None):
    """Messwerte einer Tonspur."""
    P = progress or (lambda f: None)
    info = ff.probe(path)
    a = info["audio"][rel]
    dur = a["duration"] or info["duration"] or 0.0
    ts = np.linspace(0.02, 0.96, PIECES) * dur if dur > 60 else np.arange(0, max(dur - SECS, 0.1), SECS)
    with ThreadPoolExecutor(8) as ex:
        whole = ex.submit(_whole, path, rel)
        pieces = []
        for i, x in enumerate(ex.map(lambda t: _piece(path, rel, a["channels"], t), ts)):
            P(0.8 * (i + 1) / len(ts))
            if x is not None:
                pieces.append(x)
        lufs, lra, peak = whole.result()
    r = dict(path=path, rel=rel, codec=a["codec"], channels=a["channels"], sample_rate=a["sample_rate"], bitrate=a.get("bit_rate") or 0, duration=dur, lufs=lufs,
             lra=lra, peak=peak, lang=TR.lang_from_tag(a["lang"]) or "")
    if not pieces:
        return dict(r, silent=True)
    # Höhen: bis wohin reicht der Ton, bevor er im Nichts verschwindet?
    # Rauschen reicht immer bis oben. Klang ist nur, was an lauten Stellen mehr wird.
    # Bei 5.1 liegen die Stimmen in der Mitte. Die Seiten allein sagen nichts über sie: Manche Spur hat dort breite Musik und daneben eine Telefonstimme
    r["surround"] = _surround(pieces) if a["channels"] == 6 else None
    middle = bool(r["surround"] and r["surround"]["center"] > 0)
    sp = _spectrum([x[:, 2:3] for x in pieces] if middle else pieces)
    r["treble"], r["hiss"], r["sides"] = 0.0, None, _treble(_spectrum(pieces)) if middle else None
    if sp:
        loud, quiet, f = sp
        mid = loud[(f > 300) & (f < 3000)].mean()
        r["treble"] = _treble(sp)
        r["hiss"] = float(quiet[(f > 3000) & (f < 9000)].mean() - mid)          # so weit liegt das Rauschen unter der Sprache
        # Bandrauschen ist nach oben hin gleich stark, leise Musik wird dünner
        r["slope"] = float(quiet[(f > 2500) & (f < 4000)].mean() - quiet[(f > 8000) & (f < 11000)].mean())
    # Rauschen: wie laut ist es in den leisesten Zehntelsekunden, verglichen mit den lauten?
    n = SR // 10
    lev = np.concatenate([20 * np.log10(np.sqrt((x[:len(x) // n * n].reshape(-1, n * x.shape[1]) ** 2).mean(1)) + 1e-9) for x in pieces])
    heard = lev[lev > -90]
    r["silent"] = len(heard) < 0.1 * len(lev)
    r["snr"] = float(np.percentile(heard, 95) - np.percentile(heard, 3)) if len(heard) else 0.0
    # Übersteuerung: Werte dicht an der Grenze, mehrere hintereinander
    n_clip = 0
    for x in pieces:
        hot = (np.abs(x) >= 0.985).any(1)
        n_clip += int((hot[2:] & hot[1:-1] & hot[:-2] & ~np.concatenate([[False], hot[:-3]])).sum())
    r["clips"] = 60.0 * n_clip / (sum(len(x) for x in pieces) / SR)
    # Kanäle: echtes Stereo, zweimal dasselbe, oder gegeneinander verdreht?
    r["corr"] = None
    if a["channels"] >= 2:
        L, R = (np.concatenate([x[::4, c] for x in pieces]) for c in (0, 1))
        sl, sr = L.std(), R.std()
        r["corr"] = float(np.corrcoef(L, R)[0, 1]) if min(sl, sr) > 1e-5 else 0.0
        r["side"] = float(20 * np.log10(((L - R).std() + 1e-9) / ((L + R).std() + 1e-9)))
        r["skew"] = AZ.skew(pieces, SR)
        r["lean"] = float(20 * np.log10((sl + 1e-9) / (sr + 1e-9)))
    r["hum"] = _hum(pieces)
    # fehlender Ton
    h = LS.avi_holes(path, info, a)
    r["lost"] = sum(k for _, k in h["runs"]) * h["step"] if h else 0.0
    P(1.0)
    return r


def _surround(pieces):
    """Sind die Kanäle einer 5.1-Spur plausibel belegt? Reihenfolge: links, rechts, Mitte, Bass, hinten links, hinten rechts. dict(center=Pegel der
    Mitte gegenüber den vorderen Kanälen in dB, bass=Anteil der Mitten im Basskanal in dB, back=Pegel hinten gegenüber vorn, mix=Verlust beim
    Zusammenmischen auf Stereo in dB) oder None."""
    x = np.concatenate([p[::3] for p in pieces]).astype(np.float64)          # 16 kHz genügen
    n = len(x) // 2048 * 2048
    if n < 2048 * 50:
        return None
    S = np.abs(np.fft.rfft(x[:n].reshape(-1, 2048, 6) * np.hanning(2048)[None, :, None], axis=1)) ** 2
    f = np.fft.rfftfreq(2048, 3 / SR)
    talk = (f > 300) & (f < 3400)
    e = S[:, talk].sum(1).mean(0) + 1e-9
    db = lambda v: float(10 * np.log10(v))
    if e.max() < 1e-6:
        return None
    low = S[:, f <= 200].sum(1).mean(0) + 1e-9
    L, R = x[:, 0] + 0.707 * x[:, 2] + 0.707 * x[:, 4], x[:, 1] + 0.707 * x[:, 2] + 0.707 * x[:, 5]
    parts = (x[:, 0] ** 2 + x[:, 1] ** 2 + x[:, 2] ** 2 + 0.5 * (x[:, 4] ** 2 + x[:, 5] ** 2)).mean()
    return dict(center=db(e[2] / ((e[0] + e[1]) / 2)), bass=db(e[3] / low[3]), back=db((e[4] + e[5]) / (e[0] + e[1] + e[2])), mix=db(((L ** 2 + R ** 2).mean() + 1e-12) / (parts + 1e-12)), same=_alike(x))


SAME = 0.97             # so ähnlich müssen sich alle Kanäle sein, damit es in Wahrheit einer ist


def _alike(x):
    """Wie ähnlich sind sich die Kanäle einer 5.1-Spur (0 bis 1)? Der kleinste Wert über alle Paare, Pegel und Klangfarbe zählen nicht. Leere Kanäle hinten bleiben außen vor"""
    x = x[:, [0, 1, 2, 4, 5]]
    n = len(x) // 1024 * 1024
    Z = np.fft.rfft(x[:n].reshape(-1, 1024, 5) * np.hanning(1024)[None, :, None], axis=1)[:, 8:260]
    P = (np.abs(Z) ** 2).mean(0)
    e = P.sum(0)
    on = [k for k in range(5) if e[k] > 10 ** -4.5 * e.max()]
    if not {0, 1, 2} <= set(on):
        return 0.0
    w = P.sum(1)
    pair = lambda a, b: float(((np.abs((Z[:, :, a] * Z[:, :, b].conj()).mean(0)) ** 2 / (P[:, a] * P[:, b] + 1e-20)) * w).sum() / w.sum())
    return min(pair(a, b) for i, a in enumerate(on) for b in on[i + 1:])


def _hum(pieces):
    """Netzbrummen: (Grundfrequenz 50 oder 60, Stärke der Spitzen über ihrer Umgebung in dB) oder None."""
    n, rows = SR, []                                                       # eine Sekunde je Spektrum: 1 Hz Auflösung
    for x in pieces:
        m = x[:, 0]
        k = len(m) // n
        if k:
            rows.append(np.abs(np.fft.rfft(m[:k * n].reshape(k, n) * np.hanning(n), axis=1))[:, :700] ** 2)
    if not rows:
        return None
    S = np.concatenate(rows)
    e = S[:, 20:].sum(1)
    q = 10 * np.log10(np.median(S[e <= np.percentile(e, 25)], axis=0) + 1e-12)          # leise Stellen: dort bleibt das Brummen stehen
    best = None
    for base in (50, 60):
        peaks = [float(q[b - 1:b + 2].max() - np.median(np.concatenate([q[b - 9:b - 3], q[b + 4:b + 10]]))) for b in (base, 2 * base, 3 * base, 5 * base)]
        s = float(np.sort(peaks)[-3:].mean())                                # mindestens drei Vielfache müssen herausragen
        if np.sort(peaks)[-3] >= 8 and (best is None or s > best[1]):
            best = (base, s)
    return best


LANG_PIECES = 5         # so viele Stellen mit Sprache entscheiden über die Sprache


def language(path, rel=0, duration=None, model="small", device="auto", log=lambda m: None):
    """Gesprochene Sprache am Ton erkennen. Rückgabe: (Kürzel, Sicherheit 0..1) oder None, wenn zu wenig Sprache da oder nichts installiert ist."""
    from . import speech as SP
    if not SP.whisper_available():
        return None
    m = SP.full_model(model, log, device)
    if not hasattr(m, "detect_language"):
        return None
    dur = duration or ff.probe(path)["audio"][rel]["duration"] or 0.0

    def cut(t):
        r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{t:.2f}", "-t", "28", "-i", path, "-map", f"0:a:{rel}", "-vn", "-sn", "-dn", "-ac", "1", "-ar", "16000",
                            "-f", "f32le", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW)
        x = np.frombuffer(r.stdout, np.float32)
        return x / (np.abs(x).max() + 1e-6) * 0.8 if len(x) > 16000 else None
    ts = np.linspace(0.08, 0.88, 14) * dur if dur > 300 else [max(0.0, dur / 2 - 14)]
    with ThreadPoolExecutor(6) as ex:
        xs = [x for x in ex.map(cut, ts) if x is not None]
    if ff.CANCEL.is_set():
        raise ff.Cancelled()
    talk = [(sum(b - a for a, b in SP.vad_intervals(x) or []), k) for k, x in enumerate(xs)]
    best = [k for s, k in sorted(talk, reverse=True)[:LANG_PIECES] if s > 5]
    votes = {}
    for k in best:
        code, p = m.detect_language(xs[k])[:2]
        votes[code] = votes.get(code, 0.0) + float(p)
    if not votes:
        return None
    code = max(votes, key=votes.get)
    return code, votes[code] / len(best)


# ---------------------------------------------------------------------------- Urteil
LOSSY = ("ac3", "eac3", "mp3", "mp2", "aac", "opus", "vorbis")


def judge(r):
    """Messwerte -> dict(points, grade, minus=[(Abzug, Befund, Folge)], notes=[Text]). points: 100 ohne Mängel."""
    minus, notes = [], []
    num = lambda x, u: f"{x:.1f} {u}".replace(".", ",")
    if r.get("silent"):
        return dict(points=0, grade="stumm", minus=[(100, "Die Spur ist (fast) stumm", "Unbrauchbar.")], notes=[])
    if r["lost"] > 0.3:
        minus.append((min(30, 10 + round(r["lost"] / 2)), f"Es fehlen {num(r['lost'], 's')} Ton", "DubSplice gleicht es aus, aber Wörter können abgeschnitten sein."))
    t = r["treble"]
    if r.get("sides") and t < 7000 and r["sides"] > 1.8 * t:
        minus.append((25, f"Stimmen nur bis {num(t / 1000, 'kHz')}, Musik und Geräusche bis {num(r['sides'] / 1000, 'kHz')}", "Das klingt blechern. Gibt es dieselbe Sprache auch in Stereo, höre dort hinein."))
    elif t < 6000:
        minus.append((25, f"Klang nur bis {num(t / 1000, 'kHz')}", "Klingt dumpf, wie durch ein Telefon oder eine alte Tonspur."))
    elif t < 10000:
        minus.append((12, f"Klang nur bis {num(t / 1000, 'kHz')}", "Etwas dumpf, typisch für alte Lichtton- oder Bandquellen."))
    elif t < 13500:
        minus.append((4, f"Klang bis {num(t / 1000, 'kHz')}", "Die obersten Höhen fehlen, das fällt kaum auf."))
    if r["hiss"] is not None and r["slope"] < 9:
        if r["hiss"] > -26:
            minus.append((15, "Deutliches Rauschen", "„Alten Ton auffrischen“ mindert es."))
        elif r["hiss"] > -34:
            minus.append((6, "Leichtes Rauschen", "An leisen Stellen hörbar."))
    if r["clips"] > 200:
        minus.append((20, "Stark übersteuert", "Laute Stellen verzerren. Das lässt sich nicht mehr reparieren."))
    elif r["clips"] > 20:
        minus.append((8, "Laute Stellen sind abgeschnitten", "Kann an lauten Stellen verzerren."))
    if r["corr"] is not None:
        if r["corr"] < -0.5:
            minus.append((30, "Die Kanäle sind gegeneinander verdreht", "Auf Geräten mit einem Lautsprecher wird der Ton fast stumm."))
        elif r["side"] < -45 and r["channels"] == 2:
            notes.append("Mono: Beide Kanäle sind gleich.")
        if abs(r["lean"]) > 6 and r["corr"] >= -0.5:
            minus.append((8, f"{'Links' if r['lean'] > 0 else 'Rechts'} ist {abs(r['lean']):.0f} dB lauter", "Der Ton sitzt schief."))
    if r.get("skew"):
        minus.append((6, f"Schiefer Tonkopf: {'links' if r['skew'] > 0 else 'rechts'} liegt {abs(r['skew']) * 1000:.2f} ms zurück", "Zusammengemischt klingt es dumpf. „Schiefen Tonkopf ausgleichen“ behebt es."))
    s = r.get("surround")
    if s:
        if s["bass"] > 3:
            minus.append((25, "Die Kanäle der 5.1-Spur sind vermutlich vertauscht", "Im Basskanal liegen Stimmen. Auf vielen Anlagen fehlen sie dann oder klingen dumpf."))
        elif s["center"] < -20:
            minus.append((10, "Der mittlere Kanal ist fast leer", "Die Stimmen kommen von links und rechts statt aus der Mitte. Vermutlich hochgemischtes Stereo."))
        if s["mix"] < -4:
            minus.append((15, "Beim Mischen auf Stereo geht Ton verloren", "Kanäle löschen sich gegenseitig aus. Auf Fernsehern ohne Anlage wird es leiser."))
        if s["back"] < -45:
            notes.append("Die hinteren Kanäle sind leer.")
    if r.get("hum") and r["hum"][1] >= 12:
        minus.append((4 if r["hum"][1] < 18 else 12, f"Netzbrummen bei {r['hum'][0]} Hz", "„Brummen und Pfeifton entfernen“ hilft dagegen."))
    if r["bitrate"] and r["codec"] in LOSSY and r["bitrate"] / max(1, r["channels"]) < 48000 and r["codec"] not in ("opus", "aac"):
        minus.append((8, f"Stark komprimiert ({r['bitrate'] // 1000} kbit/s)", "Kann blechern klingen."))
    if r["lra"] is not None and r["lra"] < 4.5:
        minus.append((6, "Kaum Unterschied zwischen laut und leise", "Vermutlich fürs Fernsehen zusammengedrückt."))
    if r["channels"] >= 6:
        notes.append("Aufgeblasenes 5.1: Aus allen Boxen kommt dasselbe, in Wahrheit ist es Mono." if s and s.get("same", 0) >= SAME else f"Raumklang ({'7.1' if r['channels'] >= 8 else '5.1'}).")
    if r["lufs"] is not None and r["lufs"] < -28:
        notes.append(f"Leise aufgenommen ({num(r['lufs'], 'LUFS')}), das lässt sich anheben.")
    if r.get("peak") is not None and r["peak"] > 0.5:
        notes.append(f"Spitzen bis {num(r['peak'], 'dBTP')}: Manche Geräte verzerren dabei leicht.")
    p = max(0, 100 - sum(m[0] for m in minus))
    return dict(points=p, grade="gut" if p >= 85 else "brauchbar" if p >= 65 else "schwach", minus=sorted(minus, reverse=True), notes=notes)


def label(path, log=lambda m: None):
    """Spuren einer Datei nach ihrem Inhalt benennen: {Spur: "same" | "commentary" | "described" | "other"}, verglichen mit der ersten."""
    from . import control as CT, dubs as DU
    au = ff.probe(path)["audio"]
    if len(au) < 2:
        return {}
    with ThreadPoolExecutor(3) as ex:
        xs = list(ex.map(lambda a: ff.read_all_mono(path, a["rel"], DU.SR), au))
    vs = [CT.voice(x) for x in xs]
    return {k: DU.kind(xs[0], xs[k], vs[0], vs[k]) for k in range(1, len(xs))}


KINDS = {"commentary": "Vermutlich ein Audiokommentar: Es wird fast durchgehend gesprochen, auch in den Pausen des Films.",
         "described": "Vermutlich eine Hörfassung: derselbe Ton, dazu eine Stimme in den Pausen.", "same": "Derselbe Ton wie in der ersten Spur."}


DEAD, GAP = 48.0, 14.0        # dB: So tief fallen die Pausen nur nach kräftigem Entrauschen, und so viel tiefer als in der anderen Spur


def _scrubbed(rated):
    """Zwei Spuren desselben Films in derselben Sprache, und in einer sind die Pausen viel stiller? Dann wurde sie vermutlich stark entrauscht. Nur ein Hinweis ohne Abzug:
    An 24 Filmen erkannte das fast alle künstlich entrauschten Spuren, aber eine neue, saubere Aufnahme sieht genauso aus."""
    code = lambda r: (r.get("heard") or [r.get("lang")])[0]
    for r in rated:
        rest = [x["snr"] for x in rated if x is not r and code(x) == code(r) and not x.get("silent") and abs(x["duration"] - r["duration"]) < 0.1 * r["duration"]]
        if code(r) and not r.get("silent") and r["snr"] >= DEAD and rest and r["snr"] - min(rest) >= GAP:
            r["notes"].append("In den Pausen ist es viel stiller als in der anderen Spur. Vermutlich wurde stark entrauscht: Hör, ob die Stimmen dumpf oder metallisch klingen.")


def rate(items, progress=None, lang=True, log=lambda m: None):
    """Mehrere Spuren bewerten. items: [(Pfad, Spur)]. Rückgabe: Messwerte mit Urteil, die beste zuerst."""
    P, out = progress or (lambda f, t="": None), []
    for k, (path, rel) in enumerate(items):
        say = lambda f, k=k: P((k + f) / len(items), f"Spur {k + 1} von {len(items)} wird gemessen")
        r = measure(path, rel, lambda f: say(0.8 * f))
        r.update(judge(r), heard=None)
        if lang and not r.get("silent"):
            say(0.82)
            r["heard"] = language(path, rel, r["duration"], log=log)
        out.append(r)
    for path in {p for p, _ in items}:                  # mehrere Spuren derselben Datei: Kommentar oder Hörfassung dabei?
        if sum(r["path"] == path for r in out) > 1:
            P(0.98, "Inhalt der Spuren wird verglichen")
            for k, what in label(path, log).items():
                for r in out:
                    if r["path"] == path and r["rel"] == k and what in KINDS:
                        r["notes"].append(KINDS[what])
                        r["kind"] = what
    _scrubbed(out)
    P(1.0, "Fertig")
    return sorted(out, key=lambda r: (r.get("kind") in ("commentary", "described"), -r["points"]))


CLEAR = 10          # Punkte: so viel besser muss eine andere Spur sein, bevor sie vorgeschlagen wird


def better_track(path, rel):
    """Klingt eine andere Spur derselben Datei in derselben Sprache deutlich besser? dict(rel, points, now, why) oder None. Manche DVD hat neben einem
    blechernen 5.1 eine gute Stereospur. Kommentare und Hörfassungen kommen nicht in Frage."""
    au = ff.probe(path)["audio"]
    code = lambda a: TR.lang_from_tag(a["lang"])
    if not 0 <= rel < len(au) or not code(au[rel]):
        return None
    rest = [a["rel"] for a in au if a["rel"] != rel and code(a) == code(au[rel]) and not {"comment", "visual_impaired", "hearing_impaired"} & set(a.get("flags", ()))]
    if not rest:
        return None
    got = {k: judge(measure(path, k)) for k in [rel, *rest[:4]]}
    best = max(rest[:4], key=lambda k: got[k]["points"])
    if got[best]["points"] < got[rel]["points"] + CLEAR:
        return None
    from . import control as CT, dubs as DU
    x, y = (ff.read_all_mono(path, k, DU.SR) for k in (rel, best))
    vs = [CT.voice(z) for z in (x, y)]
    if None not in [v if v is None else 1 for v in vs] and DU.kind(x, y, *vs) != "same":          # andere Synchronfassung oder ein Kommentar: Das soll ein Mensch entscheiden
        return None
    return dict(rel=best, points=got[best]["points"], now=got[rel]["points"], why=next((m[1] for m in got[rel]["minus"]), ""))


def lines(rated):
    """Ergebnis als Text (Protokoll, Kommandozeile)."""
    import os
    out = []
    for k, r in enumerate(rated, 1):
        head = f"{k}. {os.path.basename(r['path'])}, Tonspur {r['rel'] + 1}: {r['grade']} ({r['points']} von 100)"
        out.append(head + (f", gesprochen wird {TR.lang_name(r['heard'][0])}" if r.get("heard") else ""))
        out += [f"   - {m[1]}. {m[2]}" for m in r["minus"]] or ["   - Keine Mängel gefunden."]
        out += [f"   - {n}" for n in r["notes"]]
    if len(rated) > 1:
        a, b = rated[0], rated[1]
        out.append("Beste Wahl: " + (f"{os.path.basename(a['path'])}, Tonspur {a['rel'] + 1}." if a["points"] - b["points"] >= 5 else
                                     "Die ersten beiden sind gleichwertig, entscheide nach Gehör."))
    return out


# Sprachen, die sich am Klang leicht verwechseln lassen: kein Grund für eine Warnung
_ALIKE = ({"no", "nn", "da", "sv"}, {"hr", "sr", "bs", "sl"}, {"cs", "sk"}, {"id", "ms"}, {"ru", "uk", "be"}, {"pt", "gl", "es"}, {"zh", "yue"}, {"de", "lb", "af", "nl"})


def other_language(heard, want):
    """Klingt die Spur eindeutig nach einer anderen Sprache als eingestellt? Dann deren Name, sonst None."""
    if not heard or heard[1] < 0.8 or not want:
        return None
    a, b = heard[0], want.split("-")[0].lower()
    if a == b or any(a in g and b in g for g in _ALIKE):
        return None
    return TR.lang_name(a)
