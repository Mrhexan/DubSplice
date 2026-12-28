"""Fassungen aus anderen Aufnahmen: Manche Filme wurden für mehrere Sprachen doppelt gedreht. Szenen und Sätze sind dieselben, aber keine Einstellung
passt auf das Bild genau, und jede ist etwas anders lang. Der Musik zu folgen legt die Sätze dann um Sekunden daneben.

Hier wird Satz für Satz gesetzt. Die Sätze der anzupassenden Fassung sind zusammenhängende Sprechstücke. Für jedes wird der Versatz gesucht, bei dem
im Original im selben Rhythmus gesprochen wird; Sätze mit derselben Bedeutung geben die Richtung vor. Reihenfolge und Pausen bleiben erhalten."""
import numpy as np

from . import control as CT, ff

STEP = 0.1                      # s: Raster der Versätze
PAUSE, LONGEST = 0.4, 7.0     # s: ab dieser Pause beginnt ein neues Sprechstück, länger wird keines
REACH = 5.0                     # s: so weit vom bisherigen Versatz wird gesucht
VOTE, WIDE = 5.0, 0.45          # Gewicht eines Satzpaars und wie genau (s) es den Versatz nennt
JUMP, SLOPE = 0.9, 0.5          # was ein Wechsel des Versatzes kostet: fest und je Sekunde


def groups(p, hz=CT.HZ):
    """Sprechstücke einer Spur: [(von, bis)] in s. p: Sprechwahrscheinlichkeit"""
    on = np.flatnonzero(np.asarray(p) > 0.5)
    if not len(on):
        return []
    out = []
    for g in np.split(on, np.flatnonzero(np.diff(on) > PAUSE * hz) + 1):
        a, b = g[0] / hz, (g[-1] + 1) / hz
        while b - a > LONGEST:                      # an der stillsten Stelle der Mitte teilen
            i, j = int((a + 2) * hz), int((a + LONGEST) * hz)
            c = (i + int(np.argmin(np.convolve(p[i:j], np.ones(5) / 5, "same")))) / hz
            out.append((a, c))
            a = c
        if b - a >= 0.25:
            out.append((a, b))
    return out


def confirm(raw):
    """Einzelne Treffer beweisen nichts: Es zählt nur, was Nachbarn bestätigen. raw: [(Zeit in E, Versatz, Stärke)] -> [(Zeit, Versatz, Gewicht)]"""
    raw = sorted(raw)
    out = []
    for i, (t, d, s) in enumerate(raw):
        near = [x for x in raw[max(0, i - 5):i] + raw[i + 1:i + 6] if abs(x[0] - t) < 40]
        yes, no = sum(min(x[2], 3) for x in near if abs(x[1] - d) < 1.5), sum(min(x[2], 3) for x in near if abs(x[1] - d) >= 4)
        if yes >= 2 and yes >= no:
            out.append((t, d, min(1.0, 0.2 + s / 3)))
    return out


def follow(votes, prior):
    """Bisheriger Versatz, berichtigt nach den Satzpaaren: In ihrer Nähe gilt ihre Mitte, dazwischen wird übergeleitet."""
    if len(votes) < 4:
        return prior
    t, d, w = (np.array(x) for x in zip(*votes))
    mid = []
    for k in range(len(t)):
        near = np.abs(t - t[k]) < 15
        o = np.argsort(d[near])
        c = np.cumsum(w[near][o])
        mid.append(float(d[near][o][np.searchsorted(c, c[-1] / 2)]))
    mid = np.array(mid)

    def at(x):
        j = int(np.searchsorted(t, x))
        l, r = max(0, j - 1), min(len(t) - 1, j)
        far = min(abs(x - t[l]), abs(x - t[r]))
        if far > 40:
            return prior(x)
        return float(np.interp(x, t[[l, r]], mid[[l, r]])) if abs(mid[l] - mid[r]) < 3 and l != r else float(mid[l] if abs(x - t[l]) <= abs(x - t[r]) else mid[r])
    return at


