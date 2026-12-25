"""Eingesetzte Stücke an den Klang ihrer Umgebung angleichen.

Fehlt der Synchronfassung eine Szene, kommt der Ton dort aus der Referenz (oder einer zweiten Fassung). Ist die Lautstärke angeglichen, verrät sich
das Stück immer noch durch seine Klangfarbe: heller, dumpfer oder ohne das Bandrauschen, das davor und danach zu hören ist. learn() vergleicht
beide Quellen dort, wo sie denselben Film zeigen, Tone überträgt den Unterschied auf die eingesetzten Stücke."""
import numpy as np

from . import ff

N = 2048
TAPS = 1025                     # Länge des Filters (ungerade: genau in der Mitte, dadurch kein Zeitversatz)
WINDOWS, SECS = 110, 3.0        # so viele Stellen werden verglichen
CUT, LIFT = 12.0, 6.0           # dB: so stark wird höchstens abgesenkt / angehoben
AUDIBLE = 2.5                   # dB: darunter hört man den Unterschied nicht, dann bleibt das Stück unangetastet
BANDS = np.array([50, 80, 125, 200, 315, 500, 800, 1250, 2000, 3150, 5000, 8000, 11000, 14000, 17000, 20000], float)


def _frames(x):
    m = len(x) // N
    return np.abs(np.fft.rfft(x[:m * N].reshape(m, N) * np.hanning(N), axis=1)) ** 2


def spots(segs, alt=False):
    """Stellen (s, Versatz), an denen beide Quellen dieselbe Szene zeigen."""
    good = [(s["a"], s["b"], s["d"]) for s in segs if s["src"] == "de" and not s.get("alt") and not s.get("room") and s["b"] - s["a"] >= SECS + 1]
    if not good:
        return []
    out, whole = [], sum(b - a - SECS for a, b, _ in good)
    for x in np.linspace(0, whole, WINDOWS + 2)[1:-1]:
        for a, b, d in good:
            if x <= b - a - SECS:
                out.append((a + x, d))
                break
            x -= b - a - SECS
    return sorted(set(out))


def learn(read_dub, read_src, places, SR):
    """Unterschied lernen. read_*(Sekunde, Dauer) -> Ton (n, Kanäle). Rückgabe: Tone oder None, wenn es nichts anzugleichen gibt."""
    f = np.fft.rfftfreq(N, 1 / SR)
    D, S = [], []
    for t, d in places:
        a, b = read_dub(t + d, SECS), read_src(t, SECS)
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        n = min(len(a), len(b))
        if n < SR:
            continue
        D.append(_frames(a[:n].mean(1)))
        S.append(_frames(b[:n].mean(1)))
    if len(D) < 6:
        return None
    spot = np.concatenate([np.full(len(x), i) for i, x in enumerate(D)])
    D, S = np.concatenate(D), np.concatenate(S)
    voice = (f > 200) & (f < 4000)
    eD, eS = D[:, voice].mean(1), S[:, voice].mean(1)
    ok = (eD > 1e-7) & (eS > 1e-7)                  # stille Bilder sagen nichts
    if ok.sum() < 100:
        return None
    D, S, eD, eS, spot = D[ok], S[ok], eD[ok], eS[ok], spot[ok]
    use = [b for b in BANDS if b < SR / 2 * 0.95]
    band = lambda P: np.array([10 * np.log10(P[:, (f > b / 1.28) & (f < b * 1.28)].mean() + 1e-20) for b in use])
    use_a = np.array(use)
    ref = (use_a >= 300) & (use_a <= 3200)
    bD, bS = band(D), band(S)
    # Zwei Hälften messen unabhängig. Was nur eine sieht, ist Zufall (andere Stimmen, andere Szene) und wird entsprechend abgeschwächt
    # Je Stelle der Unterschied beider Quellen, darüber der Median: So verzerrt keine einzelne laute Stimme das Ergebnis
    each = np.array([band(D[spot == k]) - band(S[spot == k]) for k in np.unique(spot) if (spot == k).sum() >= 10])
    if len(each) < 6:
        return None
    each -= each[:, ref].mean(1, keepdims=True)     # die Lautstärke regelt schon der Pegelausgleich
    two = [np.median(each[k::2], 0) for k in (0, 1)]
    tone = (two[0] + two[1]) / 2
    tone = tone * tone ** 2 / (tone ** 2 + 1.5 * (two[0] - two[1]) ** 2 + 1.0)
    # Oben, wo die Quelle fast nichts mehr enthält, würde Anheben nur ihr Rauschen verstärken
    empty = bS < bS[ref].mean() - 55
    tone = np.clip(tone, -CUT, np.where(empty | (use_a > 12000), 0.0, np.where(use_a < 100, LIFT / 2, LIFT)))
    heard = (use_a >= 90) & (use_a <= 11500)
    if np.abs(tone[heard]).max() < AUDIBLE:
        tone[:] = 0.0
    # Rauschen: beide Quellen an Stellen, die in beiden leise sind
    calm = (eD < np.percentile(eD, 15)) & (eS < np.percentile(eS, 15))
    hiss = None
    if calm.sum() >= 40:
        nD, nS = band(D[calm]), band(S[calm]) + tone + (bD[ref].mean() - bS[ref].mean())
        high = (use_a >= 1900) & (use_a <= 8500)
        if (nD - nS)[high].min() > 2.5:                                         # die Synchronfassung rauscht deutlich stärker
            hiss = np.where(nD > nS + 1, 10 * np.log10(np.maximum(10 ** (nD / 10) - 10 ** (nS / 10), 1e-20)), -200.0)
            hiss[use_a < 250] = -200.0                                          # tief unten ist es Brummen oder Film, kein Rauschen
    if not tone.any() and hiss is None:
        return None
    return Tone(use_a, tone, hiss, SR)


