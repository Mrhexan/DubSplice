"""Nie schlechter: Wird ein Film neu berechnet und lag dort schon eine Fassung, entscheidet der Dub Doctor, welche bleibt.

Die bisherige Fassung wird vor dem Ausliefern beiseitegelegt statt überschrieben. Benotet werden beide mit demselben Stand des Programms. Ist die neue
spürbar schlechter, kommt die alte zurück. Der neue Schnittplan bleibt unter den früheren Schnittplänen und lässt sich von dort holen."""
import json
import os
import shutil

from . import doctor as DO, ff, plans as PN, projectfile as PF

ASIDE = ".vorher"
TOTAL, PART = 3, 8              # Punkte: so viel schlechter darf die Gesamtnote und eine der beiden wichtigen Teilnoten nicht werden
FEW = 10                        # so viele Punkte darf die Gesamtnote fallen, wenn dafür deutlich mehr synchronisiert ist
MAIN = ("Synchronität", "Vollständigkeit")


def _orig(raw):
    """Wie viele Sekunden eines Schnittplans laufen im Originalton? None, wenn es nicht zu lesen ist"""
    try:
        return sum(x["b"] - x["a"] for x in json.loads(raw)["segs"] if x["src"] == "en")
    except (ValueError, KeyError, TypeError):
        return None


def worse(old, new, orig=None):
    """Warum die neue Fassung schlechter ist, als Satz, sonst None. old, new: Ergebnisse des Dub Doctors, orig: Sekunden Originalton (bisher, neu)

    Läuft in der einen viel weniger in der Synchronsprache, sagen die Teilnoten wenig: Was Original ist, liegt immer richtig, und unter null Punkte
    fällt die Vollständigkeit nicht. Dann zählt zuerst, wie viel synchronisiert ist."""
    a, b = ({p["name"]: p["points"] for p in x["parts"]} for x in (old, new))
    diff = old["total"] - new["total"]
    if orig and None not in orig:
        was, now = orig
        if now < 0.8 * was - 30 and diff <= FEW:
            return None
        if now > 1.25 * was + 30 and diff >= 0:
            return f"{old['total']} Punkte gegen {new['total']}, und es bleiben {now:.0f} statt {was:.0f} s im Original"
    drop = [f"{n} {a[n]} → {b[n]}" for n in MAIN if a.get(n) is not None and b.get(n) is not None and a[n] - b[n] >= PART]
    if diff >= TOTAL or drop and diff >= 0:
        return f"{old['total']} Punkte gegen {new['total']}" + (f" ({', '.join(drop)})" if drop else "")
    return None


class Guard:
    """Bewacht die bisherige Fassung eines Films, der gerade neu berechnet wird"""

    def __init__(self, base, project, raw):
        self.base, self.project, self.raw, self.moved = base, project, raw, []

    def aside(self, film):
        """Film, Bericht und Hörproben beiseitelegen, kurz bevor die neuen ihren Platz brauchen"""
        if not os.path.isfile(film):
            return
        self.film = film
        for p in (film, PF.find(self.base, "_Bericht.html"), PF.find(self.base, "_Hoerproben")):
            if os.path.lexists(p):
                self._drop(p + ASIDE)
                try:
                    os.rename(p, p + ASIDE)
                except OSError as e:                # gerade geöffnet: dann ohne Vergleich weiter wie sonst
                    ff.dbg(f"[Nie schlechter] {e}")
                    return self.back()
                self.moved.append(p)

    @staticmethod
    def _drop(p):
        if os.path.isdir(p) and not os.path.islink(p):
            shutil.rmtree(p, ignore_errors=True)
        elif os.path.lexists(p):
            os.remove(p)

    def back(self):
        """Alles Beiseitegelegte kommt an seinen Platz zurück"""
        for p in self.moved:
            if os.path.lexists(p + ASIDE):
                self._drop(p)
                if p.startswith(self.base + "_"):           # lag noch neben dem Film: Was die neue Fassung im Unterordner anlegte, gilt nicht
                    self._drop(PF.place(self.base, p[len(self.base):]))
                os.rename(p + ASIDE, p)
        self.moved = []

    def release(self):
        """Die neue Fassung gilt"""
        for p in self.moved:
            self._drop(p + ASIDE)
        self.moved = []

    def leave(self):
        """Der Auftrag endet vorzeitig: Fehlt die neue Fassung, kommt die alte zurück"""
        if self.moved:
            self.release() if os.path.isfile(self.film) else self.back()

    def settle(self, new, progress=None, log=lambda m: None):
        """Beide vergleichen. new: Ergebnis des Dub Doctors zur neuen Fassung oder None. Rückgabe: Satz, wenn die bisherige bleibt, sonst None"""
        if not self.moved:
            return None
        why = None
        if new is not None:
            try:
                old = DO.check(self.film + ASIDE, progress=progress)
                try:
                    with open(self.project, "rb") as f:
                        plan = f.read()
                except OSError:
                    plan = b""
                why = worse(old, new, (_orig(self.raw), _orig(plan)))
                log(f"Verglichen mit der bisherigen Fassung: {old['total']} Punkte, die neue hat {new['total']}.")
            except ff.Cancelled:
                raise
            except Exception as e:      # noqa: BLE001 – ohne Vergleich gilt wie früher die neue
                ff.dbg(f"[Nie schlechter] nicht vergleichbar: {e}")
        if why is None:
            self.release()
            return None
        PN.keep(self.project)                       # der neue Schnittplan bleibt auffindbar
        self.back()
        with open(self.project + ".neu", "wb") as f:
            f.write(self.raw)
        os.replace(self.project + ".neu", self.project)
        text = f"Die bisherige Fassung ist besser und bleibt: {why}. Der neue Schnittplan liegt unter „Frühere Schnittpläne“."
        log(text)
        return text


def watch(job, stem):
    """Guard, wenn an diesem Ort schon eine Fassung aus denselben Quellen liegt, sonst None"""
    if not job.keep_better or not job.grade or not job.save_project or job.project_file or job.clip or job.release is not None or not job.mux_mkv or job.checksum or job.manifest:
        return None
    base = os.path.join(job.out_dir, stem)
    p = PF.beside(base)
    try:
        with open(p, "rb") as f:
            raw = f.read()
        old = json.loads(raw)["job"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    name = lambda x: os.path.basename(str(x or ""))
    if any(name(old.get(k)) != name(getattr(job, k)) for k in ("en_path", "de_path")) or any(int(old.get(k) or 0) != getattr(job, k) for k in ("en_track", "de_track")):
        return None                                 # andere Quellen oder Spuren: ein anderer Film, nicht eine bessere Fassung
    return Guard(base, PF.place(base, PF.END), raw)