def place(pE, pG, prior, votes, hz=CT.HZ):
    """Für jedes Sprechstück von G den Versatz bestimmen: [(von, bis, Versatz, Güte)], Zeiten in G. prior(t): bisheriger Versatz zur Zeit t in E."""
    gs = groups(pG, hz)
    if not gs:
        return []
    E = np.concatenate([[0.0], np.cumsum((np.asarray(pE) > 0.5) * 2.0 - 1.0)]) / hz                # Sprechen zählt +1, Schweigen −1 je Sekunde
    loud = np.asarray(pE) > 0.5
    start = np.concatenate([[False], loud[1:] & ~loud[:-1]])
    ons = np.flatnonzero(start) / hz
    ts = np.arange(0, len(pE) / hz, 1.0)
    ref = np.array([prior(t) for t in ts])
    k = int(round(REACH / STEP))
    lag = np.arange(-k, k + 1) * STEP
    cand, score = [], []
    for a, b in gs:
        i = int(np.argmin(np.abs(ts + ref - a)))                        # wo in E liegt dieses Stück bisher?
        d0 = float(ref[i])
        near = [v for v in votes if abs(v[0] + v[1] - a) < 6.0 or a - 0.8 <= v[0] + v[1] <= b]
        if near and min(abs(v[1] - d0) for v in near) > REACH - 1:
            d0 = float(np.median([v[1] for v in near]))
        off = np.round((d0 + lag) / STEP) * STEP
        x, y = a - off, b - off
        s = E[np.clip((y * hz).astype(int), 0, len(E) - 1)] - E[np.clip((x * hz).astype(int), 0, len(E) - 1)]
        s = np.where((x < 0) | (y > len(pE) / hz), -9.0, np.minimum(s, 6.0))
        if len(ons):                                                    # ein gemeinsamer Einsatz zählt extra
            j = np.clip(np.searchsorted(ons, x), 1, len(ons) - 1)
            s += 1.2 * np.exp(-0.5 * (np.minimum(np.abs(ons[j] - x), np.abs(ons[j - 1] - x)) / 0.15) ** 2)
        for t, d, q in votes:
            if a - 0.8 <= t + d <= b + 0.3:
                s += VOTE * min(1.0, q + 0.3) * np.exp(-0.5 * ((off - d) / WIDE) ** 2)
        s -= 0.06 * np.abs(off - d0)
        cand.append(off)
        score.append(s)
    # bester Weg: Die Reihenfolge bleibt, und Stücke überlappen sich nicht
    S, back = score[0], []
    for g in range(1, len(gs)):
        (a0, b0), (a1, _) = gs[g - 1], gs[g]
        o, n = cand[g - 1][:, None], cand[g][None, :]
        gap = a1 - b0
        room = gap - (n - o)                                            # Pause im neuen Film
        cost = np.where(np.abs(n - o) > 0.05, JUMP * min(1.0, 0.35 + 0.65 / max(0.3, gap) * 0.5) + SLOPE * np.minimum(np.abs(n - o), 4.0), 0.0)
        cost = np.where(room < 0.05, 50.0 + 20 * (0.05 - room), cost)
        m = S[:, None] - cost
        back.append(m.argmax(0))
        S = m.max(0) + score[g]
    way = [int(S.argmax())]
    for b in back[::-1]:
        way.append(int(b[way[-1]]))
    return [(a, b, float(cand[g][w]), float(score[g][w])) for g, ((a, b), w) in enumerate(zip(gs, way[::-1]))]


# ---------------------------------------------------------------------------- Welche Zeile wird hier gesagt?
SAID = 0.6              # so viel wahrscheinlicher als anderswo muss eine Zeile an dieser Stelle sein
AROUND = 20.0           # s: so weit um den bisherigen Versatz werden Zeilen geprüft


def lines(job, ea, log, tmp):
    """Was wird in der Referenz gesagt, auf Englisch? Ihre Untertitel, bei englischem Ton sonst eine Mitschrift: [(von, bis, Text)] in Zeit der Tonspur.
    Leer, wenn die Referenz nicht englisch ist und keine englischen Untertitel hat: Whisper rechnet nur mit englischen Übersetzungen."""
    from . import output as O, transcript as TS, translate as TR
    info = ff.probe(job.en_path)
    s = next((s for s in info["subs"] if s["text"] and TR.lang_from_tag(s["lang"]) == "en" and not s["forced"] and "forced" not in s["title"].lower()), None)
    if s:
        off = ea["start_time"] - info["start_time"]
        out = [(a - off, b - off, t) for a, b, t in O.extract_sub_track(job.en_path, s["rel"], tmp)]
        if len(out) >= 100:
            return out
    if job.ref_lang != "en":
        return []
    return TS.write(job.en_path, ea["rel"], job.ref_lang, job.whisper_model, log)


