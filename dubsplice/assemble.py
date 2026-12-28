"""Die neue Tonspur schreiben: Lautstärke planen, Klang eingesetzter Stücke angleichen, überblenden, kodieren."""
import os
import subprocess
import threading
import wave
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import analysis as A, control as CT, dynamics as DY, ff, match as MA, output as O, ownclips as OC
from .loudness import Meter, track_loudness
from .jobs import de_pre, en_pre


def _downmix_matrix(C):
    if C == 1:
        return np.array([[1.0, 1.0]])
    if C == 2:
        return np.eye(2)
    m = np.zeros((C, 2))
    m[0, 0] = m[1, 1] = 1
    m[2, :] = 0.707
    for i in range(4, C):
        m[i, (i - 4) % 2] = 0.707
    return m / 1.8


def _softclip(x):
    a = np.abs(x)
    over = a > 0.97
    if over.any():
        x[over] = np.sign(x[over]) * (0.97 + 0.03 * np.tanh((a[over] - 0.97) / 0.03))
    return x


def calibrate_delay(fmt, C, SR, bitrate, tmp, via_mkv):
    """Misst die Verzögerung, die Encoder (+Container) beim Abspielen erzeugen (z. B. AC3: 256 Samples),
    damit sie ausgeglichen werden kann."""
    spec = O.FORMATS[fmt]
    n = SR * 2
    rng = np.random.default_rng(0)
    sig = np.zeros((n, C), np.float32)
    a, b = int(0.5 * SR), int(1.5 * SR)
    env = np.hanning(b - a).astype(np.float32)[:, None]
    sig[a:b] = rng.standard_normal((b - a, C)).astype(np.float32) * 0.2 * env
    path = os.path.join(tmp, "calib." + spec["ext"])
    p = subprocess.run(O.writer_cmd(fmt, C, SR, bitrate, path), input=sig.tobytes(), capture_output=True,
                       check=False, **ff._POPEN_KW)
    if p.returncode != 0:
        raise RuntimeError("Encoder-Test fehlgeschlagen:\n" + p.stderr.decode("utf-8", "replace")[-1500:])
    dec = path
    if via_mkv:
        dec = os.path.join(tmp, "calib.mka")
        ff.run([ff.FFMPEG, "-v", "error", "-y", "-i", path, "-c", "copy", dec])
    y = ff.read_all_mono(dec, 0, SR)
    x = sig[a + SR // 10:b - SR // 10].mean(1)
    m = SR // 5
    g = y[a + SR // 10 - m:b - SR // 10 + m]
    if len(g) < len(x) + 1:
        return 0
    lag, q = A.gcc_lag(x, g, SR)
    ff.dbg(f"[Encoder] Testsignal: Verzögerung {lag - m:.2f} Samples, Güte {q:.1f}")
    if q < 6:
        return 0
    return int(round(lag)) - m


class _Sink:
    def __init__(self, w, total, delay):
        self.w, self.total, self.skip, self.written = w, total, max(0, delay), 0

    def _put(self, arr):
        self.w.stdin.write(np.ascontiguousarray(arr, np.float32).tobytes())

    def write(self, arr):
        if self.skip:
            k = min(self.skip, len(arr))
            arr = arr[k:]
            self.skip -= k
        arr = arr[:max(0, self.total - self.written)]
        if len(arr):
            self._put(arr)
            self.written += len(arr)

    def finish(self, C):
        if self.written < self.total:
            self._put(np.zeros((self.total - self.written, C), np.float32))
            self.written = self.total


def valid_boost(x):
    """Ist das eine gültige Angabe für Job.boost?"""
    if x in ("", "max", "ref"):
        return True
    try:
        return -40 <= float(x[4:]) <= -8 if x.startswith("lufs") else -20 <= float(x) <= 20
    except ValueError:
        return False


BOOST_PEAK, BOOST_MAX = -1.5, 20.0      # dB: höchster Pegel nach dem Anheben (Reserve für den Encoder), größte Anhebung


def shifted(segs, ms):
    """Ton der anzupassenden Fassung in allen Stücken um ms Millisekunden verschieben (+ = später). Die Schnitte bleiben."""
    if not ms:
        return segs
    return [dict(s, d=s["d"] - ms / 1000) if s["src"] == "de" else dict(s) for s in segs]


class _Alts:
    """Weitere Fassungen, jede schon auf der Zeitachse der Referenz. Stücke daraus tragen alt = Nummer der Fassung ab 1."""

    def __init__(self, paths, SR, layout, C, ring):
        self.s = [ff.SeekStream(ff.decode_cmd(p, 0, SR, layout=layout), C, ring, f"Weitere Fassung {n}") for n, p in enumerate(paths, 1)]

    def of(self, seg):
        return self.s[int(seg["alt"]) - 1]

    def close(self):
        for x in self.s:
            x.close()


def _alt_stream(alt, SR, layout, C, ring):
    return _Alts(alt, SR, layout, C, ring) if alt else None


def _spoken(job, ea, da, res, segs):
    """Sprechwahrscheinlichkeit der neuen Spur (CT.HZ Werte je Sekunde) oder None."""
    v = res.get("voices")
    if not v:
        with ThreadPoolExecutor(2) as ex:
            a = ex.submit(lambda: CT.voice(ff.read_all_mono(job.en_path, ea["rel"], 8000, en_pre(job))))
            b = ex.submit(lambda: CT.voice(ff.read_all_mono(job.de_path, da["rel"], 8000, de_pre(job, res["ratio"], da))))
            v = a.result(), b.result()
    return None if v[0] is None or v[1] is None else CT.joined(v[0], v[1], segs)


ENDS = 90.0             # s am Anfang und Ende, in denen Verleih- und Studio-Logos laufen


def _without_ends(tall):
    """Höchster Pegel (dB) des Films ohne die ersten und letzten 90 s, bei kurzen Filmen ohne je ein Zwanzigstel"""
    n = min(int(ENDS / DY.HOP), len(tall) // 20)
    return float(20 * np.log10(max(float(tall[n:len(tall) - n].max()) if len(tall) > 2 * n else 0.0, 1e-9)))


def _level_plan(job, ea, da, res, segs, SR, layout, C, P, alt=None, speech=True):
    """Lautstärke der neuen Spur planen, gemessen genau an den verwendeten Stücken. Rückgabe: dict(up=Änderung in dB, peak=höchster Pegel
    vorher, aim=Ziel in LUFS oder None, have=Lautheit vorher, lifted=angehobene Äußerungen, cut=stärkster Eingriff des Begrenzers in dB,
    curve=dynamics.Curve oder None)."""
    none = dict(up=0.0, peak=-99.0, aim=None, have=None, lifted=0, cut=0.0, curve=None, after=None)
    aim = None
    if job.boost == "ref":
        aim = track_loudness(job.en_path, ea["rel"], en_pre(job))
        if aim is None:
            return none
    elif job.boost.startswith("lufs"):
        aim = float(job.boost[4:])
    meter = Meter(SR, C, layout) if aim is not None else None
    BLK = SR * 5
    en = ff.SeekStream(ff.decode_cmd(job.en_path, ea["rel"], SR, layout=layout, pre_filters=en_pre(job)), C, BLK, "Referenz")
    de = ff.SeekStream(ff.decode_cmd(job.de_path, da["rel"], SR, layout=layout, pre_filters=de_pre(job, res["ratio"], da)),
                       C, BLK + _back(segs, SR), "Anzupassen")
    al = _alt_stream(alt, SR, layout, C, BLK)
    hop = int(SR * DY.HOP)
    top, tall, power = 0.0, np.zeros(segs[-1]["n1"] // hop + 2), np.zeros(segs[-1]["n1"] // hop + 2)
    try:
        for s in segs:
            stream = al.of(s) if s.get("alt") else {"de": de, "en": en}.get(s["src"])
            if stream is None:
                if meter:
                    for j in range(0, s["n1"] - s["n0"], BLK):
                        meter.put(np.zeros((min(BLK, s["n1"] - s["n0"] - j), C), np.float32))
                continue
            n, g = s["n1"] - s["n0"], 10 ** (s["gain"] / 20)
            for j in range(0, n, BLK):
                x = stream.read(s["src0"] + j, min(BLK, n - j))
                if len(x):
                    top = max(top, g * float(max(x.max(), -x.min())))
                    i0 = s["n0"] + j
                    at = np.arange(0, len(x), hop)
                    k = (i0 + at) // hop                          # ein Wert zählt für beide Rasterfelder, die er berührt
                    hi, sq = np.maximum.reduceat(np.abs(x).max(1), at) * g, np.add.reduceat((x * x).mean(1), at) / hop * g * g
                    np.maximum.at(tall, k, hi)
                    np.maximum.at(tall, np.minimum(k + 1, len(tall) - 1), hi)
                    np.add.at(power, k, sq)
                    if meter:
                        meter.put(x * np.float32(g))
                P((s["n0"] + j) / segs[-1]["n1"])
        have = meter.finish() if meter else None
    finally:
        en.close()
        de.close()
        if al:
            al.close()
        if meter:
            meter.close()
    peak = 20 * np.log10(max(top, 1e-9))
    if peak < -80 or meter and have is None:                      # praktisch stumm
        return dict(none, peak=peak, aim=aim, have=have)
    gain, lifted = np.zeros(len(tall)), 0
    if job.dynamics and speech:
        v = _spoken(job, ea, da, res, segs)
        if v is not None and len(v):
            gain, lifted = DY.lift(np.sqrt(power), v, CT.HZ, job.dynamics)
    loud_ends = 0.0
    if job.boost == "max":
        inner = _without_ends(tall)
        loud_ends = max(0.0, peak - inner) if inner > -80 else 0.0      # so viel lauter sind Studio-Logo oder Abspann: Sie bremsen den Film nicht, der Begrenzer fängt sie ab
        up = float(min(BOOST_MAX, max(0.0, BOOST_PEAK - peak + loud_ends)))
    elif aim is not None:
        want = aim - have - DY.change(np.sqrt(power), gain)
        up = float(np.clip(want, -BOOST_MAX, max(0.0, min(BOOST_MAX, DY.headroom(tall, gain, BOOST_PEAK)))))
    else:
        up = float(job.boost or 0.0)
    red = DY.limit(tall, gain + up, BOOST_PEAK) if job.boost != "max" or lifted or loud_ends else np.zeros(len(tall))
    if job.boost not in ("ref", "") and not job.boost.startswith("lufs") and not job.dynamics and up <= 0:
        red[:] = 0                                              # nur leiser gestellt: nichts zu begrenzen
    total = gain - red
    after = have + up + DY.change(np.sqrt(power), total) if have is not None else None
    busy = bool(np.abs(total).max() > 0.05)
    return dict(up=up, peak=peak, aim=aim, have=have, lifted=lifted, cut=float(red.max()), after=after, curve=DY.Curve(total, SR) if busy else None)


def _air(job, ea, da, res, segs, SR, layout, log):
    """Höhen vom Original (air.py) oder None"""
    from . import air as AI, control as CT
    if not job.air:
        return None
    pre = de_pre(job, res["ratio"], da)
    k = float(res["ratio"])

    def reader(path, rel):
        def read(t, n):
            cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{t:.3f}", "-t", f"{n / 48000:.3f}", "-i", path, "-map", f"0:a:{rel}", "-ac", "1", "-ar", "48000", "-f", "f32le", "-"]
            return np.frombuffer(subprocess.run(cmd, capture_output=True, check=False, **ff._POPEN_KW).stdout, np.float32)
        return read
    try:
        with ThreadPoolExecutor(2) as ex:
            E, G = ex.map(lambda a: ff.read_all_mono(*a), ((job.en_path, ea["rel"], AI.SR8, en_pre(job)), (job.de_path, da["rel"], AI.SR8, pre)))
        v = res.get("voices")
        talk = v[0] if v and v[0] is not None else CT.voice(E)
        return AI.plan(reader(job.en_path, ea["rel"]), reader(job.de_path, da["rel"]), E, G, segs, talk, len(E) / AI.SR8, len(G) / AI.SR8 / k, SR, log)
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 – ohne geliehene Höhen geht es auch
        ff.dbg(f"[Höhen] nicht möglich: {e}")
        return None


DULL = 6.0              # dB: So viel müssten die Höhen fehlen, damit der Bericht das Aufhellen vorschlägt


BACK = 60.0             # s: weiter zurück wird lieber neu gelesen als so viel Ton im Speicher gehalten


def _back(segs, SR):
    """So viele Werte muss der Lesepuffer zurückreichen, damit kurze Rücksprünge in der Synchronspur (ruhiger Ton aus der Nähe, andere Aufnahmen) nicht
    jedes Mal die Datei von vorn lesen: Bei hundert Sprüngen dauerte ein Film sonst eine Stunde länger."""
    far, most = 0, 0
    for s in segs:
        if s["src"] == "de" and not s.get("alt"):
            most = max(most, min(far - s["src0"], int(BACK * SR)) if far - s["src0"] <= BACK * SR else 0)
            far = max(far, s["src0"] + s["n1"] - s["n0"])
    return most + SR if most > 0 else 0


def _own(job, ea, da, res, SR, layout, C):
    """Eigene Tonstücke aus dem Editor, fertig zum Einmischen, oder None"""
    clips = OC.clean(res.get("own_clips"), res.get("E_dur"))
    if not clips:
        return None
    open_ = {}

    def read(src, start, n):
        if src not in open_:
            path, a, flt = (job.en_path, ea, en_pre(job)) if src == "en" else (job.de_path, da, de_pre(job, res["ratio"], da))
            open_[src] = ff.SeekStream(ff.decode_cmd(path, a["rel"], SR, layout=layout, pre_filters=flt), C, SR * 5, "Eigene Stücke")
        return np.concatenate([open_[src].read(start + k, min(SR * 5, n - k)) for k in range(0, n, SR * 5)])
    try:
        return OC.Layer(clips, SR, read, job.shift_ms / 1000).load()
    finally:
        for s in open_.values():
            s.close()


def _tones(job, ea, da, res, segs, SR, layout, C, alt):
    """Klangunterschied der Quellen lernen, aus denen Stücke eingesetzt werden: {"en": Tone, "alt1": Tone, …}."""
    if not job.match_sound and not job.clearer:
        return {}
    kind = lambda s: f"alt{int(s['alt'])}" if s.get("alt") else s["src"]
    need = [k for k in ("en", *(f"alt{n}" for n in range(1, len(alt or ()) + 1))) if sum(s["b"] - s["a"] for s in segs if kind(s) == k) >= 0.5]
    places = MA.spots(segs)
    asked = list(need)
    if "en" not in need:                    # auch ohne Einsätze: Klingt die Fassung dumpfer als das Original?
        need = ["en", *need]
    if not need or len(places) < 6:
        return {}

    def read(cmd, starts):
        """Alle Stellen in einem Durchgang vorwärts lesen."""
        st, out, n = ff.SeekStream(cmd, C, int(SR * (MA.SECS + 6)), "Klang"), {}, int(MA.SECS * SR)
        try:
            for t in sorted(starts):
                out[t] = st.read(int(round(t * SR)), n)
        finally:
            st.close()
        return out
    cmds = {"en": lambda: ff.decode_cmd(job.en_path, ea["rel"], SR, layout=layout, pre_filters=en_pre(job)),
            **{f"alt{n}": lambda p=p: ff.decode_cmd(p, 0, SR, layout=layout) for n, p in enumerate(alt or (), 1)}}
    try:
        with ThreadPoolExecutor(3) as ex:
            fd = ex.submit(read, ff.decode_cmd(job.de_path, da["rel"], SR, layout=layout, pre_filters=de_pre(job, res["ratio"], da)), {t + d for t, d in places})
            fs = {k: ex.submit(read, cmds[k](), {t for t, _ in places}) for k in need}
            D, S = fd.result(), {k: f.result() for k, f in fs.items()}
        out = {k: MA.learn(lambda t, n: D[t], lambda t, n, k=k: S[k][t], places, SR) for k in (need if job.clearer else asked)} if job.match_sound else {}
        at = {t: t + d for t, d in places}
        up = MA.clearer(lambda t, n: S["en"][t], lambda t, n: D[at[t]], places, SR)
        if up is not None and up.tone.max() >= DULL and not job.clearer:
            res["dull"] = dict(db=float(up.tone.max()), hz=float(up.bands[int(np.argmax(up.tone))]))
        if job.clearer:
            if up is not None:                      # eingesetzte Stücke müssen dann zum helleren Klang passen
                out = {k: None if t is None else MA.Tone(t.bands, t.tone + up.tone if np.any(t.tone) else t.tone, t.hiss, SR) for k, t in out.items()}
                out["de"] = up
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 – ohne Angleichen geht es auch
        ff.dbg(f"[Klang] Angleichen nicht möglich: {e}")
        return {}
    return {k: t for k, t in out.items() if t is not None}


def _assemble(job, ea, da, res, segs, SR, layout, C, wcmd, prev_dir, P, delay=0, boost=0.0, alt=None, tones=None, curve=None, air=None, own=None):
    hs = [0] + [int(s.get("xf", job.xfade_ms / 1000) * SR / 2) for s in segs[1:]]
    de_flt = de_pre(job, res["ratio"], da)
    BLK = SR * 5
    en = ff.SeekStream(ff.decode_cmd(job.en_path, ea["rel"], SR, layout=layout, pre_filters=en_pre(job)), C, BLK + SR * 2, "Referenz")
    de = ff.SeekStream(ff.decode_cmd(job.de_path, da["rel"], SR, layout=layout, pre_filters=de_flt),
                       C, BLK + SR * 2 + _back(segs, SR), "Anzupassen")
    al = _alt_stream(alt, SR, layout, C, BLK + SR * 2)
    w = ff.popen(wcmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, **ff._POPEN_KW)
    werr = []
    threading.Thread(target=lambda: werr.extend(l.decode("utf-8", "replace") for l in w.stderr),
                     daemon=True).start()
    total = segs[-1]["n1"]
    dm = _downmix_matrix(C)
    previews = []
    if job.previews:
        for i in range(1, len(segs)):
            b, s = segs[i]["n0"], segs[i]
            if res.get("lost") and (s["src"] == "de" and not s.get("room") and s.get("level_jump") is None or previews and b - previews[-1]["at"] < 4 * SR):
                continue                # hunderte überbrückte Aussetzer: nur gefüllte und auffällige Stellen, benachbarte zusammen
            previews.append(dict(at=b, lo=max(0, b - 5 * SR), hi=min(total, b + 5 * SR),
                                 data=np.zeros((min(total, b + 5 * SR) - max(0, b - 5 * SR), 2),
                                               np.float32), seg=i))
    pending = None
    out_pos = 0
    sink = _Sink(w, total, 0)
    if delay < 0:
        sink.w.stdin.write(np.zeros((-delay, C), np.float32).tobytes())
        sink.written = -delay
    else:
        sink.skip = delay
    try:
        for i, s in enumerate(segs):
            pre = hs[i]
            post = hs[i + 1] if i < len(segs) - 1 else 0
            n_total = s["n1"] - s["n0"] + pre + post
            ov_in, ov_out = 2 * pre, 2 * post
            if ov_in:
                kk = (np.arange(ov_in) + 0.5) / ov_in
                fin = np.sin(np.pi / 2 * kk).astype(np.float32)[:, None]
                fout = np.cos(np.pi / 2 * kk).astype(np.float32)[:, None]
            stream = al.of(s) if s.get("alt") else {"de": de, "en": en}.get(s["src"])
            tone = (tones or {}).get(f"alt{int(s['alt'])}" if s.get("alt") else s["src"])
            if s.get("calm") and s["src"] == "en" and not s.get("alt"):
                from .stems import Calm
                stream = Calm(en, s["src0"] - pre, n_total, SR, tone.half if tone is not None else 0)
            g = np.float32(10 ** ((s["gain"] + boost) / 20))
            ff.dbg(f"[Zusammenbau] Stück {i + 1}/{len(segs)}: {s['src'].upper()} {ff.fmt_time(s['a'])}–"
                   f"{ff.fmt_time(s['b'])}, Quelle ab Sample {s['src0'] - pre}, {n_total} Samples, "
                   f"Überblendung ein {ov_in} / aus {ov_out} Samples, Faktor {float(g):.4f}")
            src0 = s["src0"] - pre
            new_pending = []
            j = 0
            while j < n_total:
                m = min(BLK, n_total - j)
                if tone is not None:
                    blk = tone.shape(stream.read(src0 + j - tone.half, m + 2 * tone.half), s["n0"] - pre + j)
                else:
                    blk = stream.read(src0 + j, m) if stream is not None else np.zeros((m, C), np.float32)
                if air is not None and s["src"] == "de" and not s.get("room") and not s.get("alt"):
                    high = air.take(en, s["n0"] - pre + j, m)
                    if high is not None:
                        blk = blk + high
                if g != 1:
                    blk *= g
                if tone is not None and tone.noise is not None:
                    blk += (tone.hum(s["n0"] - pre + j, m) * np.float32(10 ** (boost / 20)))[:, None]
                if curve is not None:
                    blk *= curve.at(s["n0"] - pre + j, m)[:, None]
                if g != 1 or tone is not None or curve is not None or air is not None:
                    _softclip(blk)
                if j < ov_in:
                    e = min(ov_in, j + m)
                    blk[: e - j] = blk[: e - j] * fin[j:e] + pending[j:e] * fout[j:e]
                emit_end = min(m, n_total - ov_out - j)
                if emit_end < m:
                    new_pending.append(blk[max(0, emit_end):])
                if emit_end > 0:
                    part = blk[:emit_end]
                    if own is not None:
                        part = own.mix(part, out_pos, 10 ** (boost / 20), curve.at if curve is not None else None)
                        _softclip(part)
                    sink.write(part)
                    o0, o1 = out_pos, out_pos + emit_end
                    for pv in previews:
                        lo, hi = max(o0, pv["lo"]), min(o1, pv["hi"])
                        if hi > lo:
                            pv["data"][lo - pv["lo"]:hi - pv["lo"]] = part[lo - o0:hi - o0] @ dm
                    out_pos = o1
                j += m
                P(out_pos / total)
            pending = np.concatenate(new_pending) if new_pending else None
        sink.finish(C)
        w.stdin.close()
        w.wait()
        if w.returncode != 0:
            raise RuntimeError("Fehler beim Kodieren:\n" + "".join(werr)[-2000:])
    except BrokenPipeError:
        w.wait()
        raise RuntimeError("Encoder abgebrochen:\n" + "".join(werr)[-2000:])
    finally:
        en.close()
        de.close()
        if al:
            al.close()
        if w.poll() is None:
            ff.kill(w)
    files = []
    if job.previews and prev_dir:
        os.makedirs(prev_dir, exist_ok=True)
        for n, pv in enumerate(previews, 1):
            fn = os.path.join(prev_dir, f"Uebergang_{n:02d}.wav")
            d = np.clip(pv["data"], -1, 1)
            with wave.open(fn, "wb") as wf:
                wf.setnchannels(2)
                wf.setsampwidth(2)
                wf.setframerate(SR)
                wf.writeframes((d * 32767).astype("<i2").tobytes())
            files.append((pv["seg"], fn))
    return out_pos, files