def clearer(read_orig, read_dub, places, SR, most=9.0):
    """Dumpfe Synchronfassung: Um wie viel müsste sie oben angehoben werden, damit sie klingt wie das Original an denselben Stellen? Nur anheben, nur den
    Bereich der Sprachverständlichkeit und nur, wo die Aufnahme dort noch etwas enthält. Tone oder None"""
    global LIFT
    was, LIFT = LIFT, most
    try:
        t = learn(lambda x, n: read_orig(x, n), lambda x, n: read_dub(x, n), [(x, 0.0) for x, _ in places], SR)
    finally:
        LIFT = was
    if t is None:
        return None
    up = np.where((t.bands >= 1200) & (t.bands <= 12000), np.clip(t.tone, 0, most), 0.0)
    if up.max() < 3.0:                              # so wenig lohnt den Eingriff nicht
        return None
    return Tone(t.bands, up, None, SR)


class Tone:
    """Klangfarbe und Rauschen für eingesetzte Stücke."""

    def __init__(self, bands, tone, hiss, SR):
        self.bands, self.tone, self.hiss, self.SR = bands, tone, hiss, SR
        self.half = TAPS // 2
        self.fir = self._fir(10 ** (np.asarray(tone) / 20)) if np.any(tone) else None
        self.noise = None
        if hiss is not None:
            # _frames misst Leistung je Bin; weißes Rauschen mit Standardabweichung 1 ergibt dort die Summe der Fensterquadrate
            white = 10 * np.log10((np.hanning(N) ** 2).sum())
            self.noise = self._fir(10 ** ((np.asarray(hiss) - white) / 20))

    def _fir(self, gain):
        """Linearphasiger Filter aus Verstärkungen je Band."""
        f = np.fft.rfftfreq(4 * TAPS, 1 / self.SR)
        x = np.log(np.maximum(f, 1.0))
        g = np.exp(np.interp(x, np.log(self.bands), np.log(np.maximum(gain, 1e-10))))
        h = np.roll(np.fft.irfft(g, 4 * TAPS), self.half)[:TAPS]
        return (h * np.hanning(TAPS)).astype(np.float32)

    def shape(self, x):
        """x: Ton mit je half Werten Rand vorn und hinten -> gefilterter Ton ohne Rand."""
        if self.fir is None:
            return x[self.half:len(x) - self.half].copy()
        return np.stack([_convolve(x[:, c], self.fir) for c in range(x.shape[1])], 1)

    def hum(self, start, n):
        """n Werte Rauschen ab Position start; dieselbe Position ergibt immer dasselbe, damit Blöcke nahtlos aneinander passen."""
        if self.noise is None:
            return None
        B, out, i = 1 << 15, [], start - self.half
        while i < start + n + self.half:
            k, o = divmod(i, B)
            x = np.random.default_rng([7, k & 0xffffffff]).standard_normal(B).astype(np.float32)[o:]
            x = x[:start + n + self.half - i]
            out.append(x)
            i += len(x)
        return _convolve(np.concatenate(out), self.noise)

    def text(self):
        t = []
        big = int(np.argmax(np.abs(self.tone)))
        if np.any(self.tone):
            hz = self.bands[big]
            t.append(f"Klangfarbe bis {self.tone[big]:+.0f} dB bei {hz / 1000:.0f} kHz".replace(".", ",") if hz >= 1000 else f"Klangfarbe bis {self.tone[big]:+.0f} dB bei {hz:.0f} Hz")
        if self.noise is not None:
            t.append("Rauschen der Aufnahme beigemischt")
        return ", ".join(t)


def _convolve(x, h):
    """Nur der Teil, für den der Filter ganz im Signal liegt."""
    n = 1 << int(np.ceil(np.log2(len(x) + len(h))))
    y = np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(h, n), n)
    return y[len(h) - 1:len(x)].astype(np.float32)