def listen(G, sr, gs, text, prior, lang, model, log=lambda m: None, progress=lambda f: None):
    """Für jedes Sprechstück von G und jede englische Zeile in der Nähe: Wie wahrscheinlich ist die Zeile seine Übersetzung? Das rechnet Whisper aus,
    ohne selbst zu übersetzen. Rückgabe: [(Zeit der Zeile, Versatz, Stärke)]"""
    import re

    import ctranslate2
    from faster_whisper.tokenizer import Tokenizer

    from . import speech as SP
    m = SP.full_model(model, log)
    tk = Tokenizer(m.hf_tokenizer, True, task="translate", language=lang)
    seq = list(tk.sot_sequence)
    plain = [re.sub(r"<[^>]+>|\{[^}]+\}|\[[^\]]*\]|\([^)]*\)|[♪#]", "", t.replace("\n", " ")).strip() for *_, t in text]
    tok = [tk.encode(" " + t) if re.search(r"[A-Za-z]{2}", t) else [] for t in plain]
    want = np.array([a + prior(a) for a, *_ in text])
    seen = {}
    for k, (a, b) in enumerate(gs):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        near = [j for j in np.flatnonzero(np.abs(want - a) < AROUND) if len(tok[j]) >= 2]
        t0 = max(0.0, a - 0.2)
        x = SP.resample_to_16k(G[int(t0 * sr):int((b + 0.3) * sr)], sr)
        if not near or len(x) < 4000 or np.abs(x).max() < 1e-4:
            continue
        f = m.feature_extractor((x / np.abs(x).max() * 0.9).astype(np.float32))[:, :3000]
        e = np.asarray(m.encode(np.pad(f, ((0, 0), (0, 3000 - f.shape[1])))).to_device(ctranslate2.Device.cpu))
        many = ctranslate2.StorageView.from_array(np.ascontiguousarray(np.repeat(e, len(near), 0)))
        for j, r in zip(near, m.model.align(many, seq, [tok[j] for j in near], min(1500, int((b - a + 0.5) * 50)))):
            p = float(np.mean(np.log(np.maximum(r.text_token_probs, 1e-9))))
            seen.setdefault(int(j), []).append((p, t0 + 0.02 * min([y for _, y in r.alignments] or [0])))
        progress((k + 1) / len(gs))
    out = []
    for j, ps in seen.items():
        p, t = max(ps)
        s = p - float(np.percentile([x for x, _ in ps], 60))
        if s > SAID and len(ps) >= 4:
            out.append((float(text[j][0]), t - float(text[j][0]), s))
    return out


def error(votes, offset):
    """Anteil der Satzpaare, die mit offset(Zeit in E) auf eine halbe Sekunde richtig liegen"""
    d = [abs(x[1] - o) for x in votes for o in (offset(x[0]),) if o is not None]
    return float(np.mean(np.array(d) < 0.5)) if len(d) >= 20 else None


def covered(votes, cut, near=0.5):
    """Wie error(), aber ein Satzpaar an einer Stelle ohne Zuordnung zählt als falsch"""
    d = [next((o for a, b, o in cut if a - 0.3 <= t < b), None) for t, _, _ in votes]
    return float(np.mean([o is not None and abs(x[1] - o) < near for x, o in zip(votes, d)])) if len(votes) >= 20 else None


def honest(votes, cut):
    """Wie error(), aber gemessen an Satzpaaren, die beim Setzen nicht mitgeholfen haben: Jede Hälfte prüft die Schnittliste cut(andere Hälfte)."""
    r = []
    for k in (0, 1):
        new = cut(votes[k::2])
        r.append(error(votes[1 - k::2], lambda t: next((d for a, b, d in new if a - 0.3 <= t < b), None)))
    return None if None in r else sum(r) / 2


# ---------------------------------------------------------------------------- Schnittliste
def _in_order(runs, slack=0.4):
    """Die schwerste Auswahl von Stücken, die im Film aufeinander folgen, ohne sich zu überlappen. Ausreißer fallen dabei weg."""
    s, e = np.array([a - d for a, _, d in runs]), np.array([b - d for _, b, d in runs])
    best, back = np.zeros(len(runs)), np.full(len(runs), -1)
    for k in range(len(runs)):
        ok = np.flatnonzero(e[:k] <= s[k] + slack)
        if len(ok):
            j = ok[int(np.argmax(best[ok]))]
            best[k], back[k] = best[j], j
        best[k] += e[k] - s[k]
    out, k = [], int(np.argmax(best)) if len(runs) else -1
    while k >= 0:
        out.append(runs[k])
        k = int(back[k])
    return out[::-1]


