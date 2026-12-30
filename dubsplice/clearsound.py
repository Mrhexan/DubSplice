"""Hörproben in der Kontrolle in voller Güte: Der Ton kommt stückweise aus den Quellen selbst, in Stereo mit 48 kHz.

Für die Analyse genügt grober Ton (mono, 8 kHz), er liegt vollständig im Speicher. Hier dient er als Lineal: Jedes gelesene Stück wird an ihm ausgerichtet.
Passt es nicht dazu, bleibt es beim groben Ton, damit nie etwas anderes zu hören ist als später im Film."""
import subprocess
import threading
import wave

import numpy as np

from . import ff, ownclips as OC, stems as SM

SR, LOW, BLOCK, SLACK, KEEP = 48000, 8000, 8.0, 0.3, 24


class Clear:
    def __init__(self, job, ratio, sound):
        self.files = dict(en=(job.en_path, job.en_track, 1.0), de=(job.de_path, job.de_track, float(ratio)))
        self.low = dict(en=sound[0], de=sound[1])
        self.blocks, self.off, self.quiet, self.drawn, self.own = {}, {}, {}, [], None

    def _rough(self, which, a, n):
        """Dasselbe Stück aus dem groben Ton"""
        x, t = self.low[which], a * LOW + np.arange(n) * LOW / SR
        y = np.interp(t, np.arange(len(x)), x, 0.0, 0.0) if len(x) < 4 * LOW else self._interp(x, t)
        return np.stack([y, y], 1).astype(np.float32)

    @staticmethod
    def _interp(x, t):
        i0 = max(0, int(t[0]) - 1)
        part = x[i0:max(i0, int(t[-1]) + 3)]
        return np.interp(t - i0, np.arange(len(part)), part, 0.0, 0.0) if len(part) else np.zeros(len(t))

    def _read(self, which, a):
        """Block ab a (Zeit des Schnittplans) aus der Quelle, ausgerichtet am groben Ton, oder None"""
        path, rel, r = self.files[which]
        lead = SLACK + 0.2
        f0 = max(0.0, (a - lead + self.off.get(which, 0.0)) / r)
        cmd = [ff.FFMPEG, "-v", "error", "-nostdin", *ff.sound_at(path, f0, (BLOCK + 2 * lead) / r + 0.2), "-map", f"0:a:{int(rel or 0)}", "-ac", "2", "-ar", str(SR), "-f", "f32le", "pipe:1"]
        p = subprocess.run(cmd, capture_output=True, check=False, timeout=60, **ff._POPEN_KW)
        x = np.frombuffer(p.stdout[:len(p.stdout) // 8 * 8], np.float32).reshape(-1, 2)
        if len(x) < SR:
            return None
        n = int(len(x) * r)
        if abs(r - 1) > 1e-6:
            t = np.arange(n) / r
            x = np.stack([np.interp(t, np.arange(len(x)), x[:, k]) for k in (0, 1)], 1).astype(np.float32)
        begin = f0 * r                                          # hier beginnt x nach der Uhr der Datei
        k = SR // LOW
        mono = x[:len(x) // k * k].mean(1).reshape(-1, k).mean(1)
        i = max(0, int(a * LOW))
        want = self.low[which][i:i + int(BLOCK * LOW)]
        if len(want) < LOW or float(np.abs(want).max(initial=0)) < 2e-3:
            return None
        N = 1 << int(np.ceil(np.log2(len(mono) + len(want))))
        c = np.fft.irfft(np.fft.rfft(mono, N) * np.conj(np.fft.rfft(want, N)), N)[:max(1, len(mono) - len(want) // 2)]
        j = int(np.abs(c).argmax())
        got = mono[j:j + len(want)]
        w = want[:len(got)]
        q = abs(float((got * w).sum())) / (float(np.sqrt((got * got).sum() * (w * w).sum())) + 1e-9)
        if q < 0.7:
            ff.dbg(f"[Hörprobe] {which} bei {a:.1f} s: passt nicht zum Lineal ({q:.2f}), bleibt grob")
            return None
        gain = float(np.sqrt((w * w).sum() / ((got * got).sum() + 1e-9)))
        self.off.setdefault(which, 0.0)
        s = int(round((j / LOW + (a - i / LOW)) * SR))
        y = x[s:s + int(BLOCK * SR)] * gain
        ff.dbg(f"[Hörprobe] {which} bei {a:.1f} s: Uhr der Datei {begin + j / LOW - i / LOW:+.3f} s, Güte {q:.2f}")
        return np.concatenate([y, np.zeros((int(BLOCK * SR) - len(y), 2), np.float32)]) if len(y) < BLOCK * SR else y

    def take(self, which, a, n):
        """n Werte ab der Zeit a"""
        out = self._rough(which, a, n)
        k0, k1 = int(max(0.0, a) // BLOCK), int(max(0.0, a + n / SR) // BLOCK)
        for k in range(k0, k1 + 1):
            key = which, k
            if key not in self.blocks:
                try:
                    y = self._read(which, k * BLOCK)
                except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as e:
                    ff.dbg(f"[Hörprobe] {e}")
                    y = None
                while len(self.blocks) >= KEEP:
                    self.blocks.pop(next(iter(self.blocks)))
                self.blocks[key] = y
            y = self.blocks[key]
            if y is None:
                continue
            at = int(round((k * BLOCK - a) * SR))
            i, j = max(0, at), min(n, at + len(y))
            if j > i:
                out[i:j] = y[i - at:j - at]
        return out


    def calm(self, a, n):
        """Wie take, aus der Referenz und ohne Stimme. Gerechnet wird in festen Blöcken, damit dieselbe Stelle immer gleich klingt"""
        out, edge = np.zeros((n, 2), np.float32), int(SM.EDGE * SR)
        for k in range(int(max(0.0, a) // BLOCK), int(max(0.0, a + n / SR) // BLOCK) + 1):
            if k not in self.quiet:
                while len(self.quiet) >= KEEP:
                    self.quiet.pop(next(iter(self.quiet)))
                self.quiet[k] = SM.calm(self.take("en", k * BLOCK - SM.EDGE, int(BLOCK * SR) + 2 * edge))[edge:-edge]
            at = int(round((k * BLOCK - a) * SR))
            i, j = max(0, at), min(n, at + int(BLOCK * SR))
            if j > i:
                out[i:j] = self.quiet[k][i - at:j - at]
        return out


def own_layer(clear, clips):
    """Eigene Tonstücke für die Vorschau"""
    return OC.Layer(clips, SR, lambda src, start, n: clear.take(src, start / SR, n)) if clips else None


def mix(clear, segs, a0, a1):
    """Neue Tonspur zwischen a0 und a1 nach der Schnittliste, mit denselben Überblendungen wie im fertigen Film: Stereo, 48 kHz"""
    n = int((a1 - a0) * SR)
    out, t = np.zeros((n, 2), np.float32), a0 + np.arange(n) / SR
    for i, s in enumerate(segs):
        if s["b"] <= a0 or s["a"] >= a1 or s["src"] == "sil":
            continue
        xin = max(0.003, s.get("xf", 0.02)) if i else 0.0
        xout = max(0.003, segs[i + 1].get("xf", 0.02)) if i + 1 < len(segs) else 0.0
        i0, i1 = max(0, int((s["a"] - xin / 2 - a0) * SR)), min(n, int(np.ceil((s["b"] + xout / 2 - a0) * SR)))
        if i1 <= i0:
            continue
        x, w = t[i0:i1], np.ones(i1 - i0, np.float32)
        if xin:
            w *= np.sin(np.pi / 2 * np.clip((x - (s["a"] - xin / 2)) / xin, 0, 1))
        if xout:
            w *= np.cos(np.pi / 2 * np.clip((x - (s["b"] - xout / 2)) / xout, 0, 1))
        y = clear.calm(x[0], i1 - i0) if s["src"] == "en" and s.get("calm") else clear.take("en" if s["src"] == "en" else "de", x[0] + (s.get("d", 0.0) if s["src"] == "de" else 0.0), i1 - i0)
        out[i0:i1] += y * (w * 10 ** (s.get("gain", 0.0) / 20))[:, None]
    if getattr(clear, "drawn", None):
        from .dynamics import own_gain
        out *= own_gain(clear.drawn, t)[:, None]
    if clear.own is not None:
        out = clear.own.mix(out, int(round(a0 * SR)), 1.0, (lambda p, k: own_gain(clear.drawn, np.arange(p, p + k) / SR)) if clear.drawn else None)
    return out


def render(clear, segs, a0, a1, path):
    """Hörprobe als WAV, auf gute Lautstärke gebracht"""
    out = mix(clear, segs, a0, a1)
    out = out / max(float(np.abs(out).max(initial=0)) or 1.0, 0.3) * 0.9
    with wave.open(path, "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes((out * 32767).astype("<i2").tobytes())
    return path


STEP = 4.0              # s: in solchen Stücken wird der Ton beim Abspielen nachgeliefert


PREVIEW = 0.9           # etwas Luft beim Anhören. Die Pegelanzeige im Browser (VU_PLAY) rechnet das wieder heraus


SPLIT = 640             # Breite je Bild im Splitscreen. Beide zusammen bleiben in dem, was der Browser als Strom annimmt


def split_box(dar):
    """Größe je Bild im Splitscreen, in der Form der Referenz"""
    return SPLIT, int(SPLIT / min(3.0, max(1.0, dar or 16 / 9)) / 2) * 2


def _split(box, rights, fps=""):
    """Filter: links die Referenz (Eingang 0), rechts die andere Fassung. rights: [(Eingang, Tempo, ab, Dauer)]. Was dort fehlt, bleibt schwarz.
    Das erste Bild gilt ab sofort: Es liegt oft einen Bruchteil später als das linke, sonst bliebe der Anfang schwarz"""
    w, h = box
    fit = f"yadif=deint=interlaced,scale=w='trunc(min({w},{h}*dar)/2)*2':h='trunc(min({h},{w}/dar)/2)*2',setsar=1"
    out = [f"[0:V:0]{fit}{fps},pad={2 * w}:{h}:({w}-iw)/2:({h}-ih)/2[s0]"]
    for k, (i, r, a, n) in enumerate(rights):
        out.append(f"[{i}:V:0]setpts='if(eq(N,0),0,PTS*{r:.6f})',trim=duration={n:.3f},{fit},setpts=PTS+{a:.3f}/TB[p{k}]")
        out.append(f"[s{k}][p{k}]overlay=x={w}+({w}-w)/2:y=({h}-h)/2:eof_action=pass[s{k + 1}]")
    return ";".join(out) + f";[s{len(rights)}]format=yuv420p[v]"


def split_still(left, right, box):
    """Standbild beider Fassungen nebeneinander (JPEG). left, right: (Datei, Zeit in der Datei)"""
    pair = [x for x in (left, right) if x is left or x[1] >= 0]
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", *[y for f, t in pair for y in ("-ss", f"{max(0.0, t):.3f}", "-t", "1", "-i", f)], "-filter_complex", _split(box, [(1, 1.0, 0.0, 1.0)] if len(pair) > 1 else []),
                        "-map", "[v]", "-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4", "pipe:1"], capture_output=True, check=False, timeout=60, **ff._POPEN_KW)
    return p.stdout


def play(clear, segs, video, at, start, secs, big=False, beside=None):
    """Fortlaufend abspielen: Bild der Referenz ab start mit der neuen Tonspur, als MP4-Strom in kleinen Teilen. video: (Datei, Nummer der Bildspur), at: Zeit im Film -> Zeit in
    der Datei. Erzeugt wird nur so schnell, wie jemand liest. Die Bildrate bleibt die des Films, höchstens 30: Umgerechnet auf 25 ruckelt ein Film mit 24 Bildern.
    beside: Splitscreen, dict(path, off, ratio, parts, box). parts: [(von, bis, Versatz)], womit das Bild der anderen Fassung jeweils passt"""
    wide, high, crf = (1280, 720, "20") if big else (960, 720, "23")
    cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{max(0.0, start + at):.3f}", "-t", f"{secs:.3f}", "-i", video[0], "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "pipe:0", "-map", f"0:V:{video[1]}", "-map", "1:a",
           "-vf", f"yadif=deint=interlaced,scale='min({wide},iw)':'min({high},ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,fps='min(source_fps,30)',format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", crf, "-profile:v", "main", "-level", "3.1", "-g", "25", "-bf", "0",
           "-c:a", "aac", "-b:a", "192k", "-t", f"{secs:.3f}", "-movflags", "frag_keyframe+empty_moov+default_base_moof", "-f", "mp4", "pipe:1"]
    if beside:
        more, rights, r = [], [], beside["ratio"]
        for k, (a, b, d) in enumerate(beside["parts"]):
            pos = (a + d) / r + beside["off"]
            late = max(0.0, -pos) * r                       # dort hat die andere Fassung noch nicht angefangen
            more += ["-ss", f"{max(0.0, pos):.3f}", "-t", f"{(b - a) / r + 1:.3f}", "-i", beside["path"]]
            rights.append((k + 2, r, a - start + late, max(0.04, b - a - late + 0.1)))
        k = cmd.index("-map")
        cmd[k:k + 2] = [*more, "-filter_complex", _split(beside["box"], rights, ",fps='min(source_fps,30)'"), "-map", "[v]"]
        k = cmd.index("-vf")
        del cmd[k:k + 2]
    p = subprocess.Popen([x for x in cmd if x != "-nostdin"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)

    def feed():
        try:
            t, end = start, start + secs
            while t < end - 1e-6:
                u = min(end, t + STEP)
                p.stdin.write((mix(clear, segs, t, u) * PREVIEW).clip(-1, 1).astype("<f4").tobytes())
                t = u
        except (OSError, ValueError):                       # der Zuhörer ist weg
            pass
        finally:
            try:
                p.stdin.close()
            except OSError:
                pass
    threading.Thread(target=feed, daemon=True).start()
    try:
        while part := p.stdout.read1(1 << 16):
            yield part
    finally:
        p.kill()
        p.stdout.close()
        p.wait()
