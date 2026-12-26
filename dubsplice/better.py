"""Nie schlechter: Wird ein Film neu berechnet und lag dort schon eine Fassung, entscheidet der Dub Doctor, welche bleibt.

Die bisherige Fassung wird vor dem Ausliefern beiseitegelegt statt überschrieben. Benotet werden beide mit demselben Stand des Programms. Ist die neue
spürbar schlechter, kommt die alte zurück. Der neue Schnittplan bleibt unter den früheren Schnittplänen und lässt sich von dort holen."""
import json
import os
import shutil

from . import doctor as DO, ff, plans as PN, projectfile as PF

ASIDE = ".vorher"
TOTAL, PART = 3, 8              # Punkte: so viel schlechter darf die Gesamtnote und eine der beiden wichtigen Teilnoten nicht werden
MAIN = ("Synchronität", "Vollständigkeit")


def worse(old, new):
    """Warum die neue Fassung schlechter ist, als Satz, sonst None. old, new: Ergebnisse des Dub Doctors"""
    a, b = ({p["name"]: p["points"] for p in x["parts"]} for x in (old, new))
    drop = [f"{n} {a[n]} → {b[n]}" for n in MAIN if a.get(n) is not None and b.get(n) is not None and a[n] - b[n] >= PART]
    if old["total"] - new["total"] >= TOTAL or drop and new["total"] <= old["total"]:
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
        for p in (film, self.base + "_Bericht.html", self.base + "_Hoerproben"):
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
                why = worse(old, new)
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
    return Guard(base, base + PF.END, raw)