def pieces(placed, old, pG, dur, hz=CT.HZ):
    """Aus den gesetzten Sprechstücken und der bisherigen Zuordnung old = [(von, bis, Versatz)] (Zeit in E) eine neue: [(von, bis, Versatz)].

    Zwischen zwei Sätzen läuft die Pause der Aufnahme weiter, von beiden Seiten her. Reicht sie nicht, gilt die bisherige Zuordnung, solange dort in
    der Aufnahme niemand spricht; sonst bleibt die Stelle frei und bekommt den Ton der Referenz."""
    runs = []
    for a, b, d, _ in placed:
        if runs and abs(runs[-1][2] - d) < 0.06 and a - runs[-1][1] < 4.0:
            runs[-1][1] = b
        else:
            runs.append([a, b, d])
    runs = [r for r in runs if r[1] - r[2] > 0.2 and r[0] - r[2] < dur - 0.2]
    runs = _in_order(runs)
    loud = np.convolve(np.asarray(pG) > 0.5, np.ones(7), "same") > 0

    def quiet(x, y, d):
        """Teile von x..y, in denen die Aufnahme mit Versatz d vorhanden ist und schweigt"""
        i = np.arange(int(x * hz), int(y * hz))
        j = i + int(round(d * hz))
        ok = (j >= 0) & (j < len(loud))
        ok[ok] = ~loud[j[ok]]
        z = np.flatnonzero(np.diff(np.concatenate([[0], ok.astype(int), [0]])))
        return [(max(x, (i[0] + u) / hz), min(y, (i[0] + w) / hz)) for u, w in zip(z[::2], z[1::2]) if w - u >= 1.5 * hz] if len(i) else []

    def between(x, y):
        out = []
        for a, b, d in old:
            u, w = max(a, x), min(b, y)
            if w - u >= 1.5:
                out += [(p, q, d) for p, q in quiet(u, w, d)]
        return out
    out, at = [], 0.0
    for k, (a, b, d) in enumerate(runs):
        s, e = a - d, b - d
        before = a - runs[k - 1][1] if k else a                         # so lang ist die Pause davor in der Aufnahme
        room = s - at
        if room < 0 and k:                      # ein Hauch zu nah: beide Sätze behalten, die Grenze in die Mitte
            m = (at + s) / 2
            out[-1] = (out[-1][0], m, out[-1][2])
            s = at = m
            room = 0.0
        if k:
            # beide Seiten der Pause nutzen, jede höchstens so weit, wie dort niemand spricht
            use = max(0.0, min(before - 0.08, 2.0))
            if room <= 2 * use + 0.02:
                left = min(use, max(room - use, room / 2))
                out[-1] = (out[-1][0], at + left, out[-1][2])
                start = at + left
            else:
                l2, r2 = min(use, 0.6), min(use, 0.6)
                out[-1] = (out[-1][0], at + l2, out[-1][2])
                start = s - r2
                out += between(at + l2, start)
        else:
            start = max(0.0, s - min(before, 0.6))
            out += between(0.0, start)
        after = runs[k + 1][0] - b if k + 1 < len(runs) else 5.0
        out.append((max(start, 0.0), min(dur, e + min(0.15, after / 2)), d))
        at = out[-1][1]
    out += between(at, dur)
    return [x for x in out if x[1] - x[0] > 0.05]


def plan(new, res, votes):
    """Bereiche für res["plan"] aus pieces()"""
    v = np.array([x[0] for x in votes])
    return [dict(start=a, end=b, d=d, d_fine=d, chunks=[], ncc=0.6, cut_in=0.5, cut_out=0.5, pure_in=False, kind_in="replace" if k else None, reorder=False, pid=k, bid_out=k,
                 n_anchor=int(((v >= a) & (v < b)).sum()), by_picture=False, by_sentence=True) for k, (a, b, d) in enumerate(new)]


LOOK, LOW = 0.82, 0.45          # so ähnlich sind sich die Bilder höchstens (Mitte), und so viele liegen unter 0,8


def suspect(vE, vG, segs):
    """Zeigen beide Fassungen dieselben Szenen in anderen Aufnahmen? Verglichen wird das Bild dort, wo der Ton zugeordnet ist."""
    if vE is None or vG is None:
        return False
    q = []
    for a, b, d in segs:
        if b - a > 2:
            t = np.arange(a + 0.5, b - 0.5, 1.0)
            s = np.stack([vE.sim(vG, t, t + d + o) for o in np.linspace(-0.6, 0.6, 7)])
            s = np.where(np.isfinite(s), s, -1).max(0)
            q.append(s[s > -1])
    q = np.concatenate(q) if q else np.zeros(0)
    if len(q) < 600:
        return False
    ff.dbg(f"[Takes] Bildähnlichkeit Mitte {np.median(q):.3f}, unter 0,8: {np.mean(q < 0.8):.2f}")
    return bool(np.median(q) < LOOK and np.mean(q < 0.8) > LOW)


def doubled(old, E_dur, G_dur):
    """Bleibt in beiden Fassungen viel übrig, das in der anderen fehlt? Gekürzte Fassungen lassen nur auf einer Seite etwas übrig. Auf beiden zugleich
    heißt: Die Szenen sind da, aber in anderen Aufnahmen, und nicht einmal das Bild erkennt sie wieder."""
    free = max(0.0, G_dur - sum(b - a for a, b, _ in old)) / max(1.0, G_dur)
    miss = max(0.0, E_dur - sum(b - a for a, b, _ in old)) / max(1.0, E_dur)
    ff.dbg(f"[Takes] nicht zugeordnet: Referenz {miss:.2f}, anzupassende Fassung {free:.2f}")
    return miss > 0.15 and free > 0.15


def rebuild(job, ea, res, sound, sr, log, tmp, progress=lambda f, t="": None):
    """Schnittliste Satz für Satz neu bestimmen, wenn der Film dafür in Frage kommt. Rückgabe: True, wenn res["plan"] jetzt danach gilt."""
    old = [(p["start"], p["end"], p.get("d_fine", p["d"])) for p in res["plan"]]
    if job.adj_lang == "en" or res.get("vE") is None or res.get("vG") is None:
        return False
    other = doubled(old, res["E_dur"], res["G_dur"])
    if not other and not suspect(res.get("vE"), res.get("vG"), old):
        return False
    text = None
    if job.ref_lang != "en":
        text = lines(job, ea, log, tmp)
        if not text:
            log("Vielleicht sind es verschiedene Aufnahmen derselben Szenen. Satz für Satz zuordnen könnte helfen, dafür braucht die Referenz englische Untertitel.")
            return False
    log("Die Bilder der beiden Fassungen unterscheiden sich stark, vielleicht sind es verschiedene Aufnahmen derselben Szenen. Die Sätze werden deshalb zusätzlich einzeln nach ihrer Bedeutung zugeordnet. Das dauert bei langen Filmen eine Viertelstunde und länger, und es zählt nur, wenn es besser passt.")
    pE, pG = CT.voice(sound[0]), CT.voice(sound[1])
    if pE is None or pG is None:
        return False
    at = np.array([(a, d) for a, b, d in old] + [(b, d) for a, b, d in old])
    at = at[np.argsort(at[:, 0], kind="stable")]
    prior = lambda t: float(np.interp(t, at[:, 0], at[:, 1]))
    inside = lambda t: next((d for a, b, d in old if a <= t < b), None)
    progress(0.0, "Zeilen der Referenz werden gelesen")
    text = text or lines(job, ea, log, tmp)
    raw = listen(sound[1], sr, groups(pG), text, prior, job.adj_lang, "small", log, lambda f: progress(0.05 + 0.9 * f, "Jeder Satz wird gesucht"))
    votes = confirm(raw)
    before = covered(votes, old) if other else error(votes, inside)
    ff.dbg(f"[Takes] {len(text)} Zeilen, {len(raw)} Treffer, {len(votes)} bestätigt, bisher richtig: {before}")
    if before is None or len(votes) < 60:
        log("Zu wenige Sätze ließen sich zuordnen, es bleibt bei der bisherigen Zuordnung.")
        return False

    def cut(v):
        p = place(pE, pG, follow(v, prior), v)
        return p, pieces(p, old, pG, res["E_dur"])
    placed, new = cut(votes)
    if other:                                           # hier zählt auch, wie viel überhaupt eine Zuordnung bekommt
        halves = [covered(votes[1 - k::2], cut(votes[k::2])[1]) for k in (0, 1)]
        after, least = None if None in halves else sum(halves) / 2, 0.03
        more = (sum(b - a for a, b, _ in new) - sum(b - a for a, b, _ in old)) / res["E_dur"]
        ff.dbg(f"[Takes] mehr Film zugeordnet: {more:+.3f}")
        if more < 0.05:
            after = None
    else:
        after, least = honest(votes, lambda v: cut(v)[1]), 0.15
    ff.dbg(f"[Takes] nachher richtig: {after}, {len(new)} Stücke")
    if after is None or after < before + least:
        log("Satz für Satz ist hier nicht besser, es bleibt bei der bisherigen Zuordnung.")
        return False
    log(f"Satz für Satz gesetzt: {len(placed)} Sprechstücke. Zur Probe zurückgehaltene Sätze liegen damit zu {after * 100:.0f} % auf eine halbe Sekunde richtig, vorher waren es {before * 100:.0f} %.")
    res["plan"], res["takes"] = plan(new, res, votes), dict(before=before, after=after, n=len(votes))
    return True
