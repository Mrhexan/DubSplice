"""Gesamtablauf eines Auftrags: Analyse -> Feinabgleich -> Zusammenbau -> Ausgabe."""
import json
import os
import re
import shutil
import subprocess
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, asdict
from fractions import Fraction

import numpy as np

from . import analysis as A
from . import ff, output as O, report, speech as SP, translate as TR, video as VID, checks as CK
from . import control as CT
from . import diagnose as DG
from . import dynamics as DY
from . import filecheck as FC
from . import learn as LR
from . import library as LI
from . import losses as LS
from . import match as MA
from . import picture as PIC
from . import quality as QL
from . import release as RL
from . import restore as RS
from . import scenes as SC
from . import subsync as SS
from . import transitions as TN
from . import techinfo as TI
from .loudness import Meter, integrated_loudness, track_loudness


@dataclass
class Job:
    en_path: str
    en_track: int
    de_path: str
    de_track: int
    out_dir: str
    fmt: str = O.SAME_AS_GERMAN
    bitrate: str = ""            # "" = automatisch
    channels: str = "auto"       # auto | stereo | 5.1 | 7.1 | mono
    sample_rate: int = 0         # 0 = automatisch (48 kHz bzw. wie Quelle)
    loudness: bool = True
    match_sound: bool = True     # eingefügte Stücke in Klangfarbe und Rauschen an die Umgebung angleichen
    extra_gain_db: float = 0.0
    shift_ms: float = 0.0        # Ton der anzupassenden Fassung insgesamt verschieben (+ = später), höchstens ±2 s
    release: dict = None         # Angaben für NFO und Spurdaten nach release.py, None = nicht schreiben
    boost: str = ""              # Lautstärke der neuen Spur: "" = nein | "max" (bis kurz vor Übersteuern) | Zahl in dB |
    #                              "ref" (so laut wie die Referenz) | "lufs-23" (Zielwert nach EBU R128)
    tempo_auto: bool = True
    allow_reorder: bool = True   # umgestellte Szenen erkennen (Suche im ganzen Film)
    video_match: bool = True     # Bildabgleich zusätzlich nutzen (wenn beide Dateien ein Video haben)
    tv_recording: bool = True    # anzupassende Fassung ist eine TV-Aufnahme (Empfangsfehler möglich)
    sensitivity: str = "normal"  # normal | tolerant (alte Filme, schwankende Geschwindigkeit, andere Abmischung)
    video_hw: bool = True        # Grafikkarte beim Dekodieren der Videos nutzen
    detect_errors: bool = True   # Empfangsfehler in der anzupassenden Spur suchen
    err_mode: str = "keep"       # keep (übernehmen) | bridge (Referenz einsetzen) | smooth (glätten)
    ts_gapfill: bool = True      # MPEG-TS: Lücken laut Zeitstempel auffüllen
    keep_pitch: bool = False
    mux_mkv: bool = True
    container: str = "mkv"       # mkv | mp4 (ohne Neukodieren umgepackt; MP4 nimmt nicht alles auf)
    film_folder: bool = False    # im Zielordner einen eigenen Ordner „Titel (Jahr)“ anlegen
    trim: bool = False           # fremden Anfang und Schluss der Referenz (Trailer, Hinweise) abschneiden
    checksum: bool = False       # SHA-256-Prüfsumme neben die fertige Datei schreiben
    video_path: str = ""         # "" = englische Quelle
    keep_orig: bool = True
    tracks: tuple = ()           # Track Manager: gewünschte Spuren in Reihenfolge (siehe output.plan_tracks), leer = keep_orig
    keep_langs: str = ""         # nur Original-Spuren in diesen Sprachen übernehmen, z. B. "de,en" ("" = alle)
    gentle: bool = False         # andere Programme vorlassen: niedrige Priorität, halbe Kerne
    default_audio: int = 0       # 0 = neue Spur, n = n-te Original-Tonspur
    out_name: str = ""           # "" = <englischer Name>.DE-angepasst
    track_title: str = ""         # "" = "<Sprache> (angepasst)"
    track_names: str = ""         # Tonspuren nach Sprache benennen: "" = nein | german („Englisch“) | native („English“)
    mkv_title: str = ""           # Titel in der MKV ("" = unverändert)
    mkv_ids: tuple = ()           # ((Schlüssel, Wert), …) z. B. (("IMDB", "tt0383126"), ("TMDB", "tv/1428"))
    ref_lang: str = "en"          # Sprache der Referenz-Fassung (bestimmt Länge und Bild)
    adj_lang: str = "de"          # Sprache der anzupassenden Fassung
    subs_mode: str = "none"      # none | track | file | auto
    subs_track: int = 0
    subs_file: str = ""
    subs_langs: tuple = ()        # Sprachen für automatisch erstellte Untertitel ("" = Zielsprache)
    deepl_key: str = ""
    speech_cuts: bool = True     # Übergänge in Sprechpausen legen
    speech_ext_s: float = 3.0    # max. Verlängerung der englischen Stellen je Seite
    whisper_model: str = "small"
    whisper_device: str = "auto"  # auto | cuda | cpu | vulkan
    restore: str = ""             # alten Ton auffrischen: "" = nein | light | strong
    declip: bool = False          # übersteuerte Spitzen der anzupassenden Fassung rekonstruieren
    dynamics: str = ""            # Lautstärke im Verlauf: "" = nein | speech (leise Dialoge anheben) | night (dazu laute Stellen zurücknehmen)
    dialog_check: bool = True     # Dialoge und eingefügte Stellen zum Schluss einzeln nachprüfen
    de2_path: str = ""            # zweite anzupassende Fassung: füllt Stellen, die in der ersten fehlen
    de2_track: int = 0
    de_more: tuple = ()           # weitere Fassungen: ((Pfad, Spur), …), füllen der Reihe nach, was dann noch fehlt
    de2_better: bool = False      # auch Stellen ersetzen, an denen die zweite Fassung deutlich besser klingt
    extra_tracks: tuple = ()      # weitere Spuren der anzupassenden Datei (rel. Index), gleiche Schnittliste
    adj_subs_mode: str = "none"   # Untertitel der anzupassenden Fassung mit anpassen: none | track | file
    adj_subs_track: int = 0
    adj_subs_file: str = ""
    review: bool = True           # vor dem Schreiben prüfen (nur mit Fenster)
    project_file: str = ""        # gespeicherte Analyse laden statt neu zu analysieren
    save_project: bool = True     # Analyse als <Name>.dubsync.json speichern
    debug: bool = False           # Debug-Protokoll zusätzlich als Datei speichern
    chapters: bool = True
    previews: bool = True
    xfade_ms: float = 20.0
    maxshift_min: float = 15.0
    clip: tuple = ()              # nur einen Testclip rechnen: (Beginn in s oder -1, Länge in s), siehe clip.py

    def label(self):
        name = safe_name(self.out_name) or default_name(self.en_path, self.adj_lang, self.de_path)
        return f"{os.path.basename(self.en_path)}  ⇐  {os.path.basename(self.de_path)}   →  {name}"


def default_name(en_path, adj_lang="de", de_path=""):
    """Titel aus der anzupassenden (z. B. deutschen) Datei, Kennzeichen aus der Referenz – siehe
    namesearch.default_base. Ohne brauchbaren Namen der anzupassenden Datei: Name der Referenz."""
    try:
        from .namesearch import default_base
        base = default_base(en_path, de_path) or os.path.splitext(os.path.basename(en_path))[0]
    except Exception:
        base = os.path.splitext(os.path.basename(en_path))[0]
    return base + f".{adj_lang.upper()}-angepasst"


TS_FIX = "aresample=async=1:min_hard_comp=0.005"   # Lücken laut Zeitstempel mit Stille füllen


def en_pre(job):
    return [TS_FIX] if getattr(job, "_en_ts", False) else []


def de_pre(job, r, da):
    return ([TS_FIX] if getattr(job, "_de_ts", False) else []) + A.tempo_filters(r, da["sample_rate"],
                                                                                   job.keep_pitch)


def RN(job):
    return TR.lang_name(job.ref_lang)


def AN(job):
    return TR.lang_name(job.adj_lang)


def name_by_lang(job, code):
    """Spurname nur aus der Sprache, z. B. „Englisch“ bzw. „English“."""
    return TR.NATIVE.get(code) if job.track_names == "native" else TR.lang_name(code)


def track_title(job):
    if job.track_title.strip():
        return job.track_title.strip()
    if job.track_names and job.adj_lang != job.ref_lang:      # gleiche Sprache: sonst hießen beide Spuren gleich
        return name_by_lang(job, job.adj_lang)
    return f"{AN(job)} (angepasst)"


TECH_NAME = re.compile(r"(?i)[\s\d.,/()\-+@]*((stereo|mono|surround|dolby|digital|plus|truehd|atmos|dts|hd|ma|e?-?ac-?3|"
                       r"aac|mp[23]|flac|opus|l?pcm|ch|khz|kbps|kbit)[\s\d.,/()\-+@]*)*")


def orig_names(job, audio):
    """Sprache und Name der Original-Tonspuren: {rel: (Sprachkürzel, Name)}, None = unverändert lassen.
    Die Referenz-Spur bekommt die eingestellte Sprache. Andere Spuren behalten vorhandene Namen (z. B.
    „Kommentar“) und werden nur benannt, wenn sie keinen oder nur einen technischen haben („Stereo“, „AC3 5.1“) und
    ihre Sprache bekannt ist."""
    out = {}
    if not job.track_names:
        return out
    for a in audio:
        if not job.video_path and a["rel"] == job.en_track:
            out[a["rel"]] = (TR.iso3(job.ref_lang), name_by_lang(job, job.ref_lang))
        elif TECH_NAME.fullmatch(a["title"]):
            code = TR.lang_from_tag(a["lang"])
            if code:
                out[a["rel"]] = (None, name_by_lang(job, code))
    return out


def safe_name(name):
    """Dateiname ohne Endung und ohne unter Windows verbotene Zeichen."""
    name = (name or "").strip()
    for ext in (".mkv", ".flac", ".ac3", ".eac3", ".dts", ".m4a", ".opus", ".mp3", ".wav"):
        if name.lower().endswith(ext):
            name = name[: -len(ext)]
    name = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in name)
    return name.strip(" .")


STEP_NAMES = {
    "probe": "Dateien prüfen",
    "en": "Englische Spur einlesen",
    "de": "Deutsche Spur einlesen (Tempo prüfen)",
    "vid": "Bild-Fingerabdrücke erstellen",
    "offs": "Fehlende Szenen suchen",
    "fine": "Feinabgleich auf die Millisekunde",
    "errs": "Versatzsprünge und Empfangsfehler prüfen",
    "check": "Prüfrunde (Ton und Bild gegenprüfen)",
    "verify": "Fertige Datei kontrollieren",
    "speech": "Sprechpausen an den Übergängen erkennen",
    "subs": "Untertitel erstellen",
    "second": "Zweite Fassung einlesen und zuordnen",
    "build": "Neue Tonspur zusammensetzen und kodieren",
    "mux": "MKV erstellen",
    "review": "Kontrolle vor dem Schreiben",
}
STEP_WEIGHTS = {"check": 6, "verify": 6, "vid": 14, "review": 3, "probe": 1, "en": 8, "de": 10, "offs": 10, "fine": 8, "errs": 5, "speech": 8, "subs": 12,
                "second": 90, "build": 38, "mux": 5}


class Tracker:
    """Fortschritt: aktueller Schritt + gesamt, jeweils mit Restzeit."""

    def __init__(self, cb, keys, names=None):
        self.cb, self.keys = cb, list(keys)
        self.names = dict(STEP_NAMES, **(names or {}))
        self.total_w = sum(STEP_WEIGHTS[k] for k in self.keys)
        self.t0 = time.time()
        self.key = None
        self.ts = self.t0
        self.detail = ""
        self.last = 0.0

    def begin(self, key, detail=""):
        if key not in self.keys:
            self.keys.append(key)
            self.total_w += STEP_WEIGHTS[key]
        now = time.time()
        if self.key:
            ff.dbg(f"[Schritt] „{self.names[self.key]}“ fertig nach {now - self.ts:.1f} s")
        ff.dbg(f"[Schritt] ▶ {self.names[key]}" + (f" – {detail}" if detail else ""))
        self.key, self.ts, self.detail = key, now, detail
        self.update(0.0, detail)

    def update(self, f, detail=None):
        if detail:
            self.detail = detail
        f = max(0.0, min(1.0, f))
        i = self.keys.index(self.key)
        done = sum(STEP_WEIGHTS[k] for k in self.keys[:i])
        overall = (done + STEP_WEIGHTS[self.key] * f) / self.total_w
        overall = max(overall, self.last) if i >= 0 else overall
        self.last = overall
        now = time.time()
        es, et = now - self.ts, now - self.t0
        eta_s = es * (1 - f) / f if f > 0.03 and es > 2 else None
        eta_t = et * (1 - overall) / overall if overall > 0.03 and et > 5 else None
        self.cb(dict(overall=overall, step_no=i + 1, n_steps=len(self.keys), step=self.names[self.key],
                     step_frac=f, detail=self.detail, eta_step=eta_s, eta_total=eta_t))

    def part(self, a, b, detail=None):
        """Funktion f -> update(a + (b-a) f) für Unterschritte."""
        return lambda f, *x: self.update(a + (b - a) * max(0.0, min(1.0, f)), detail)


# ---------------------------------------------------------------------------
# Analyse
# ---------------------------------------------------------------------------
def _fps_ratio(en_info, de_info):
    """Verhältnis der Bildraten (anzupassend / Referenz) als Hinweis für die Tempo-Erkennung, sonst None."""
    try:
        fe = Fraction(en_info["video"][0]["fps"])
        fg = Fraction(de_info["video"][0]["fps"])
        ntsc = {Fraction(30000, 1001): Fraction(24000, 1001), Fraction(60000, 1001): Fraction(24000, 1001)}
        fe, fg = ntsc.get(fe, fe), ntsc.get(fg, fg)      # NTSC-Video ist meist umgerechneter Kinofilm (23,976)
        if fe > 0 and fg > 0 and fe != fg:
            return fg / fe
    except Exception:       # noqa: BLE001 – kein Video oder unbekannte Bildrate
        pass
    return None


def _analyze(job, ea, da, log, T, forced_ratio=None):
    T.begin("en", "Ton wird dekodiert und analysiert")
    tmp = getattr(job, "_tmp", None)
    xe = ff.read_all_mono(job.en_path, ea["rel"], A.AN_SR, pre_filters=en_pre(job), expected_dur=ea["duration"],
                          progress=T.part(0, 0.9), copy_to=os.path.join(tmp, "ton_referenz.mka") if tmp else None)
    E_dur = len(xe) / A.AN_SR
    envE = _envelope(xe)
    FE = A.features(xe)
    del xe
    FE16 = FE.astype(np.float16)
    CE, FEf = A.coarse_feat(FE), A.fine_feat(FE)
    del FE

    feats = {}

    def load_de(r, P2):
        flt = de_pre(job, r, da)
        xg = ff.read_all_mono(job.de_path, da["rel"], A.AN_SR, pre_filters=flt,
                              expected_dur=(da["duration"] or ea["duration"]) * float(r), progress=P2,
                              copy_to=os.path.join(tmp, "ton_anzupassen.mka") if tmp else None)
        G_dur = len(xg) / A.AN_SR
        feats["envG"] = _envelope(xg)
        FG = A.features(xg)
        del xg
        feats["FG16"] = FG.astype(np.float16)
        return A.coarse_feat(FG), A.fine_feat(FG), G_dur

    r = Fraction(forced_ratio) if forced_ratio else Fraction(1)
    tname = "manuell verfeinert" if forced_ratio else "keine"
    T.begin("de", "Ton wird dekodiert und analysiert")
    CG, FGf, G_dur = load_de(r, T.part(0, 0.5))
    maxshift = int(max(job.maxshift_min * 60, abs(E_dur - G_dur) + 120) * A.FPS)
    if forced_ratio is None and job.tempo_auto:
        T.update(0.5, "Tempo (PAL) wird geprüft")
        r, tname = A.detect_tempo(CE, CG, maxshift, log, hint=getattr(job, "_fps_hint", None))
        if r != 1:
            CG, FGf, G_dur = load_de(r, T.part(0.55, 1, "Spur wird mit Tempokorrektur neu gelesen"))
            maxshift = int(max(job.maxshift_min * 60, abs(E_dur - G_dur) + 120) * A.FPS)
    if forced_ratio is None and not getattr(job, "_pair_ok", False):
        hit, n_ = A.pair_score(CE, CG, maxshift)
        verdict = A.pair_verdict(hit, n_)
        ff.dbg(f"[Gleicher Film?] {hit} von {n_} Stellen bestätigt: {verdict}")
        if verdict == "different":
            msg = (f"Diese beiden Dateien scheinen nicht derselbe Film zu sein: Von {n_} geprüften Stellen passt "
                   f"{'keine' if not hit else 'nur eine'} zusammen.")
            log("Achtung: " + msg)
            ask = getattr(job, "_ask", None)
            if ask is not None and not ask(msg + "\n\nTrotzdem weitermachen? Die ganze Analyse dauert mehrere Minuten."):
                raise ff.Cancelled()
        elif verdict == "same":
            log("Schnelltest: Beide Dateien enthalten denselben Film.")
        job._pair_ok = True
    vE = vG = None
    CEu, CGu = CE, CG
    if getattr(job, "_vid_ok", False):
        try:
            if getattr(job, "_vfp", None) is None:
                T.begin("vid", "Beide Videos werden gelesen")
                import threading
                got, pr = {}, [0.0, 0.0]
                Pv = T.part(0, 1, "Beide Videos werden gelesen")

                def rd(i, path, info):
                    def pg(x):
                        pr[i] = x
                        Pv(min(pr))
                    try:
                        got[i] = VID.fingerprints(path, info, pg, job.video_hw)
                    except BaseException as e_:
                        got[i] = e_
                ths = [threading.Thread(target=rd, args=(0, job._vref_path, job._vref_info), daemon=True),
                       threading.Thread(target=rd, args=(1, job.de_path, job._de_info), daemon=True)]
                for th in ths:
                    th.start()
                for th in ths:
                    th.join()
                for i in (0, 1):
                    if isinstance(got[i], BaseException):
                        raise got[i]
                fpE, fpG = got[0], got[1]
                job._vfp = (fpE, fpG)
            fpE, fpG = job._vfp

            def build_video(r_):
                vE_ = VID.VideoTrack(fpE, job._ea_off, 1)
                vG_ = VID.VideoTrack(fpG, job._da_off, r_)
                CEu_ = np.vstack([CE, A.norm_rows(vE_.coarse(CE.shape[1], A.FPS, A.FRAME_T0))])
                CGu_ = np.vstack([CG, A.norm_rows(vG_.coarse(CG.shape[1], A.FPS, A.FRAME_T0))])
                return vE_, vG_, CEu_, CGu_
            vE, vG, CEu, CGu = build_video(r)
            log(f"Bildabgleich aktiv: {len(vE.cuts)} / {len(vG.cuts)} Kameraschnitte erkannt.")
        except ff.Cancelled:
            raise
        except Exception as e:
            log(f"Hinweis: Bildabgleich nicht möglich ({e}) – es wird nur der Ton verglichen.")
            vE = vG = None
            CEu, CGu = CE, CG
    T.begin("offs", "Versatzkurve wird berechnet")
    chunks = A.coarse_offsets(CEu, CGu, maxshift, T.part(0, 0.75), job.allow_reorder)
    if vE is not None:
        # Plausibel? Passen die Bilder an den gefundenen Stellen zusammen? Sonst nur Ton verwenden
        # (z. B. völlig anderer Bildausschnitt, anderes Video in der Datei).
        tt, dd = [], []
        for e, d, c in chunks:
            if d is not None and c > 0.5:
                t0 = e / A.FPS + 5.0
                tt.append(t0)
                dd.append(d / A.FPS)
        med = None
        if len(tt) >= 5:
            sv = vE.sim(vG, np.array(tt), np.array(tt) + np.array(dd))
            sv = sv[np.isfinite(sv)]
            med = float(np.median(sv)) if len(sv) >= 5 else None
        ff.dbg(f"[Bild] Übereinstimmung an den Ton-Treffern: {med}")
        if med is not None and med < 0.3:
            log("Hinweis: Die Bilder der beiden Dateien passen kaum zusammen (anderer Bildausschnitt?) – "
                "Bildabgleich wird nicht verwendet.")
            vE = vG = None
            CEu, CGu = CE, CG
            chunks = A.coarse_offsets(CE, CG, maxshift, T.part(0.5, 0.75), job.allow_reorder)
    if job.tempo_auto:
        drift, npairs = A.estimate_drift(chunks)
        ff.dbg(f"[Tempo] Drift aus Versatzkurve: {drift * 1e6:+.1f} ppm ({npairs} Paare)")
        # Die Kurve hat ein Raster von 10 ms: Bei kurzen Clips täuscht das eine Drift vor. Kleineres misst der Feinabgleich genauer
        if abs(drift) > max(5e-5, 0.03 / E_dur):
            r = Fraction(float(r) / (1 + drift)).limit_denominator(20000)
            tname = f"{tname}, nachjustiert"
            log(f"Tempo nachjustiert: Faktor {float(r):.6f} (Drift {drift * 1e6:+.0f} ppm)")
            CG, FGf, G_dur = load_de(r, T.part(0.75, 0.85, "Tempo nachjustiert – neu lesen"))
            CEu, CGu = CE, CG
            if vE is not None:
                vE, vG, CEu, CGu = build_video(r)
            chunks = A.coarse_offsets(CEu, CGu, maxshift, T.part(0.85, 0.97, "Versatzkurve wird neu berechnet"),
                                      job.allow_reorder)
    runs = A.build_runs(chunks, job.allow_reorder)
    if runs and vE is not None:
        runs = _unify_runs(runs, FEf, FGf, vE, vG, log)
        if len(runs) == 1:
            log("Bild: keine Schnittunterschiede gefunden – die Spur wird nur im Tempo angepasst und verschoben; "
                "kleine Ton-Aussetzer der Datei werden ohne Referenz-Ton überbrückt.")
    if not runs:
        raise RuntimeError("Keine Übereinstimmung zwischen den Spuren gefunden. Sind es wirklich "
                           "zwei Fassungen desselben Films?")
    T.update(0.98, "Schnittstellen werden bestimmt")
    good = sum(1 for c in chunks if c[1] is not None and c[2] >= A.THR)
    log(f"{good} von {len(chunks)} Abschnitten zugeordnet, {len(runs)} zusammenhängende Bereiche.")

    def _vsim(x0, x1, d):
        tE = np.arange(x0, x1) / A.FPS + A.FRAME_T0
        return vE.sim(vG, tE, tE + d / A.FPS)
    vsim = _vsim if vE is not None else None
    plan = []
    for R in runs:
        plan.append(dict(start=None, end=None, d=R.d / A.FPS, chunks=R.chunks, cut_in=None,
                         cut_out=None, pure_in=False, kind_in=None, reorder=getattr(R, "reorder", False)))
        if getattr(R, "unified", False):     # Versatz aus Bild+Ton-Abgleich: Feinmessung breiter suchen lassen,
            plan[-1]["m"], plan[-1]["tol"] = 0.26, 0.24     # damit Sprünge bis 0,2 s im Bereich gefunden werden
    plan[0]["start"] = max(0.0, -plan[0]["d"])
    plan[-1]["end"] = min(E_dur, G_dur - plan[-1]["d"])
    # Filmanfang und -ende: wo passt die anzupassende Spur wirklich? (Studio-Logo, Abspann)
    # Nichts automatisch ändern – die Prüfrunde macht daraus einen Prüfpunkt.
    edge = {}
    h = A.edge_trim(FEf, FGf, runs[0], True, vsim=vsim) / A.FPS + A.FRAME_T0 - 0.5 / A.FPS
    if h > plan[0]["start"] + 0.5:
        ff.dbg(f"[Rand] Anfang: anzupassende Spur passt erst ab {h:.2f} s")
        edge["head"] = float(h)
    e = A.edge_trim(FEf, FGf, runs[-1], False, vsim=vsim) / A.FPS + A.FRAME_T0 - 0.5 / A.FPS
    if e < plan[-1]["end"] - 0.5:
        ff.dbg(f"[Rand] Ende: anzupassende Spur passt nur bis {e:.2f} s")
        edge["tail"] = float(e)
    for k in range(len(runs) - 1):
        RA, RB = runs[k], runs[k + 1]
        L0 = max(0, RA.d - RB.d)
        gap = RB.e0 - RA.e1
        # Sprung zurück, der nicht durch eine Lücke in der Referenz erklärbar ist = umgestellte Szene
        jump = L0 > gap + 2 * A.CHUNK
        if jump:
            L0 = 0
        c1, c2, conf = A.find_cut(FEf, FGf, RA, RB, L0=L0, vsim=vsim)
        pure = abs((c2 - c1) - L0) <= 50   # reine Einfügung bzw. reine Entfernung / Sprung
        kind = "jump" if jump else ("insert" if L0 > 0 else "remove") if pure else "replace"
        ff.dbg(f"[Schnitt] Bereich {k}→{k + 1}: Art {kind}, Versatz {RA.d / A.FPS:+.2f} → {RB.d / A.FPS:+.2f} s")
        plan[k + 1]["kind_in"] = kind
        if pure:
            c2 = c1 + L0
        plan[k]["end"] = c1 / A.FPS + A.FRAME_T0 - 0.5 / A.FPS
        plan[k + 1]["start"] = c2 / A.FPS + A.FRAME_T0 - 0.5 / A.FPS
        plan[k]["cut_out"] = plan[k + 1]["cut_in"] = conf
        plan[k + 1]["pure_in"] = pure
    for p in plan:
        p["start"] = max(p["start"], -p["d"], 0.0)
        p["end"] = min(p["end"], G_dur - p["d"], E_dur)
        p["ncc"] = float(np.mean([c[2] for c in p["chunks"]]))
    plan = [p for p in plan if p["end"] - p["start"] > 0.05]
    for i, p in enumerate(plan):
        p["pid"] = i            # feste Kennung (bleibt beim Aufteilen erhalten)
        p["bid_out"] = i        # Kennung der Grenze nach diesem Bereich
    valid = sum(1 for c in chunks if c[1] is not None or c[2] > 0) or 1
    return dict(plan=plan, ratio=r, tempo_name=tname, E_dur=E_dur, G_dur=G_dur, chunks=chunks,
                match_frac=good / valid, vE=vE, vG=vG, envE=envE, envG=feats.get("envG"), edge=edge,
                FE16=FE16, FG16=feats.get("FG16"))


UNIFY_MAX = 0.6     # s: nur so kleine Versatzunterschiede zwischen Nachbarbereichen werden geprüft
UNIFY_CAND = 30     # Suchrand in Frames (±0,3 s) für den Ton-/Bild-Versatz eines Bereichs


def check_pair(en_path, en_track, de_path, de_track, progress=None, maxshift_min=15.0):
    """Schnelltest vor dem Auftrag, etwa 20 s: Sind das zwei Fassungen desselben Films?
    Rückgabe: dict(verdict="same"|"different"|"unsure", hit, n, text, tempo)."""
    P = progress or (lambda f, t="": None)
    a, b = ff.probe(en_path), ff.probe(de_path)
    P(0.02, "Beide Tonspuren werden gelesen")
    done = [0.0, 0.0]

    def rd(i, path, rel, dur):
        def pg(f):
            done[i] = f
            P(0.02 + 0.68 * min(done), "Beide Tonspuren werden gelesen")
        return A.coarse_feat(A.features(ff.read_all_mono(path, rel, A.AN_SR, expected_dur=dur, progress=pg)))
    with ThreadPoolExecutor(2) as ex:
        fs = [ex.submit(rd, i, p, r, x["audio"][r]["duration"]) for i, (p, r, x) in enumerate(((en_path, en_track, a), (de_path, de_track, b)))]
        CE, CG = fs[0].result(), fs[1].result()
    hint = _fps_ratio(a, b)
    pal = float(A.TEMPO_CANDIDATES[1][0])
    cands = sorted((1.0, pal, 1 / pal), key=lambda r: abs(r - float(hint)) if hint else abs(r - 1))
    best = (0, 0, 1.0)
    for k, r in enumerate(cands):
        P(0.7 + 0.1 * k, "Stellen werden verglichen")
        G = CG if r == 1 else A._resample_feat(CG, r)
        ms = int(max(maxshift_min * 60, abs(CE.shape[1] - G.shape[1]) / A.FPS + 120) * A.FPS)
        hit, n = A.pair_score(CE, G, ms)
        if hit > best[0] or not best[1]:
            best = (hit, n, r)
        if n and hit / n >= 0.15:
            break
    hit, n, r = best
    v = A.pair_verdict(hit, n)
    text = {"same": "Das ist derselbe Film.", "different": "Das scheinen zwei verschiedene Filme zu sein.",
            "unsure": "Das lässt sich im Schnelltest nicht sicher sagen."}[v] + f" {hit} von {n} geprüften Stellen passen zusammen."
    if v == "same" and r != 1:
        text += " Die Fassungen laufen verschieden schnell (PAL), das gleicht DubSync aus."
    # Schon wenige bestätigte Stellen genügen: Mit 18 % gelang ein ganzer Film auf 40 ms genau
    sound = 100 * (1 - np.exp(-(hit / n) / 0.15)) if n else 0.0
    da_, db_ = a["audio"][en_track]["duration"] or a["duration"], (b["audio"][de_track]["duration"] or b["duration"]) * r
    length = 100 * max(0.0, 1 - abs(da_ - db_) / max(da_, db_, 1.0) / 0.4)
    fit = dict(ton=int(round(sound)), länge=int(round(length)), gesamt=int(round((0.75 * sound + 0.25 * length) if v != "different" else 0.3 * sound)))
    if v != "different":
        text += f" Passung {fit['gesamt']} % (Ton {fit['ton']} %, Länge {fit['länge']} %)."
    P(1.0, "Fertig")
    return dict(verdict=v, hit=hit, n=n, text=text, tempo=round(r, 6), fit=fit)


def _run_curves(R, FEf, FGf, vE, vG, cand):
    """Ton- und Bild-Übereinstimmung eines Bereichs für jeden Kandidaten-Versatz (Frames)."""
    x0, x1 = R.e0, min(R.e1, FEf.shape[1])
    W = 200
    nwin = int(max(1, min(40, (x1 - x0) // 250)))
    starts = np.linspace(x0, max(x0, x1 - W), nwin).astype(int)
    aud = np.array([float(np.mean([A._sim(FEf, FGf, st, st + W, int(d)).mean() for st in starts]))
                    for d in cand])
    vid = None
    if vE is not None:
        tE = np.concatenate([np.arange(st, st + W, 4) for st in starts]) / A.FPS + A.FRAME_T0
        vid = []
        for d in cand:
            v = vE.sim(vG, tE, tE + d / A.FPS)
            v = v[np.isfinite(v)]
            vid.append(float(v.mean()) if len(v) > 10 else np.nan)
        vid = np.array(vid)
        if not np.isfinite(vid).any():
            vid = None
    return aud, vid


def _unify_runs(runs, FEf, FGf, vE, vG, log):
    """Schein-Sprünge entfernen: Ton und Bild können um einen festen Betrag gegeneinander versetzt sein
    (z. B. AVI-Aufnahmen: Ton liegt in der Datei 0,1 s hinter dem Bild). Die gemeinsame Grobsuche nimmt dann
    abschnittsweise mal den Bild-, mal den Ton-Wert – daraus würden lauter kleine „Schnitte“.

    - Für jeden Bereich wird der Versatz getrennt per Ton und per Bild bestimmt.
    - Der Ton-Bild-Versatz der anzupassenden Datei = Median (Ton − Bild) über die eindeutigen Bereiche.
    - Wo der Ton nicht eindeutig ist (z. B. nur Sprecher, andere Stimmen), gilt Bild + Ton-Bild-Versatz.
    - Ein Schnitt bleibt nur, wenn auch das Bild ihn zeigt. Sonst werden die Bereiche zusammengelegt;
      ein kleiner Ton-Sprung bis 0,2 s (Aussetzer in der Datei) wird in der Feinstufe als Versatzsprung
      gefunden und wie jeder andere behandelt.
    Rückgabe: die zusammengelegten Bereiche."""
    if len(runs) < 2 or vE is None:
        return runs
    info = []
    for R in runs:
        cand = np.arange(R.d - UNIFY_CAND, R.d + UNIFY_CAND + 1, 1)
        aud, vid = _run_curves(R, FEf, FGf, vE, vG, cand)
        ia = int(np.argmax(aud))
        a_clear = aud[ia] >= 0.12 and aud[ia] - float(np.median(aud)) >= 0.05
        iv = int(np.nanargmax(vid)) if vid is not None else None
        info.append(dict(cand=cand, aud=aud, vid=vid, d_aud=int(cand[ia]), a_clear=a_clear,
                         d_vid=int(cand[iv]) if iv is not None else None,
                         v_peak=float(vid[iv]) if iv is not None else None))
    diffs = [x["d_aud"] - x["d_vid"] for x in info if x["a_clear"] and x["d_vid"] is not None]
    av = int(np.median(diffs)) if len(diffs) >= 2 else (diffs[0] if diffs else 0)

    def vid_at(x, d):
        if x["vid"] is None:
            return None
        j = int(np.clip(d - x["cand"][0], 0, len(x["cand"]) - 1))
        return float(x["vid"][j])

    def same_picture(i, j):
        """Zeigt das Bild KEINEN Schnitt zwischen Bereich i und j? Jede Seite muss den Bild-Versatz der
        anderen fast genauso gut finden wie den eigenen."""
        a, b = info[i], info[j]
        if a["d_vid"] is None or b["d_vid"] is None:
            return False
        va, vb = vid_at(a, b["d_vid"]), vid_at(b, a["d_vid"])
        return (va is not None and vb is not None and a["v_peak"] - va <= 0.012 and b["v_peak"] - vb <= 0.012
                and abs(a["d_vid"] - b["d_vid"]) <= 6)

    for R, x in zip(runs, info):
        tgt = x["d_aud"] if x["a_clear"] else (x["d_vid"] + av if x["d_vid"] is not None else R.d)
        x["tgt"] = int(tgt)
        ff.dbg(f"[Abgleich] EN {R.e0 / A.FPS:7.1f}–{R.e1 / A.FPS:7.1f} s: grob {R.d / A.FPS:+.3f} s, "
               f"Ton {x['d_aud'] / A.FPS:+.3f} s ({'eindeutig' if x['a_clear'] else 'unklar'}, "
               f"Gipfel {float(np.max(x['aud'])):.2f}), Bild "
               f"{(x['d_vid'] / A.FPS) if x['d_vid'] is not None else float('nan'):+.3f} s "
               f"→ {tgt / A.FPS:+.3f} s")
    out = []
    n_phantom = 0
    for i, R in enumerate(runs):
        x = info[i]
        if out:
            P, px = out[-1]
            cont = (not getattr(R, "reorder", False) and not getattr(P, "reorder", False)
                    and abs(x["tgt"] - px["tgt"]) <= UNIFY_MAX * A.FPS and abs(R.d - P.d) <= UNIFY_MAX * A.FPS
                    and same_picture(px["idx"], i))
            if cont and abs(x["tgt"] - px["tgt"]) <= SOFT_MAX * A.FPS:
                # gleicher Versatz oder kleiner Ton-Sprung (bis 0,2 s) ohne Bild-Schnitt: ein Bereich. Den Sprung
                # findet die Feinstufe als Versatzsprung; er wird dann wie jeder andere behandelt (keine TV-Aufnahme:
                # mit der deutschen Spur überbrückt; TV-Aufnahme: nach der gewählten Fehler-Behandlung).
                P.chunks.extend(R.chunks)
                P.unified = True
                n_phantom += 1
                continue
        if R._d is None and x["tgt"] != R.d:
            R.unified = True
        R._d = x["tgt"]
        out.append((R, dict(x, idx=i)))
    runs2 = [R for R, _ in out]
    vG.shift(av / A.FPS)            # ab hier gilt überall: Versatz des Tons = Versatz des Bildes
    if n_phantom or av:
        log(f"Bild und Ton abgeglichen: Ton der anzupassenden Datei liegt {av * 1000 / A.FPS:+.0f} ms gegen "
            f"das eigene Bild" + (f"; {n_phantom} Schein-Sprung/-Sprünge ohne Bild-Schnitt entfernt"
                                  if n_phantom else "") + ".")
    return runs2


def _inserts_from_plan(plan, E_dur):
    """Englische Lücken: (key, start, end, run_before, run_after)."""
    ins = []
    t = 0.0
    for k, p in enumerate(plan):
        if p["start"] > t + 1e-4:
            ins.append(("pre" if k == 0 else k - 1, t, p["start"], k - 1 if k else None, k))
        t = max(t, p["end"])
    if t < E_dur - 1e-4:
        ins.append(("post", t, E_dur, len(plan) - 1, None))
    return ins


# ---------------------------------------------------------------------------
# Feindurchgang (GCC-PHAT + Lautheit)
# ---------------------------------------------------------------------------
M = 0.08   # Suchrand für GCC in Sekunden
M_WIDE = 0.35      # zweiter Versuch, wenn im engen Fenster nichts zu finden ist: Der Ton springt in alten Aufnahmen
                   # auch innerhalb eines Bereichs, ohne dass das Bild einen Schnitt zeigt
ANCHOR = 2.0
ANCHOR_EVERY = 20.0   # ein Messpunkt alle 20 s (findet auch kleine Versatzsprünge)
CW = 0.35  # halbe Fensterbreite der Schnitt-Feinsuche (s)
CM = 0.06  # Rand für Versatzkorrektur (s)


def _snippet_pass(path, rel, filters, SR, layout, C, reqs, handler, P):
    """Liest alle angeforderten Ausschnitte (start, länge, schlüssel) in einem Durchgang."""
    reqs = sorted(reqs, key=lambda r: r[0])
    if not reqs:
        return
    st = ff.PCMStream(ff.decode_cmd(path, rel, SR, layout=layout, pre_filters=filters), C,
                      ring_samples=SR * 36)
    try:
        for i, (s, n, key) in enumerate(reqs):
            handler(key, st.read(s, n))
            P(i / len(reqs))
    finally:
        st.close()


def _add_long(lst, s0, n, key, SR, maxlen=20):
    """Lange Ausschnitte in Stücke ≤ maxlen Sekunden teilen (Ringpuffer)."""
    step = int(maxlen * SR)
    i = 0
    while i < n:
        lst.append((s0 + i, min(step, n - i), key + (i,)))
        i += step


def _speech_windows(plan, E_dur, ext):
    """Fenster (Ausgabe-Zeit) für die Sprecherkennung an jedem Übergang."""
    w = []
    for k in range(len(plan) - 1):
        a, b = plan[k]["end"], plan[k + 1]["start"]
        dA, dB = plan[k]["d"], plan[k + 1]["d"]
        w += [(("enA", k), "en", a - ext - 2, a + 2, 0.0), (("enB", k), "en", b - 2, b + ext + 2, 0.0),
              (("deA", k), "de", a - ext - 2, a + 1, dA), (("deB", k), "de", b - 1, b + ext + 2, dB)]
    if plan[0]["start"] > 0.05:
        b, d = plan[0]["start"], plan[0]["d"]
        w += [(("enB", "pre"), "en", b - 2, b + ext + 2, 0.0), (("deB", "pre"), "de", b - 1, b + ext + 2, d)]
    if plan[-1]["end"] < E_dur - 0.05:
        a, d = plan[-1]["end"], plan[-1]["d"]
        w += [(("enA", "post"), "en", a - ext - 2, a + 2, 0.0), (("deA", "post"), "de", a - ext - 2, a + 1, d)]
    return [x for x in w if x[3] > x[2]]


def _fine(job, ea, da, res, SR, layout, C, log, T, want_speech=False, want_subs=False):
    T.begin("fine", "Messpunkte werden gelesen")
    plan = res["plan"]
    r = res["ratio"]
    de_flt = de_pre(job, r, da)
    en_req, de_req = [], []
    for k, p in enumerate(plan):
        p["anchors"] = []
        lo, hi = p["start"] + 0.3, p["end"] - ANCHOR - 0.3
        if hi <= lo:
            continue
        cands = [(e / A.FPS + 4.0, c) for e, d, c in p["chunks"]]
        cands = [x for x in cands if lo <= x[0] <= hi]
        if not cands:
            cands = [((lo + hi) / 2, 0.0)]
        nb = max(8, int((hi - lo) / ANCHOR_EVERY))
        edges = np.linspace(lo, hi + 1e-6, nb + 1)
        chosen = []
        for i in range(nb):
            inb = [x for x in cands if edges[i] <= x[0] < edges[i + 1]]
            if inb:
                chosen.append(max(inb, key=lambda x: x[1])[0])
        for i, t in enumerate(chosen):
            en_req.append((int(round(t * SR)), int(ANCHOR * SR), ("xc", k, i)))
            de_req.append((int(round((t + p["d"] - M_WIDE) * SR)), int((ANCHOR + 2 * M_WIDE) * SR), ("xc", k, i)))
            p["anchors"].append([t, None, None])
    # Schnittstellen-Feinsuche: Ausschnitte um jede reine Einfügung/Entfernung
    cut_req = {}
    nreq = int((2 * CW + 2 * CM) * SR)
    for k in range(len(plan) - 1):
        Ap, Bp = plan[k], plan[k + 1]
        if not Bp.get("pure_in"):
            continue
        L = Ap["d"] - Bp["d"] if Bp.get("kind_in") == "insert" else 0.0
        c = Ap["end"]
        if L > 0:   # Englisch hat mehr: deutsche Spur läuft durch
            spec = {"x": ("de", c + Ap["d"]), "a": ("en", c), "b": ("en", c + L)}
        else:       # Deutsch hat mehr: englische Spur läuft durch
            spec = {"x": ("en", c), "a": ("de", c + Ap["d"]), "b": ("de", c + Bp["d"])}
        cut_req[k] = (L, spec)
        for role, (which, t) in spec.items():
            s0 = int(round((t - CW - CM) * SR))
            (en_req if which == "en" else de_req).append((s0, nreq, ("cut", k, role)))
            spec[role] = (which, t, s0)

    if job.loudness:
        for key, a, b, kb, ka in _inserts_from_plan(plan, res["E_dur"]):
            for side, kk in (("vor", kb), ("nach", ka)):
                if kk is None:
                    continue
                p = plan[kk]
                s, e = (max(p["start"], a - 30), a) if side == "vor" else (b, min(p["end"], b + 30))
                if e - s < 3:
                    continue
                en_req.append((int(s * SR), int((e - s) * SR), ("ld", key, side)))
                de_req.append((int((s + p["d"]) * SR), int((e - s) * SR), ("ld", key, side)))
    ext = max(0.0, float(job.speech_ext_s))
    res["speech_win"] = {}
    if want_speech or want_subs:
        for wid, which, t0, t1, d in _speech_windows(plan, res["E_dur"], ext):
            t0 = max(t0, -d, 0.0)
            if t1 <= t0 + 0.3:
                continue
            res["speech_win"][wid] = dict(which=which, t0=t0, t1=t1, d=d, parts={})
            _add_long(en_req if which == "en" else de_req, int(round((t0 + d) * SR)), int((t1 - t0) * SR),
                      ("sp", wid), SR)
    if want_subs:
        for key, a, b, kb, ka in _inserts_from_plan(plan, res["E_dur"]):
            t0, t1 = max(0.0, a - ext - 1.5), min(res["E_dur"], b + ext + 1.5)
            res["speech_win"][("sa", key)] = dict(which="en", t0=t0, t1=t1, parts={})
            _add_long(en_req, int(round(t0 * SR)), int((t1 - t0) * SR), ("sp", ("sa", key)), SR)
    store = {"en": {}, "de": {}}

    def handler_for(which):
        def h(key, data):
            if key[0] == "sp":
                res["speech_win"][key[1]]["parts"][key[2]] = SP.resample_to_16k(data.mean(1), SR)
                return
            if key[0] == "xc":
                store[which][key] = data.mean(1).copy()
            elif key[0] == "cut":
                store[which][key] = data.copy()
            else:
                store[which][key] = integrated_loudness(data, SR)
        return h

    _snippet_pass(job.en_path, ea["rel"], en_pre(job), SR, layout, C, en_req, handler_for("en"),
                  T.part(0, 0.5, f"Referenz ({RN(job)}): Messpunkte"))
    _snippet_pass(job.de_path, da["rel"], de_flt, SR, layout, C, de_req, handler_for("de"),
                  T.part(0.5, 1, f"Anzupassende Spur ({AN(job)}): Messpunkte"))
    for wid, w in res["speech_win"].items():  # Teilstücke zusammensetzen
        w["audio"] = np.concatenate([w["parts"][k] for k in sorted(w["parts"])]) if w["parts"] \
            else np.zeros(0, np.float32)
        del w["parts"]

    # Versatz je Bereich
    pts = []
    for k, p in enumerate(plan):
        vals, wide = [], []
        tol_ = p.get("tol", 0.045)
        cut = int(round((M_WIDE - p.get("m", M)) * SR))
        for i, an in enumerate(p["anchors"]):
            e = store["en"].get(("xc", k, i))
            g = store["de"].get(("xc", k, i))
            if e is None or g is None or np.abs(e).max() < 1e-5:
                continue

            def look(g_, m_):
                lag, q = A.gcc_lag(e, g_, SR)
                if lag < 2 or lag > len(g_) - len(e) - 2:      # Treffer am Rand = ungültig
                    q = 0.0
                return p["d"] - m_ + lag / SR, q
            df, q = look(g[cut:len(g) - cut], M_WIDE - cut / SR)
            if not (q > 7 and abs(df - p["d"]) < tol_):
                df2, q2 = look(g, M_WIDE)
                if q2 > 7:
                    df, q = df2, q2
                    wide.append(i)
            an[1], an[2] = df, q
        # Ein einzelner schwacher Treffer darf den Bildabgleich nicht überstimmen: Bei sehr verschiedenen Aufnahmen
        # (andere Sprecher, altes Band) entstehen Zufallstreffer mit Güte 7–9 irgendwo im Suchbereich, und zwei davon
        # sähen wie ein Sprung aus. Allein zählt nur ein deutlicher Treffer nahe am Erwarteten oder ein überragender.
        A_ = p["anchors"]
        hit = [an[1] is not None and an[2] > 7 for an in A_]

        def sure(i):
            near = abs(A_[i][1] - p["d"]) < 0.045
            return A_[i][2] > (9 if near else 20) or any(
                0 <= n < len(A_) and hit[n] and abs(A_[n][1] - A_[i][1]) < 0.02 for n in (i - 1, i + 1))
        keep = [h and sure(i) for i, h in enumerate(hit)]
        for i, an in enumerate(A_):
            if hit[i] and not keep[i]:
                an[2] = min(an[2], 7.0)
            elif i in wide and keep[i]:
                p["tol"] = tol_ = M_WIDE       # gilt auch für die Suche nach Versatzsprüngen (_find_steps)
        for i, an in enumerate(p["anchors"]):
            if an[1] is None:
                continue
            good = an[2] > 7 and abs(an[1] - p["d"]) < tol_
            ff.dbg(f"[Fein] Bereich {k}: Messpunkt {an[0]:.1f} s → Versatz {an[1] * 1000:+.3f} ms, Güte {an[2]:.1f}"
                   + (" (breit gesucht)" if i in wide else "") + ("" if good else " (verworfen)"))
            if good:
                vals.append(an[1])
                pts.append((k, an[0], an[1]))
        if vals:
            p["d_fine"] = float(np.median(vals))
            p["d_spread_ms"] = float(np.median(np.abs(np.array(vals) - p["d_fine"])) * 1000)
            p["n_anchor"] = len(vals)
        else:
            p["d_fine"] = p["d"]
            p["d_spread_ms"] = None
            p["n_anchor"] = 0
    # Schnittstellen auf die Millisekunde
    for k, (L, spec) in cut_req.items():
        Ap, Bp = plan[k], plan[k + 1]
        dfA, dfB = Ap["d_fine"], Bp["d_fine"]
        sig = {}
        for role, (which, t, s0) in spec.items():
            data = store[which].get(("cut", k, role))
            if data is None:
                break
            # exakte Position mit Fein-Versatz (statt grobem Versatz)
            if L > 0:
                t2 = {"x": t - Ap["d"] + dfA, "a": t, "b": t - (Ap["d"] - Bp["d"]) + (dfA - dfB)}[role]
            else:
                t2 = {"x": t, "a": t - Ap["d"] + dfA, "b": t - Bp["d"] + dfB}[role]
            off = int(round((t2 - CW) * SR)) - s0
            n = int(2 * CW * SR)
            if off < 0 or off + n > len(data):
                break
            sig[role] = data[off:off + n]
        strength = 0.0
        if len(sig) == 3:
            pos, strength = A.refine_cut(sig["x"], sig["a"], sig["b"], SR,
                                         use_side=ea["channels"] >= 6 and da["channels"] >= 6)
            if strength > 0:
                shift = pos / SR - CW
                ff.dbg(f"[Fein] Schnitt {k}: um {shift * 1000:+.1f} ms korrigiert (Stärke {strength:.1f})")
                Ap["end"] = Ap["end"] + shift
                Ap["cut_refined_ms"] = shift * 1000
                Bp["start"] = Ap["end"] + (max(0.0, dfA - dfB) if L > 0 else 0.0)
        Ap["cut_strength"] = float(strength)
        _video_cut(res, k, Ap, Bp, L, dfA, dfB, strength)
    # Drift (Tempo minimal falsch?) – aus aufeinanderfolgenden Messpunkten, Versatzsprünge ausgenommen
    slope = 0.0
    num = den = 0.0
    for k in set(x[0] for x in pts):
        seq = sorted((x[1], x[2]) for x in pts if x[0] == k)
        for (t1, d1), (t2, d2) in zip(seq, seq[1:]):
            if t2 > t1 and abs(d2 - d1) < min(3e-3, STEP_THR + 80e-6 * (t2 - t1)):
                num += d2 - d1
                den += t2 - t1
    if den > 300:
        slope = num / den
    res["slope"] = slope
    ff.dbg(f"[Fein] Restdrift {slope * 1e6:+.2f} ppm")
    for k_, v_ in store["en"].items():
        if k_[0] == "ld":
            ff.dbg(f"[Lautheit] {k_[1]} {k_[2]}: Englisch {v_} LUFS, Deutsch {store['de'].get(k_)} LUFS")
    res["loud"] = {k: (store["en"].get(k), store["de"].get(k)) for k in store["en"] if k[0] == "ld"}
    return slope


def _video_cut(res, k, Ap, Bp, L, dfA, dfB, strength):
    """Schnittstelle mit dem Bild prüfen und ggf. auf den Kameraschnitt legen."""
    vE, vG = res.get("vE"), res.get("vG")
    if vE is None:
        return
    Ta = Ap["end"]
    try:
        r_ = VID.locate_cut(vE, vG, Ta, dfA, dfB, L if L > 0 else 0.0)
    except Exception as e:
        ff.dbg(f"[Bild] Schnitt {k}: Bildprüfung nicht möglich ({e})")
        return
    if r_ is None:
        ff.dbg(f"[Bild] Schnitt {k}: im Bild nicht eindeutig")
        return
    Tv, clarity, snapped = r_
    dist = Tv - Ta
    ff.dbg(f"[Bild] Schnitt {k}: Ton {Ta:.3f} s, Bild {Tv:.3f} s ({dist * 1000:+.0f} ms), Deutlichkeit {clarity:.2f}"
           + (", auf Kameraschnitt" if snapped else ""))
    Ap["video_clarity"] = clarity
    # Ton ist auf die ms genau, wenn er deutlich ist und zum Bild passt (±2,5 Bilder)
    if abs(dist) <= 0.1 and strength > 0:
        Ap["video_ok"] = True
        return
    if clarity < 0.25 or (not snapped and clarity < 0.4):
        return
    Ap["end"] = Tv
    Ap["cut_video_ms"] = dist * 1000
    Ap["video_ok"] = True
    Bp["start"] = Tv + (max(0.0, dfA - dfB) if L > 0 else 0.0)


ENV_HZ = 10


def _envelope(x):
    """Pegel (dBFS) in 0,1-s-Schritten aus dem 8-kHz-Analyse-Ton."""
    n = int(A.AN_SR / ENV_HZ)
    m = len(x) // n
    if m == 0:
        return np.zeros(0, np.float32)
    e = (x[:m * n].astype(np.float32).reshape(m, n) ** 2).mean(1)
    return (10 * np.log10(e + 1e-12)).astype(np.float32)


def _video_verify(res, segs, warns, log):
    """Schlusskontrolle per Bild: zeigt jeder übernommene Abschnitt dasselbe Bild wie die Referenz?"""
    vE, vG = res.get("vE"), res.get("vG")
    if vE is None:
        return
    n_bad = 0
    for s_ in segs:
        if s_["src"] != "de" or s_.get("glitch"):
            continue
        m = VID.verify_segment(vE, vG, s_["a"], s_["b"], s_["d"])
        s_["vmatch"] = m
        if m is not None and m < 0.4:
            s_["video_bad"] = True
            n_bad += 1
            warns.append(f"Bildkontrolle: {ff.fmt_time(s_['a'])}–{ff.fmt_time(s_['b'])} zeigt im Bild nicht "
                         f"dasselbe wie die Referenz (Übereinstimmung {max(0.0, m) * 100:.0f} %) – bitte prüfen.")
        ff.dbg(f"[Bild] Kontrolle {s_['a']:.2f}–{s_['b']:.2f} s: Übereinstimmung {m}")
    if n_bad:
        log(f"Bildkontrolle: {n_bad} Abschnitt(e) auffällig – siehe Bericht.")
    else:
        log("Bildkontrolle: alle übernommenen Abschnitte passen auch im Bild.")


# ---------------------------------------------------------------------------
# Empfangsfehler
# ---------------------------------------------------------------------------
STEP_THR = 0.25e-3      # ab 0,25 ms gilt ein Versatzsprung als Fehler (Zeitverlust/Zusatzdaten)


def _find_steps(p):
    good = sorted((an[0], an[1]) for an in p.get("anchors", [])
                  if an[1] is not None and an[2] and an[2] > 7 and abs(an[1] - p["d"]) < p.get("tol", 0.045))
    steps = []
    if len(good) < 2:
        return steps
    level = good[0][1]
    for i in range(1, len(good)):
        t, df = good[i]
        if abs(df - level) > STEP_THR:
            # Bestätigung durch den nächsten Messpunkt; kleine Restdrift (bis 60 ppm) zwischen den Punkten zulassen
            nxt_ok = i + 1 == len(good) or abs(good[i + 1][1] - df) < min(
                3e-3, 0.15e-3 + 60e-6 * (good[i + 1][0] - t))
            # Treppe: der nächste Punkt springt weiter, kehrt aber nicht zum alten Wert zurück (zwei Aussetzer
            # kurz hintereinander, dazwischen kaum Messpunkte) – dann ist auch dieser Sprung echt
            if not nxt_ok and i + 1 < len(good):
                nx = good[i + 1][1]
                nxt_ok = abs(nx - level) > STEP_THR and (nx - level) * (df - level) > 0
            if nxt_ok:
                steps.append(dict(t1=good[i - 1][0], t2=t, dA=level, dB=df))
                level = df
        else:
            level = 0.7 * level + 0.3 * df
    return steps


def _run_levels(p, steps):
    """Versatz je Teilbereich (Median der Messpunkte zwischen den Sprüngen)."""
    good = [(an[0], an[1]) for an in p.get("anchors", [])
            if an[1] is not None and an[2] and an[2] > 7 and abs(an[1] - p["d"]) < p.get("tol", 0.045)]
    cuts = [st["pe"] for st in steps]
    lv = []
    for i in range(len(cuts) + 1):
        lo = cuts[i - 1] if i else -1e9
        hi = cuts[i] if i < len(cuts) else 1e9
        v = [df for t, df in good if lo < t + ANCHOR / 2 < hi]
        lv.append(float(np.median(v)) if v else (steps[i - 1]["dB"] if i else steps[0]["dA"]))
    return lv


def _feature_glitches(FE, FG, t0, t1, d):
    """Aussetzer (Ton bricht ein) und Knackser in der anzupassenden Spur, die es in der Referenz
    an derselben Stelle nicht gibt. Zeiten in Ausgabe-Zeit."""
    x0, x1 = int((t0 + 0.6) * A.FPS), int((t1 - 0.6) * A.FPS)
    dfr = int(round(d * A.FPS))
    if x1 - x0 < 50:
        return []
    xs = np.arange(max(0, x0), min(x1, FE.shape[0]))
    gs = xs + dfr
    ok = (gs >= 0) & (gs < FG.shape[0])
    xs, gs = xs[ok], gs[ok]
    if len(xs) < 50:
        return []
    E = FE[xs].astype(np.float32)
    G = FG[gs].astype(np.float32)
    tE = np.log10((10.0 ** E).sum(1) + 1e-9)
    tG = np.log10((10.0 ** G).sum(1) + 1e-9)
    mv = lambda v, w: A._movavg(v[None, :], w)[0]

    def floor(v):
        """Ruhepegel: leiseste normale Stellen in 2–6 s Abstand (ohne die eigene Umgebung)."""
        nb = len(v) // 100
        if nb < 3:
            return np.full(len(v), v.min())
        blk = np.sort(v[:nb * 100].reshape(nb, 100), axis=1)[:, 3]
        f = np.full(nb, np.inf)
        for dd in range(2, 7):
            f[dd:] = np.minimum(f[dd:], blk[:-dd])
            f[:-dd] = np.minimum(f[:-dd], blk[dd:])
        f[~np.isfinite(f)] = blk.min()
        f = np.repeat(f, 100)
        return np.concatenate([f, np.full(len(v) - len(f), f[-1])])
    fG, fE = floor(tG), floor(tE)
    mG = mv(tG, 101)
    active = mG > np.percentile(tG, 25)
    # Aussetzer: deutlich (≥ 15 dB) leiser als die leisesten normalen Stellen der Umgebung,
    # während die Referenz an derselben Stelle normal weiterläuft
    drop = (tG < fG - 1.5) & (tE > fE - 0.3)
    rG = G - A._movavg(G.T, 21).T
    rE = E - A._movavg(E.T, 21).T
    # Knackser: sehr kurzer, breitbandiger Sprung (v. a. in den Höhen), den die Referenz nicht hat
    click = ((rG[:, -8:] > 1.5).mean(1) >= 0.75) & ((rG > 0.8).mean(1) >= 0.5) & \
        ((rE[:, -8:] > 0.5).mean(1) < 0.25) & active
    out = []
    for kind, mask, maxlen in (("dropout", drop, 300), ("click", click, 3)):
        idx = np.flatnonzero(mask)
        if not len(idx):
            continue
        groups = np.split(idx, np.flatnonzero(np.diff(idx) > 2) + 1)
        for g in groups:
            if len(g) > maxlen:
                continue
            a = xs[g[0]] / A.FPS + A.FRAME_T0 - 0.012
            b = xs[g[-1]] / A.FPS + A.FRAME_T0 + 0.012
            out.append(dict(type=kind, at=float(a), end=float(b), ms=(b - a) * 1000))
    return out


def guess_tv(path):
    """Einschätzung anhand von Dateiname/-endung: (True/False/None, Begründung)."""
    name = os.path.basename(path or "")
    low = name.lower()
    ext = os.path.splitext(low)[1]
    if ext in (".ts", ".trp", ".tp", ".rec", ".mts") and ext != ".m2ts":
        return True, f"Dateiendung {ext} (typisch für Aufnahmen vom Receiver)"
    for tag in ("web-dl", "webrip", "web.", ".web", "web ", "bluray", "blu-ray", "bdrip", "brrip", "remux", "dvdrip",
                "dvd", "uhd", "amzn", "dsnp"):
        if tag in low:
            return False, f"„{tag.strip('. ')}“ im Dateinamen (keine TV-Aufnahme)"
    for tag in ("hdtv", "dvb", "sattv", "sat.", "tvrip", "pdtv", "aufnahme", "tv-aufnahme"):
        if tag in low:
            return True, f"„{tag.strip('. ')}“ im Dateinamen (TV-Aufnahme)"
    if ext == ".m2ts":
        return False, "Dateiendung .m2ts (meist Blu-ray)"
    return None, "nicht eindeutig erkennbar"


def tv_mode(job):
    """True = Empfangsfehler einer TV-Aufnahme suchen; False = kleine Versatzsprünge sind Schnittunterschiede."""
    return bool(job.detect_errors and job.tv_recording)


def _detect_errors(job, ea, da, res, SR, layout, C, log, T, warns):
    """Versatzsprünge innerhalb eines Bereichs finden (immer). Bei TV-Aufnahmen zusätzlich Aussetzer und
    Knackser. Ohne TV-Aufnahme gelten Sprünge als kleine Schnittunterschiede: Fehlendes wird mit
    Referenz-Ton gefüllt (nie mit Stille), Überzähliges entfernt."""
    tv = tv_mode(job)
    res["edit_mode"] = not tv
    T.begin("errs", "Versatzsprünge werden gesucht")
    plan = res["plan"]
    errors = []
    steps_by = {}
    for k, p in enumerate(plan):
        st = _find_steps(p)
        if st:
            steps_by[k] = st
            for x in st:
                ff.dbg(f"[Fehler] Bereich {k}: Versatzsprung zwischen {x['t1']:.1f} und {x['t2']:.1f} s: "
                       f"{x['dA'] * 1000:+.3f} → {x['dB'] * 1000:+.3f} ms")
    # Sprünge genau verorten (eigener Lesedurchgang)
    if steps_by:
        en_req, de_req = [], []
        for k, sts in steps_by.items():
            for n, x in enumerate(sts):
                ws = max(x["t1"], x["t2"] - 28)
                we = x["t2"] + ANCHOR
                x["ws"], x["we"] = ws, we
                lo = min(x["dA"], x["dB"]) - 0.06
                hi = max(x["dA"], x["dB"]) + 0.06
                x["gs0"] = int(round((ws + lo) * SR))
                en_req.append((int(round(ws * SR)), int((we - ws) * SR), ("st", k, n)))
                de_req.append((x["gs0"], int((we - ws + hi - lo) * SR), ("st", k, n)))
        store = {"en": {}, "de": {}}
        _snippet_pass(job.en_path, ea["rel"], en_pre(job), SR, layout, C, en_req,
                      lambda key, d_: store["en"].__setitem__(key, d_), T.part(0.1, 0.4, "Referenz lesen"))
        _snippet_pass(job.de_path, da["rel"], de_pre(job, res["ratio"], da), SR, layout, C, de_req,
                      lambda key, d_: store["de"].__setitem__(key, d_), T.part(0.4, 0.7, "Anzupassende Spur lesen"))
        def locate(kn):        # Sprung genau verorten (läuft parallel auf allen Kernen)
            k, n, x = kn
            xe = store["en"].get(("st", k, n))
            g = store["de"].get(("st", k, n))
            pe, sure = (x["t1"] + x["t2"]) / 2, False
            if xe is not None and g is not None:
                L = len(xe)
                oa = int(round((x["ws"] + x["dA"]) * SR)) - x["gs0"]
                ob = int(round((x["ws"] + x["dB"]) * SR)) - x["gs0"]
                if min(oa, ob) >= 0 and max(oa, ob) + L <= len(g):
                    pos, strength = A.refine_cut(xe, g[oa:oa + L], g[ob:ob + L], SR,
                                                 use_side=ea["channels"] >= 6 and da["channels"] >= 6)
                    if strength > 0:
                        pe, sure = x["ws"] + pos / SR, True
            return pe, sure
        from concurrent.futures import ThreadPoolExecutor
        todo = [(k, n, x) for k, sts in steps_by.items() for n, x in enumerate(sts)]
        with ThreadPoolExecutor(A._workers()) as ex:
            located = dict(zip([(k, n) for k, n, _ in todo], ex.map(locate, todo)))
        for k, sts in steps_by.items():
            for n, x in enumerate(sts):
                pe, sure = located[(k, n)]
                x["pe"] = pe
                X = (x["dA"] - x["dB"]) * 1000
                kind = "loss" if X > 0 else "gain"
                e = dict(type=kind, at=pe, end=pe + max(0.0, X / 1000), ms=abs(X), sure=sure, edit=not tv,
                         action=("entfernt" if kind == "gain" else
                                 "Referenz eingesetzt" if not tv else
                                 {"keep": "übernommen (zeitlich exakt)", "bridge": "Referenz eingesetzt",
                                  "smooth": "geglättet"}[job.err_mode]))
                errors.append(e)
                ff.dbg(f"[Fehler] {'Zeitverlust' if kind == 'loss' else 'Zusatzdaten'} {abs(X):.2f} ms bei "
                       f"{ff.fmt_time(pe)}" + ("" if sure else " (Position unsicher)"))
        # Bereiche an den Sprüngen aufteilen
        new = []
        for k, p in enumerate(plan):
            sts = steps_by.get(k)
            if not sts:
                new.append(p)
                continue
            sts = sorted(sts, key=lambda x: x["pe"])
            lv = _run_levels(p, sts)
            for i in range(len(sts) + 1):
                q = dict(p)
                q["d_fine"] = lv[i]
                q["start"] = p["start"] if i == 0 else sts[i - 1]["pe"]
                q["end"] = p["end"] if i == len(sts) else sts[i]["pe"]
                if i > 0:
                    q["kind_in"] = "loss" if lv[i - 1] > lv[i] else "gain"
                    q["err"] = next(e for e in errors if abs(e["at"] - sts[i - 1]["pe"]) < 1e-9)
                    q["pure_in"] = True
                if i < len(sts):
                    q["bid_out"] = None
                new.append(q)
        res["plan"] = plan = new
    # Aussetzer / Knackser ohne Zeitverlust (nur bei TV-Aufnahmen)
    T.update(0.75, "Aussetzer und Knackser werden gesucht" if tv else "Versatzsprünge werden eingeordnet")
    FE, FG = res.get("FE16"), res.get("FG16")
    if tv and FE is not None and FG is not None:
        for p in plan:
            gl = _feature_glitches(FE, FG, p["start"], p["end"], p["d_fine"])
            for g in gl:
                g["action"] = "übernommen"
                ff.dbg(f"[Fehler] {'Aussetzer' if g['type'] == 'dropout' else 'Knackser'} {g['ms']:.0f} ms "
                       f"bei {ff.fmt_time(g['at'])}")
            errors += gl
    errors.sort(key=lambda e: e["at"])
    res["errors"] = errors
    if not tv:
        if errors:
            log(f"Kleine Versatzsprünge (keine TV-Aufnahme): {len(errors)} gefunden. Bis "
                f"{SOFT_MAX * 1000:.0f} ms wird die deutsche Spur ohne Referenz-Ton überbrückt bzw. gekürzt; "
                "größere Lücken werden mit Referenz-Ton gefüllt.")
            for e in errors[:30]:
                log(f"  {'fehlt' if e['type'] == 'loss' else 'zu viel'} bei {ff.fmt_time(e['at'])}: {e['ms']:.1f} ms")
            if len(errors) > 30:
                log(f"  … und {len(errors) - 30} weitere (siehe Bericht)")
        else:
            log("Keine Versatzsprünge gefunden.")
        T.update(1.0)
        return
    names = {"loss": "Zeitverlust", "gain": "Zusatzdaten", "dropout": "Aussetzer", "click": "Knackser"}
    if errors:
        log(f"Empfangsfehler in der anzupassenden Spur: {len(errors)} gefunden "
            f"(Behandlung: {dict(keep='übernehmen', bridge='Referenz einsetzen', smooth='glätten')[job.err_mode]}).")
        for e in errors[:30]:
            log(f"  {names[e['type']]} bei {ff.fmt_time(e['at'])}: {e['ms']:.1f} ms")
        if len(errors) > 30:
            log(f"  … und {len(errors) - 30} weitere (siehe Bericht)")
    else:
        log("Keine Empfangsfehler gefunden.")
    T.update(1.0)


SOUND_SHARE = 0.5      # ab diesem Anteil sicher verfolgter Zeit bestimmt der Ton den Versatz, sonst das Bild
SOUND_WIDE = 1.3       # s: Suchbereich für Stücke, bei denen in der Nähe gar nichts passt
SOUND_STEP = 0.024     # s: so fein wird eine Drift in kleine, unhörbare Schritte aufgeteilt
SOUND_FAR = 40.0       # s: so weit gilt eine Linie über ihre letzte sichere Messung hinaus


def _read_sound(job, ea, da, res, T):
    """Beide Tonspuren (mono, klein) für die Verfolgung des Versatzes."""
    from . import track as TK
    return (ff.read_all_mono(job.en_path, ea["rel"], TK.SR, en_pre(job), progress=T.part(0.9, 0.93, "Tonverlauf: Referenz")),
            ff.read_all_mono(job.de_path, da["rel"], TK.SR, de_pre(job, res["ratio"], da),
                             progress=T.part(0.93, 0.96, "Tonverlauf: anzupassende Spur")))


SHOT_SIDE = 25.0       # s: so weit wird links und rechts eines Schnitts Einstellung für Einstellung geprüft
SHOT_SAME = 0.3        # s: so nah am bekannten Versatz gilt ein Bildtreffer als „dieselbe Stelle“


def _fill_from_shots(res, sound, log):
    """Rund um jeden Schnitt Einstellung für Einstellung nachsehen (video.align_shots).

    In umgeschnittenen Fassungen liegen zwischen zwei erkannten Szenen oft kurze Einstellungen mit eigenem Versatz.
    Ohne diesen Schritt würden sie mit Referenz-Ton gefüllt oder einer Nachbarszene zugeschlagen, obwohl der passende
    Ton in der anzupassenden Fassung vorhanden ist."""
    from . import track as TK
    vE, vG = res.get("vE"), res.get("vG")
    if vE is None or vG is None:
        return
    plan = [dict(p) for p in res["plan"]]
    new, n_found, sec = [plan[0]], 0, 0.0

    def heard(a, b, d):
        """Bestätigt der Ton diesen Versatz im Bereich a..b? Dann hat er Vorrang vor dem Bild."""
        m = TK.measure(*sound, [(a, b, d)])[0]
        if m is None:
            return False
        mid = (m[1].shape[1] - 1) // 2
        return int((m[1][:, mid - 20:mid + 21].max(1) >= TK.STRONG).sum()) >= 3
    for B_ in plan[1:]:
        A_ = new[-1]
        dA, dB = A_["d_fine"], B_["d_fine"]
        if B_.get("kind_in") in ("soft", "loss", "gain") or (B_["start"] - A_["end"] < 0.1 and abs(dB - dA) <= SHOT_SAME):
            new.append(B_)
            continue
        a, b = max(A_["start"], A_["end"] - SHOT_SIDE), min(B_["end"], B_["start"] + SHOT_SIDE)
        found = VID.align_shots(vE, vG, a, b, min(dA, dB) - 1.5, max(dA, dB) + 1.5)
        near = lambda x, d: x[2] is not None and abs(x[2] - d) <= SHOT_SAME
        ia = max((i for i, x in enumerate(found) if near(x, dA)), default=None)
        ib = min((i for i, x in enumerate(found) if near(x, dB) and (ia is None or i > ia)), default=None)
        if ia is None and ib is None:
            new.append(B_)
            continue
        # fester Abstand Ton − Bild an dieser Stelle: aus den Nachbarn, deren Versatz schon stimmt
        av = [d - found[i][2] for i, d in ((ia, dA), (ib, dB)) if i is not None]
        av = float(np.mean(av))
        left = found[ia][1] if ia is not None else A_["end"]
        right = found[ib][0] if ib is not None else B_["start"]
        if left < A_["end"] - 0.3 and heard(left, A_["end"], dA):
            left = A_["end"]
        if right > B_["start"] + 0.3 and heard(B_["start"], right, dB):
            right = B_["start"]
        left, right = max(left, A_["start"] + 0.1), min(right, B_["end"] - 0.1)
        # In Dialogen mit Schnitt und Gegenschnitt sehen sich Einstellungen zum Verwechseln ähnlich. Deshalb zählt nur
        # Material, das noch nirgends verwendet wird, und die Nachbarn dürfen einander nicht überlappen.
        if right < left or (dB < dA and dA - dB < 60 and left + dA > right + dB + 0.1):
            left, right = A_["end"], B_["start"]
        used = [(q["start"] + q["d_fine"], q["end"] + q["d_fine"]) for q in new[:-1] + plan if q is not A_ and q is not B_
                and q.get("pid") != A_.get("pid")]
        used += [(A_["start"] + dA, left + dA), (right + dB, B_["end"] + dB)]
        free = lambda x, y, d: sum(max(0.0, min(y + d, v) - max(x + d, u)) for u, v in used) <= 0.15
        mids = []
        for x, y, d, q in found:
            x, y = max(x, left), min(y, right)
            if d is None or y - x < 0.4 or q < 0.8 or not free(x, y, d + av):
                continue
            mids.append([x, y, d + av])
        # Nie Ton wegnehmen, der schon zugeordnet war, ohne besseren dafür zu haben: Zeigt die Referenz dort nur ein
        # anderes Bild, kann der Ton trotzdem stimmen
        first = mids[0][0] if mids else B_["start"]
        last = mids[-1][1] if mids else A_["end"]
        left, right = max(left, min(A_["end"], first)), min(right, max(B_["start"], last))
        if right < left:
            left = right = A_["end"] if not mids else left
        # Reste unter 0,3 s nicht mit Referenz-Ton füllen, sondern dem Nachbarn geben
        pos = left
        for m in mids:
            if m[0] - pos < 0.3:
                m[0] = pos
            pos = m[1]
        if right - pos < 0.3:
            if mids:
                mids[-1][1] = right
            else:
                left = right
        A_["end"] = left
        for x, y, d in mids:
            new.append(dict(B_, start=x, end=y, d=d, d_fine=d, anchors=[], n_anchor=0, by_picture=True, kind_in="replace",
                            pure_in=False, err=None, pid=1000 + len(new), bid_out=1000 + len(new), reorder=False))
            n_found += 1
            sec += y - x
            ff.dbg(f"[Einstellungen] {ff.fmt_time(x)}–{ff.fmt_time(y)}: gefunden bei Versatz {d:+.2f} s "
                   f"(Nachbarn {dA:+.2f} / {dB:+.2f})")
        B_["start"] = right
        if mids or right - left > 0.3:
            B_["kind_in"], B_["pure_in"] = "replace", False
        new.append(B_)
    res["plan"] = [p for p in new if p["end"] - p["start"] > 0.05]
    if n_found:
        log(f"Umgeschnittene Stellen: {n_found} kurze Einstellung(en), zusammen {sec:.1f} s, in der anzupassenden Fassung "
            "nachgefunden.")


SENTENCE_MAX = 2.5     # s: so weit darf ein Schnitt verschoben werden, damit ein Satz ganz bleibt


def _keep_sentences(res, sound, log):
    """Schnitte zwischen zwei Stücken der anzupassenden Spur nicht mitten in einen Satz legen: Läuft links ein Satz über
    den Schnitt, darf er ausreden; hat rechts einer schon begonnen, kommt er von Anfang an – sofern der andere dort
    schweigt."""
    from . import track as TK
    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps
    except Exception:      # noqa: BLE001 – ohne Spracherkennung bleiben die Schnitte, wo das Bild sie zeigt
        return
    G, plan, moved = sound[1], res["plan"], 0
    opt = VadOptions(min_silence_duration_ms=250, speech_pad_ms=60)

    def talk(c, d):
        """Sprachabschnitte um den Schnitt (Sekunden relativ zu c)."""
        w = SENTENCE_MAX + 4.0
        i0 = int((c + d - w) * TK.SR)
        x = G[max(0, i0):int((c + d + w) * TK.SR)].astype(np.float32)
        if len(x) < TK.SR:
            return []
        x = np.interp(np.arange(2 * len(x)) / 2, np.arange(len(x)), x).astype(np.float32)      # 8 -> 16 kHz
        x /= max(0.05, float(np.abs(x).max()))
        o = (max(0, i0) - (c + d) * TK.SR) / TK.SR
        return [(v["start"] / 16000 + o, v["end"] / 16000 + o) for v in get_speech_timestamps(x, opt)]
    for A_, B_ in zip(plan, plan[1:]):
        if abs(B_["start"] - A_["end"]) > 0.02 or abs(A_["d_fine"] - B_["d_fine"]) <= SOFT_MAX:
            continue
        c = A_["end"]
        L, R = talk(c, A_["d_fine"]), talk(c, B_["d_fine"])
        busy = lambda V, u, v: sum(max(0.0, min(v, y) - max(u, x)) for x, y in V)
        t = 0.0
        over = next((v for v in L if v[0] < -0.15 and v[1] > 0.1), None)
        early = next((v for v in R if v[0] < -0.1 and v[1] > 0.15), None)
        if over and over[1] <= SENTENCE_MAX and busy(R, -0.1, over[1]) < 0.25:
            t = over[1] + 0.05
        elif early and -early[0] <= SENTENCE_MAX and busy(L, early[0], 0.1) < 0.25:
            t = early[0] - 0.05
        t = min(max(t, A_["start"] + 0.3 - c), B_["end"] - 0.3 - c)
        if abs(t) > 0.1:
            ff.dbg(f"[Satz] Schnitt bei {ff.fmt_time(c)} um {t:+.2f} s verschoben, damit ein Satz ganz bleibt")
            A_["end"] = B_["start"] = c + t
            B_["pure_in"], B_["kind_in"] = False, "replace"
            moved += 1
    if moved:
        log(f"{moved} Schnitt(e) verschoben, damit Sätze ganz bleiben.")


def _confirm_by_sound(res, sound, log):
    """Letzte Kontrolle am Ton: Stimmt der Versatz jedes Stücks? Die Messpunkte davor suchen nur nahe am groben Wert;
    liegt der weit daneben, bleibt ein Stück sonst um Zehntelsekunden falsch. Nur bei Filmen, deren Ton überwiegend
    sicher vergleichbar ist – sonst wären es Zufallstreffer."""
    from . import track as TK
    plan = res["plan"]
    meas = TK.measure(*sound, [(p["start"], p["end"], p["d_fine"]) for p in plan])
    lines = [[x for x in TK.follow(m, 0.0, p["d_fine"]) if x["sure"]] if m is not None else [] for m, p in zip(meas, plan)]
    total = sum(p["end"] - p["start"] for p in plan) or 1.0
    share = sum(x["b"] - x["a"] for ls in lines for x in ls) / total
    ff.dbg(f"[Tonkontrolle] sicher verfolgt {share * 100:.0f} % der Zeit")
    if share < SOUND_SHARE:
        return
    # Stücke ganz ohne Treffer: weiter weg suchen. Auf alten Bändern kann der Ton fast eine Sekunde gegen das Bild
    # verschoben sein; dann stimmt der Bildabgleich, und der Ton ist trotzdem falsch. Meist gilt der Versatz des Nachbarn.
    far = [k for k, ls in enumerate(lines) if not ls and plan[k]["end"] - plan[k]["start"] > 6]
    wide = TK.measure(*sound, [(plan[k]["start"], plan[k]["end"], plan[k]["d_fine"]) for k in far], reach=SOUND_WIDE)
    for k, m in zip(far, wide):
        if m is None:
            continue
        d = plan[k]["d_fine"]
        found = [x for x in TK.follow(m, 0.0, d) if x["sure"] and x["n"] >= 4]
        if not found:
            mid = (m[1].shape[1] - 1) // 2
            for nb in (k - 1, k + 1):
                if 0 <= nb < len(plan) and 0.02 < abs(plan[nb]["d_fine"] - d) < SOUND_WIDE - 0.01:
                    i = mid + int(round((plan[nb]["d_fine"] - d) * 1000))
                    hit = m[0][m[1][:, i - 3:i + 4].max(1) >= TK.STRONG] + TK.WIN / 2
                    if len(hit) >= 3:
                        found = [dict(a=plan[k]["start"], b=plan[k]["end"], t0=0.0, d0=plan[nb]["d_fine"], slope=0.0,
                                      n=len(hit), sure=True, first=float(hit[0]), last=float(hit[-1]))]
                        break
        lines[k] = found
    new, fixed = [], []
    for p, ls in zip(plan, lines):
        parts = []
        for x in ls:
            d = p["d_fine"] if abs(x["d0"] - p["d_fine"]) < 0.005 else x["d0"]     # Messpunkte sind genauer als 1 ms
            if parts and abs(parts[-1][1] - d) < 0.005:
                parts[-1][2] = x["last"]
            else:
                parts.append([x["first"], d, x["last"], x["a"], x["n"]])
        if not parts:
            new.append(p)
            continue
        at = [p["start"]]
        for u, v in zip(parts, parts[1:]):
            lo, hi = u[2] + TK.WIN / 2, v[0] - TK.WIN / 2
            c = float(np.clip(v[3], min(lo, hi), max(lo, hi)))
            c = min(max(_quiet_cut(res, c - 0.7, c + 0.7, u[1], v[1], c), at[-1] + 0.1), p["end"] - 0.1)
            at.append(c)
        at.append(p["end"])
        for i, x in enumerate(parts):
            q = dict(p, start=at[i], end=at[i + 1], d_fine=x[1], n_anchor=max(p.get("n_anchor") or 0, x[4]))
            if i:
                q.update(kind_in="soft", pure_in=True, err=None)
            if i < len(parts) - 1:
                q["bid_out"] = None
            if abs(x[1] - p["d_fine"]) >= 0.005:
                fixed.append(abs(x[1] - p["d_fine"]) * 1000)
                ff.dbg(f"[Tonkontrolle] {at[i]:.1f}–{at[i + 1]:.1f} s: {p['d_fine'] * 1000:+.0f} → {x[1] * 1000:+.0f} ms "
                       f"({x[4]} sichere Messungen)")
            new.append(q)
    if fixed:
        res["plan"] = new
        log(f"Versatz am Ton kontrolliert ({share * 100:.0f} % sicher): {len(fixed)} Stück(e) um bis zu {max(fixed):.0f} ms "
            "berichtigt.")


NB_FAR = 0.03           # s: ab dieser Abweichung vom Nachbarn wird ein Stück gegengeprüft
NB_MIN = 4.5            # so gut muss der Versatz des Nachbarn am Ton belegt sein,
NB_BETTER = 1.5         # so viel besser als der eigene
NB_CLEAR = 1.15         # und so viel besser als jeder andere im Umkreis (sonst ist es Zufall)
NB_AGREE = 0.9          # Sind sich beide direkten Nachbarn einig, genügt gleichauf: Musik wiederholt sich oft im Takt


def _ask_neighbours(res, sound, log):
    """Stücke, die anders liegen als ihre Nachbarn, am Ton gegenprüfen: Gilt hier doch der Versatz des Nachbarn?

    Läuft immer, auch wenn der Ton nur an wenigen Stellen vergleichbar ist. Gefahrlos ist das, weil nicht frei gesucht wird, sondern
    nur zwischen zwei bekannten Werten entschieden: Ein Zufallstreffer genau beim Nachbarn ist sehr unwahrscheinlich."""
    snd, plan, fixed = LS._Sound(*sound), res["plan"], []

    def score(a, b, ds):
        """Güte je Versatz, über das ganze Stück zusammengezählt."""
        win = min(4.0, b - a)
        ts = np.arange(a, max(a + 0.1, b - win + 0.01), max(1.0, (b - a) / 40))
        lo, hi = min(ds) - 0.5, max(ds) + 0.5
        s = 0
        for t in ts:
            c, l0 = snd.curve(t, win, lo, hi)
            s = s + np.minimum(c, 30)
        s = s / len(ts)
        at = [int(round((d - l0) * LS.SR)) for d in ds]
        out = [float(s[max(0, i - 80):i + 81].max()) for i in at]
        for i in at:
            s[max(0, i - 160):i + 161] = 0
        return out, float(s.max())
    for k, p in enumerate(plan):
        a, b, d = p["start"], p["end"], p["d_fine"]
        if b - a < 2.5 or b - a > 120:
            continue
        near = []
        for step in (-1, 1):
            for j in (k + step, k + 2 * step):
                if 0 <= j < len(plan) and NB_FAR < abs(plan[j]["d_fine"] - d) < 1.0 and not plan[j].get("reorder") \
                        and all(abs(plan[j]["d_fine"] - x) > 0.01 for x in near):
                    near.append(plan[j]["d_fine"])
        if not near or p.get("reorder"):
            continue
        g, other = score(a, b, [d] + near)
        i = int(np.argmax(g[1:]))
        ff.dbg(f"[Nachbarn] {ff.fmt_time(a)}–{ff.fmt_time(b)}: eigener Versatz {d:+.3f} s Güte {g[0]:.1f}, "
               f"Nachbar {near[i]:+.3f} s Güte {g[1 + i]:.1f}, sonst höchstens {other:.1f}")
        both = 0 < k < len(plan) - 1 and all(abs(plan[j]["d_fine"] - near[i]) < 0.02 for j in (k - 1, k + 1))
        if g[1 + i] >= max(NB_MIN, NB_BETTER * g[0], (NB_AGREE if both else NB_CLEAR) * other):
            fixed.append(abs(near[i] - d) * 1000)
            p.update(d_fine=near[i], by_picture=None, by_sound=True)
    if fixed:
        log(f"Ton gegen Bild geprüft: {len(fixed)} Stück(e) liegen wie ihre Nachbarn, um bis zu {max(fixed):.0f} ms berichtigt.")


COPY_SPREAD = 0.010     # s: bis zu so kleine Schwankungen im Versatz sind unhörbar und kein Grund, neu zu kodieren
COPY_EDGE = 0.1         # s: so viel darf am Anfang und Ende fehlen


def _copy_offset(job, da, segs, res, SR):
    """Versatz, wenn sich die Tonspur unverändert übernehmen lässt: gleiches Format, ein Versatz, nichts eingefügt oder verändert. Sonst None."""
    if job.fmt != O.SAME_AS_GERMAN or da["codec"] not in O.COPY_CODECS or job.bitrate or job.boost or job.restore or job.declip or job.dynamics or res["ratio"] != 1 or res.get("lost") \
            or getattr(job, "_de_ts", False) or O.resolve_channels(job.channels, da) != da["channels"] or (job.sample_rate or da["sample_rate"]) != da["sample_rate"]:
        return None
    de = [s for s in segs if s["src"] == "de" and not s.get("alt")]
    if not de or de[0]["a"] > COPY_EDGE or segs[-1]["b"] - de[-1]["b"] > COPY_EDGE or any((s["src"] != "de" or s.get("alt")) and de[0]["b"] < s["b"] < de[-1]["b"] for s in segs):
        return None
    if any(abs(s.get("gain", 0.0)) > 0.05 for s in de):
        return None
    d, w = np.array([s["d"] for s in de]), np.array([s["b"] - s["a"] for s in de])
    mid = float(d[np.argsort(d)][np.searchsorted(np.cumsum(w[np.argsort(d)]), w.sum() / 2)])
    return mid if np.abs(d - mid).max() <= COPY_SPREAD else None


def _check_language(job, da, log, warns, ask):
    """Ist die richtige Tonspur gewählt? Vor der langen Analyse hören, welche Sprache wirklich gesprochen wird."""
    try:
        heard = QL.language(job.de_path, da["rel"], da["duration"], job.whisper_model, job.whisper_device, log)
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 – nur eine Zusatzkontrolle
        ff.dbg(f"[Sprache] Erkennung nicht möglich: {e}")
        return
    if heard:
        log(f"Gesprochen wird {TR.lang_name(heard[0])} ({heard[1] * 100:.0f} % sicher).")
    other = QL.other_language(heard, job.adj_lang)
    if not other:
        return
    msg = f"Die gewählte Tonspur klingt nach {other}, eingestellt ist {AN(job)}."
    log("Achtung: " + msg)
    if ask is not None and not ask(msg + " Vielleicht ist die falsche Spur oder Datei gewählt.\n\nTrotzdem fortfahren?"):
        raise ff.Cancelled()
    warns.append(msg)


def _patch_audio(job, de_info, tracks, tmp, log, T, warns):
    """AVI mit leeren Ton-Blöcken: Ab hier wird die Tonspur mit den Verlusten an ihrem Platz gelesen. Rückgabe: Lücken oder None."""
    if job.project_file:
        with open(job.project_file, encoding="utf-8") as f:
            if not json.load(f).get("patched"):       # ältere Analyse: ihre Zeiten gelten für den zusammengeschobenen Ton
                return None
    first = None
    for k, x in enumerate(tracks):
        h = LS.avi_holes(job.de_path, de_info, x)
        if not h:
            continue
        out = os.path.join(tmp, f"ton_vollstaendig_{k}.flac")
        LS.patch(job.de_path, x, h, out, T.part(0.3, 1.0, "Fehlende Ton-Stücke werden an ihren Platz gesetzt"))
        _use_copy(job.de_path, x["rel"], out)
        if k == 0:
            first = h
            n, total = len(LS.spans(h)), sum(r[1] for r in h["runs"]) * h["step"]
            log(f"Achtung: In der Aufnahme fehlt laufend Ton ({n} Stelle(n), zusammen {total:.1f} s). Die Datei verrät, wo: Jede Lücke "
                "wird an ihren Platz gesetzt und gefüllt.")
            warns.append(f"In der Aufnahme ({AN(job)}) fehlt an {n} Stelle(n) Ton, zusammen {total:.1f} s. Die Lücken sind genau an ihrem Platz "
                         "gefüllt. Ein Wort kann dort abgeschnitten sein.")
    return first


def _known_losses(job, res, sound, holes):
    r = float(res["ratio"])
    sp = LS.spans(holes, r)
    level = LS._loudness(sound[1])
    for a, b in sp:                       # eingesetzte Stille ist kein ruhiger Ton
        level[max(0, int(a * 100) - 2):int(b * 100) + 3] = 1.0
    return dict(steps=len(sp), total=sum(n for _, n in holes["runs"]) * holes["step"] * r, spans=sp, level=level, hop=1 / CT.HZ,
                voice=CT.voice(sound[0]) if job.dialog_check else None)


def _close_losses(job, res, sound, log, T, warns):
    """Fehlt in der anzupassenden Datei laufend Ton (losses.py)? Dann den Verlauf nur am Ton verfolgen.

    Geprüft wird nur, wenn der Ton der Datei merklich kürzer ist als ihr eigenes Bild. Rückgabe True, wenn es so ist – dann
    sind Bereiche und Verluste fertig, und das Bild der Datei darf nichts mehr entscheiden."""
    vE, vG = res.get("vE"), res.get("vG")
    if vE is None or vG is None:
        return False
    lost = float(vG.t[-1]) - res["G_dur"]
    if not LS.MIN_LOST <= lost <= LS.MAX_LOST:
        return False
    d0 = LS.picture_offset(vE, vG, res["E_dur"])
    ff.dbg(f"[Tonverlust] Ton der Datei {lost:.2f} s kürzer als ihr Bild, gemeinsamer Bildversatz: {d0}")
    if d0 is None:
        return False
    found = LS.trace(*sound, d0, lost, T.part(0.5, 0.96, "Fehlender Ton wird gesucht"))
    if not found:
        return False
    res["plan"], res["errors"] = LS.plan_from(found, res["plan"])
    res["edit_mode"] = True
    res["vE"] = res["vG"] = None
    warns[:] = [w for w in warns if "gegenüber der angegebenen Länge" not in w and not w.startswith("Restliche Tempoabweichung")]
    voice = CT.voice(sound[0]) if job.dialog_check else None
    res["lost"] = dict(traced=True, total=found["total"], steps=found["steps"], voice=voice, hop=1 / CT.HZ, level=LS._loudness(sound[1]))
    warns.append(f"In der Aufnahme ({AN(job)}) fehlt immer wieder Ton, an {found['steps']} Stellen zusammen {found['total']:.0f} s. Die neue Spur "
                 "ist nur nach dem Ton ausgerichtet und jede Stelle ausgeglichen. Wo etwas fehlt, kann ein Wort abgeschnitten sein.")
    if found["gaps"]:
        warns.append("Hier gibt es kaum gemeinsame Geräusche, der Ton kann um Zehntelsekunden daneben liegen: "
                     + ", ".join(f"{ff.fmt_time(a, ms=False)}–{ff.fmt_time(b, ms=False)}" for a, b in found["gaps"]) + ".")
    log(f"Achtung: In der Aufnahme fehlt laufend Ton ({found['steps']} Stellen, zusammen {found['total']:.1f} s). "
        "Ihr Bild taugt deshalb nicht als Maß, ausgerichtet wird nur nach dem Ton.")
    return True


def _follow_sound(res, sound, log, T):
    """Versatz durchgehend am Ton verfolgen (track.py), auch wenn er gleichmäßig wandert und zurückspringt.
    Rückgabe True, wenn der Ton wandert und genug sichere Messungen da sind – dann ersetzt das Ergebnis die einzelnen Messpunkte."""
    from . import track as TK
    plan = res["plan"]
    T.update(0.96, "Tonverlauf wird verfolgt")
    meas = TK.measure(*sound, [(p["start"], p["end"], p["d"]) for p in plan])
    slope = TK.find_slope(meas)
    if not slope:           # kein Wandern: die einzelnen Messpunkte sind genauer und erkennen auch Empfangsfehler
        ff.dbg("[Tonverlauf] Ton wandert nicht")
        return False
    lines = [TK.follow(m, slope, p["d"]) if m is not None else [] for m, p in zip(meas, plan)]
    total = sum(p["end"] - p["start"] for p in plan) or 1.0
    share = sum(x["b"] - x["a"] for ls in lines for x in ls if x["sure"]) / total
    ff.dbg(f"[Tonverlauf] Steigung {slope * 1e6:+.0f} ppm, sicher verfolgt {share * 100:.0f} % der Zeit")
    if share < SOUND_SHARE:
        return False
    new, resets = [], 0
    for p, ls in zip(plan, lines):
        good = []
        for x in ls:
            if not x["sure"]:
                continue
            if good and abs(TK.at(good[-1], x["t0"]) - x["d0"]) < 0.008:        # dieselbe Linie geht weiter
                good[-1].update(b=x["b"], last=x["last"], n=good[-1]["n"] + x["n"])
            else:
                good.append(dict(x))
        if not good:
            new.append(dict(p, anchors=[]))
            continue
        # weit weg von jeder sicheren Messung: mittlerer Wert statt einer Linie, die davonläuft
        mid = float(np.median([TK.at(x, t) for x in good for t in np.arange(x["first"], x["last"] + 1, 5.0)]))
        parts = []                      # (von, bis, Linie oder None)
        pos = p["start"]
        for i, x in enumerate(good):
            a, b = x["first"] - TK.WIN / 2, x["last"] + TK.WIN / 2
            nxt = good[i + 1]["first"] - TK.WIN / 2 if i + 1 < len(good) else p["end"]
            if a - pos > SOUND_FAR:
                parts.append((pos, a - SOUND_FAR, None))
                pos = a - SOUND_FAR
            if nxt - b > (2 if i + 1 < len(good) else 1) * SOUND_FAR:
                end = b + SOUND_FAR
            elif i + 1 < len(good):     # Rücksprung: dort, wo die Verfolgung ihn sieht, aber zwischen den Messungen
                end = float(np.clip(good[i + 1]["a"], min(b, nxt), max(b, nxt)))
            else:
                end = p["end"]
            end = min(max(end, pos), p["end"])
            parts.append((pos, end, x))
            pos = end
        if p["end"] - pos > 1e-6:
            parts.append((pos, p["end"], None))
        pieces = []
        for a, b, x in parts:
            if b - a < 1e-3:
                continue
            k = max(1, int(np.ceil(abs(slope) * (b - a) / SOUND_STEP))) if x is not None else 1
            for u, v in zip(np.linspace(a, b, k + 1), np.linspace(a, b, k + 1)[1:]):
                pieces.append([float(u), float(v), mid if x is None else TK.at(x, (u + v) / 2), 0 if x is None else x["n"]])
        for i in range(1, len(pieces)):
            c, room = pieces[i][0], 0.3 * min(pieces[i][1] - pieces[i][0], pieces[i - 1][1] - pieces[i - 1][0])
            w = min(1.5, room)
            c = _quiet_cut(res, c - w, c + w, pieces[i - 1][2], pieces[i][2], c)
            pieces[i - 1][1] = pieces[i][0] = c
        for i, (a, b, d, n) in enumerate(pieces):
            q = dict(p, start=p["start"] if i == 0 else a, end=p["end"] if i == len(pieces) - 1 else b, d_fine=d,
                     anchors=[], n_anchor=n, by_sound=True)
            if i:
                q.update(kind_in="soft", pure_in=True, err=None)
                resets += abs(d - pieces[i - 1][2]) > 1.5 * SOUND_STEP
            if i < len(pieces) - 1:
                q["bid_out"] = None
            new.append(q)
            ff.dbg(f"[Tonverlauf] {q['start']:.1f}–{q['end']:.1f} s: Versatz {d * 1000:+.0f} ms, {n} sichere Messungen")
    res["plan"] = new
    vG = res.get("vG")
    if vG is not None:
        vG.loose = 0.24             # der Ton wandert gegen das Bild: Bildkontrolle entsprechend großzügig
    log(f"Versatz am Ton verfolgt ({share * 100:.0f} % sicher): "
        + f"Ton wandert um {slope * 1000:+.2f} ms je Sekunde, "
        + f"{resets} Rücksprung/-sprünge ausgeglichen.")
    return True


FOLLOW_TOL = 0.045     # s: das Bild ist nur auf etwa ein Einzelbild genau – kleinere Abweichungen ändern nichts
FOLLOW_MIN = 0.4       # so gut muss die Bewegung im Bild passen, damit der Versatz daraus gilt


def _follow_picture(res, log):
    """Wo der Ton keine Feinmessung hergibt (andere Sprecher, altes Band), den Versatz laufend am Bild nachführen.

    Alte Kopien verlieren an Klebestellen immer wieder zwei, drei Bilder samt Ton. Im Ton allein ist das oft nicht zu
    sehen, im Bild sehr wohl. Der feste Abstand zwischen Ton und Bild der Datei wird vorher bestimmt: aus den guten
    Ton-Messpunkten, sonst aus dem bisherigen Abgleich."""
    vE, vG = res.get("vE"), res.get("vG")
    if vE is None or vG is None:
        return
    plan = res["plan"]
    todo, by_ear, by_plan = [], [], []
    for k, p in enumerate(plan):
        # über den ganzen ursprünglichen Bereich urteilen: nach einem Tonsprung aufgeteilte Stücke teilen die Messpunkte
        an = [a for a in p.get("anchors", []) if a[1] is not None]
        good = [a for a in an if a[2] and a[2] > 7 and abs(a[1] - p["d"]) < p.get("tol", 0.045)]
        track = [x for x in VID.track_offset(vE, vG, p["start"], p["end"], p["d_fine"]) if x[3] >= FOLLOW_MIN]
        for a, b, d, _ in track:
            by_plan.append((p["d_fine"] - d, b - a))
            by_ear += [x[1] - d for x in good if a <= x[0] < b - ANCHOR]
        if track and not (len(good) >= 2 and len(good) >= 0.5 * len(an)):       # sonst bleibt der Ton maßgebend
            todo.append((k, track))
    if not todo:
        return
    if len(by_ear) >= 5:
        av = float(np.median(by_ear))
    else:
        by_plan.sort()
        w = np.cumsum([x[1] for x in by_plan])
        av = by_plan[int(np.searchsorted(w, w[-1] / 2))][0]
    new, n_steps, moved = [], 0, []
    todo = dict(todo)
    for k, p in enumerate(plan):
        track = todo.get(k)
        if not track:
            new.append(p)
            continue
        def level(a, b, d):
            """Versatz des Tons: Bild + fester Abstand; genauer, wenn ein Ton-Messpunkt im Stück das bestätigt."""
            ear = [x[1] for x in p.get("anchors", []) if x[1] is not None and x[2] and x[2] > 7
                   and a <= x[0] < b - ANCHOR and abs(x[1] - d - av) < FOLLOW_TOL]
            if ear:
                return float(np.median(ear))
            return p["d_fine"] if abs(d + av - p["d_fine"]) < FOLLOW_TOL else d + av
        track = [(a, b, level(a, b, d), c) for a, b, d, c in track]
        joined = track[:1]
        for x in track[1:]:                     # gleicher Wert wie davor: kein Sprung
            if abs(x[2] - joined[-1][2]) < 0.005:
                joined[-1] = (joined[-1][0], x[1], joined[-1][2], min(joined[-1][3], x[3]))
            else:
                joined.append(x)
        track = joined
        # unsichere Abschnitte dazwischen übernehmen den Wert davor
        cuts = [_quiet_cut(res, x[0] - 0.7, x[0] + 0.7, track[i][2], x[2], x[0]) for i, x in enumerate(track[1:])]
        for i, (_, _, d, c) in enumerate(track):
            q = dict(p, d_fine=d, by_picture=True)
            q["start"] = p["start"] if i == 0 else cuts[i - 1]
            q["end"] = p["end"] if i == len(track) - 1 else cuts[i]
            if i:
                q.update(kind_in="soft", pure_in=True, err=None)
                n_steps += 1
            if i < len(track) - 1:
                q["bid_out"] = None
            moved.append(abs(q["d_fine"] - p["d_fine"]) * 1000)
            ff.dbg(f"[Nachführung] Bereich {k}: {q['start']:.1f}–{q['end']:.1f} s: {p['d_fine'] * 1000:+.0f} → "
                   f"{q['d_fine'] * 1000:+.0f} ms, Bewegung passt zu {c * 100:.0f} %")
            new.append(q)
    res["plan"] = new
    if max(moved) < 1:
        return
    log(f"Versatz am Bild nachgeführt: {len(todo)} Bereich(e), {n_steps} kleine(r) Sprung/Sprünge gefunden, "
        f"Korrektur bis {max(moved):.0f} ms (Ton liegt {av * 1000:+.0f} ms gegen das Bild der Datei).")


# ---------------------------------------------------------------------------
# Schnittliste
# ---------------------------------------------------------------------------
QUIET_DB = -50.0   # Referenz gilt hier als still (dann darf eine Lücke still bleiben)
SOFT_MAX = 0.2     # s: so kleine Ton-Sprünge ohne Bild-Schnitt werden ohne Referenz-Ton überbrückt


def ref_quiet(res, a, b, pad=0.15):
    """Ist die Referenz im Bereich a..b (± pad) still? Ohne Pegeldaten: nein (sicherer: Referenz-Ton)."""
    eE = res.get("envE")
    if eE is None or not len(eE):
        return False
    i0 = max(0, int((a - pad) * ENV_HZ))
    i1 = min(len(eE), int(np.ceil((b + pad) * ENV_HZ)) + 1)
    return i1 > i0 and float(np.max(eE[i0:i1])) < QUIET_DB


def _segments_sec(res, err_mode="keep"):
    """Schnittliste in Sekunden (Zeitachse der Referenz-Spur).
    Eine Lücke wird nie einfach mit Stille gefüllt – außer die Referenz ist an der Stelle selbst still."""
    plan = res["plan"]
    if res.get("edit_mode"):
        err_mode = "bridge"     # keine TV-Aufnahme: fehlende Stücke kommen aus der Referenz
    E_dur = res["E_dur"]
    # reine Einfügungen exakt schließen (deutsche Spur läuft lückenlos weiter)
    for k in range(1, len(plan)):
        A_, B_ = plan[k - 1], plan[k]
        if B_.get("kind_in") == "loss":
            B_["start"] = A_["end"] + max(0.0, A_["d_fine"] - B_["d_fine"])
        elif B_.get("kind_in") == "gain":
            B_["start"] = A_["end"]
        elif B_.get("kind_in") == "soft":
            B_["start"] = A_["end"]          # kein Bild-Schnitt: deutsche Spur läuft nahtlos weiter
        elif B_.get("pure_in"):
            if B_.get("kind_in") == "insert":
                B_["start"] = A_["end"] + max(0.0, A_["d_fine"] - B_["d_fine"])
            else:
                B_["start"] = A_["end"]
    segs = []
    t = 0.0
    for k, p in enumerate(plan):
        st = max(p["start"], t)
        if st > t + 1e-6:
            key = "pre" if k == 0 else plan[k - 1]["bid_out"]
            if p.get("kind_in") == "loss":
                err = p["err"]
                if res.get("edit_mode") and st - t <= SOFT_MAX and segs and segs[-1]["src"] == "de":
                    # kleiner Aussetzer der Datei (kein Schnitt): deutsche Spur kurz weiterführen statt
                    # Referenz-Ton einzusetzen (wiederholt höchstens ein paar Millisekunden, weich überblendet)
                    segs[-1]["b"] = st
                    p["xf_in"] = 0.03
                    err["action"] = "überbrückt (deutsche Spur kurz weitergeführt, kein Referenz-Ton)"
                    st = t = segs[-1]["b"]
                elif err_mode == "keep" and ref_quiet(res, t, st):
                    segs.append(dict(src="sil", a=t, b=st, key=key, keep_short=True, err=err))
                    err["action"] = "übernommen (Referenz ist hier auch still)"
                elif err_mode == "keep":
                    # Fehler übernehmen, aber die fehlenden Millisekunden nicht stumm lassen
                    segs.append(dict(src="en", a=t, b=st, key=key, keep_short=True, glitch=True, err=err, xf=0.01))
                    err["action"] = "übernommen, Lücke mit Referenz-Ton gefüllt (keine Stille)"
                elif err_mode == "smooth" and st - t <= 0.08:
                    mid = (t + st) / 2         # Lücke durch weiche Überblendung schließen
                    if segs:
                        segs[-1]["b"] = mid
                    st = mid
                    p["xf_in"] = (st - t) * 2 + 0.03
                else:
                    segs.append(dict(src="en", a=t, b=st, key=key, keep_short=True, glitch=True, err=err,
                                     xf=0.01 if err_mode == "bridge" else 0.03))
            else:
                segs.append(dict(src="en", a=t, b=st, key=key))
        if p["end"] > st:
            segs.append(dict(src="de", a=st, b=p["end"], d=p["d_fine"], run=k, pid=p["pid"], bid=p["bid_out"],
                             reorder=p.get("reorder", False)))
            if p.get("kind_in") in ("soft", "loss", "gain"):
                segs[-1]["soft_in"] = True            # kein Bild-Schnitt davor (nur Ton-Sprung)
                segs[-1].setdefault("xf", 0.03)
            if p.get("xf_in"):
                segs[-1]["xf"] = p["xf_in"]
            elif p.get("kind_in") == "gain":
                segs[-1]["xf"] = 0.02
            t = p["end"]
    if t < E_dur - 1e-4:
        segs.append(dict(src="en", a=t, b=E_dur, key="post"))
    # Aussetzer/Knackser ohne Zeitverlust: durch Referenz ersetzen (außer "übernehmen")
    if err_mode != "keep":
        for g in [e for e in res.get("errors", []) if e["type"] in ("dropout", "click")]:
            pad = 0.02 if err_mode == "bridge" else 0.03
            a, b = g["at"] - pad, g["end"] + pad
            for i, sg in enumerate(segs):
                if sg["src"] == "de" and sg["a"] + 0.05 < a and b < sg["b"] - 0.05:
                    left = dict(sg, b=a)
                    right = dict(sg, a=b)
                    right.pop("xf", None)
                    patch = dict(src="en", a=a, b=b, key=sg["bid"], glitch=True, keep_short=True, err=g,
                                 xf=0.01 if err_mode == "bridge" else 0.03)
                    right["xf"] = patch["xf"]
                    segs[i:i + 1] = [left, patch, right]
                    g["action"] = "Referenz eingesetzt" if err_mode == "bridge" else "geglättet"
                    break
    return segs


def _loud_diffs(res):
    diffs = {}
    for (kind, key, side), (le, lg) in res.get("loud", {}).items():
        if le is not None and lg is not None:
            diffs.setdefault(key, []).append(lg - le)
    alld = [v for vs in diffs.values() for v in vs]
    return diffs, (float(np.median(alld)) if alld else 0.0)


GAIN_MAX = 24.0       # höchstens so viel wird ein eingefügtes Stück lauter/leiser gemacht
ACTIVE_DB = -55.0     # leiser zählt beim Pegelvergleich nicht (Stille, Rauschen)


def _env_diff(res, t0, t1, d):
    """Pegelunterschied anzupassende − Referenz (dB) in t0..t1 bei Versatz d: Median über alle 0,1-s-Schritte, in
    denen beide Spuren hörbar sind. Robust gegen kurze Unterschiede in Musik/Effekten. -> (Wert, Anzahl) oder None"""
    eE, eG = res.get("envE"), res.get("envG")
    if eE is None or eG is None or t1 - t0 < 0.5:
        return None
    i = np.arange(max(0, int(t0 * ENV_HZ)), int(t1 * ENV_HZ))
    j = i + int(round(d * ENV_HZ))
    ok = (i < len(eE)) & (j >= 0) & (j < len(eG))
    i, j = i[ok], j[ok]
    if not len(i):
        return None
    a, b = eE[i], eG[j]
    act = (a > ACTIVE_DB) & (b > ACTIVE_DB)
    if act.sum() < 15:
        return None
    return float(np.median(b[act] - a[act])), int(act.sum())


def global_gain(res):
    """Grundunterschied der Lautstärke über den ganzen Film (alle übernommenen Abschnitte)."""
    if "gain_global" in res:
        return res["gain_global"]
    vals = []
    for s in res.get("base") or []:
        if s["src"] == "de" and s["b"] - s["a"] > 5:
            r = _env_diff(res, s["a"], s["b"], s["d"])
            if r:
                vals += [r[0]] * min(50, r[1] // 10)
    g = float(np.median(vals)) if vals else None
    if g is None:
        diffs, glob = _loud_diffs(res)
        g = glob
    res["gain_global"] = g
    ff.dbg(f"[Lautheit] Grundunterschied anzupassende − Referenz: {g:+.1f} dB")
    return g


def seg_gain(res, segs, i):
    """Pegel für ein eingefügtes Referenz-Stück: so laut wie die anzupassende Spur direkt davor und danach
    (je bis 30 s, Median über hörbare Stellen). Ohne Messung: Grundunterschied des Films."""
    s = segs[i]
    vals = []
    prv = next((segs[k] for k in range(i - 1, -1, -1) if segs[k]["src"] == "de"), None)
    nxt = next((segs[k] for k in range(i + 1, len(segs)) if segs[k]["src"] == "de"), None)
    if prv is not None:
        r = _env_diff(res, max(prv["a"], s["a"] - 30), s["a"], prv["d"])
        if r:
            vals.append(r)
    if nxt is not None:
        r = _env_diff(res, s["b"], min(nxt["b"], s["b"] + 30), nxt["d"])
        if r:
            vals.append(r)
    gg = global_gain(res)
    if len(vals) == 2 and abs(vals[0][0] - vals[1][0]) > 6:
        # vor und nach der Stelle sehr verschieden (andere Abmischung auf einer Seite):
        # die Seite nehmen, die zum Grundunterschied des Films passt
        vals = [min(vals, key=lambda v: abs(v[0] - gg))] if gg is not None else vals
    if vals:
        g = float(np.average([v for v, n in vals], weights=[n for v, n in vals]))
        # Unplausibel weit weg vom ganzen Film – aber nur, wenn wenig gemessen wurde: Die Lautstärke alter Aufnahmen
        # schwankt über den Film stark, und Einschübe müssen zu ihrer direkten Umgebung passen
        if gg is not None and abs(g - gg) > 10 and sum(n for _, n in vals) < 100:
            ff.dbg(f"[Lautheit] {ff.fmt_time(s['a'])}: Messung {g:+.1f} dB unplausibel – Grundunterschied "
                   f"{gg:+.1f} dB")
            g = gg
    else:
        g = gg if gg is not None else 0.0
    return max(-GAIN_MAX, min(GAIN_MAX, g))


def _finalize(segs, res, SR, xfade_ms, extra_gain, use_loud):
    """Samplegenau machen, zu kurze Stücke zusammenlegen, Pegel festlegen."""
    diffs, glob = _loud_diffs(res)
    xmin = xfade_ms / 1000
    for s in segs:
        s.setdefault("xf", xmin)
        s["n0"] = int(round(s["a"] * SR))
        s["n1"] = int(round(s["b"] * SR))
    out = []
    for s in segs:
        minlen = int((s["xf"] + 0.03) * SR) + 2
        if s["n1"] - s["n0"] < minlen and out and not s.get("keep_short") and not out[-1].get("keep_short"):
            out[-1]["n1"] = s["n1"]
            out[-1]["b"] = s["b"]
        else:
            out.append(s)
    if len(out) > 1 and out[0]["n1"] - out[0]["n0"] < int(0.05 * SR):
        out[1]["n0"], out[1]["a"] = 0, 0.0
        out.pop(0)
    # Überblendung darf nicht länger als die halbe Länge der Nachbarn sein
    for i, s in enumerate(out):
        if i == 0:
            s["xf"] = 0.0
            continue
        lim = min(out[i - 1]["n1"] - out[i - 1]["n0"], s["n1"] - s["n0"]) / SR
        s["xf"] = max(0.0, min(s["xf"], lim * 0.9))
    for i, s in enumerate(out):
        if s["src"] == "sil":
            s["src0"], s["gain"] = s["n0"], 0.0
            ff.dbg(f"[Schnittliste] STILLE {ff.fmt_time(s['a'])}–{ff.fmt_time(s['b'])} (Empfangsfehler übernommen)")
            continue
        if s["src"] == "de":
            s["src0"] = int(round((s["a"] + s["d"]) * SR))
            s["gain"] = 0.0
            ff.dbg(f"[Schnittliste] DE {ff.fmt_time(s['a'])}–{ff.fmt_time(s['b'])}  Samples {s['n0']}–{s['n1']}  "
                   f"Quelle ab {s['src0']} (Versatz {s['d'] * 1000:+.3f} ms)  Überblendung {s['xf'] * 1000:.0f} ms")
        else:
            s["src0"] = s["n0"]
            g = 0.0
            if use_loud:
                g = seg_gain(res, out, i)
            s["gain"] = g + extra_gain
            ff.dbg(f"[Schnittliste] EN {ff.fmt_time(s['a'])}–{ff.fmt_time(s['b'])}  Samples {s['n0']}–{s['n1']}  "
                   f"Pegel {s['gain']:+.2f} dB  Überblendung {s['xf'] * 1000:.0f} ms"
                   + ("  (Brücke)" if s.get("bridge") else ""))
    return out


# ---------------------------------------------------------------------------
# Übergänge in Sprechpausen
# ---------------------------------------------------------------------------
def _clear(iv, t):
    """Abstand von t zur nächsten Sprache (0 = mitten in Sprache)."""
    d = 10.0
    for s, e in iv:
        if s <= t <= e:
            return 0.0
        d = min(d, abs(t - s), abs(t - e))
    return d


def _best_cut(lo, hi, t0, ivG, ivE):
    """Bester Schnittpunkt in [lo, hi] – möglichst in einer Pause beider Sprachen, nah an t0."""
    if hi < lo:
        lo = hi = t0
    grid = np.unique(np.concatenate([np.arange(lo, hi + 1e-9, 0.01), [t0]]))
    best = None
    for t in grid:
        cg, ce = _clear(ivG, t), _clear(ivE, t)
        c = (10 if cg == 0 else 0) + (5 if ce == 0 else 0) + 0.5 * abs(t - t0) \
            - min(cg, 0.15) - 0.5 * min(ce, 0.15)
        if best is None or c < best[1]:
            best = (float(t), c, cg, ce)
    return best


def _xf_for(cg, ce, xmin):
    cl = min(cg, ce)
    if cg == 0:
        return 0.2                     # mitten in deutscher Sprache: weich überblenden
    return float(np.clip(1.6 * cl, xmin, 0.12))


class _NoTracker:
    def begin(self, *a, **k):
        pass

    def update(self, *a, **k):
        pass

    def part(self, *a, **k):
        return lambda *x: None


def _merge_windows(win, ids):
    """Fenster derselben Spur mit gleichem Versatz, die sich überschneiden, zusammen erkennen (spart Zeit)."""
    order = sorted(ids, key=lambda k: (win[k]["which"], round(win[k].get("d", 0.0), 3), win[k]["t0"]))
    groups = []
    for k in order:
        w = win[k]
        if groups:
            g0 = win[groups[-1][0]]
            end = max(win[x]["t1"] for x in groups[-1])
            if g0["which"] == w["which"] and abs(g0.get("d", 0.0) - w.get("d", 0.0)) < 1e-3 and \
                    w["t0"] <= end and "audio" in w and all("audio" in win[x] for x in groups[-1]):
                groups[-1].append(k)
                continue
        groups.append([k])
    return groups


def _group_audio(win, grp):
    """Ton einer Fenstergruppe (16 kHz) lückenlos zusammensetzen."""
    if len(grp) == 1:
        w = win[grp[0]]
        return w["audio"], w["t0"], w["t1"]
    t0 = min(win[k]["t0"] for k in grp)
    t1 = max(win[k]["t1"] for k in grp)
    out = np.zeros(int(round((t1 - t0) * SP.SR16)) + 1, np.float32)
    for k in grp:
        w = win[k]
        i0 = int(round((w["t0"] - t0) * SP.SR16))
        a = w["audio"][: max(0, len(out) - i0)]
        out[i0:i0 + len(a)] = a
    return out, t0, t1


def _speech_masks(job, res, log, T, warns):
    """Spracherkennung in den Fenstern um die Übergänge (einmal; Ergebnis in res["masks"])."""
    T.begin("speech", "Spracherkennung wird vorbereitet")
    win = res.get("speech_win", {})
    model = None
    use_w = SP.whisper_available()
    if use_w:
        try:
            T.update(0.0, "Whisper-Modell wird geladen (beim ersten Mal Download)")
            model = SP.get_model(job.whisper_model, log, job.whisper_device,
                                  progress=lambda f, t: T.update(0.3 * f, t))
        except ff.Cancelled:
            raise
        except Exception as e:
            warns.append(f"Whisper-Modell konnte nicht geladen werden ({e}) – nur einfache Pausenerkennung.")
    else:
        warns.append("Spracherkennung (faster-whisper) ist nicht installiert – nur einfache Pausenerkennung.")
    masks = {}
    ids = [w for w in win if w[0] != "sa"]
    groups = _merge_windows(win, ids)
    n_skip = 0
    for n, grp in enumerate(groups):
        w = win[grp[0]]
        which = w["which"]
        T.update(0.3 + 0.7 * n / max(1, len(groups)), f"Übergang {n + 1} von {len(groups)}: "
                                       f"{AN(job) if which == 'de' else RN(job)} wird erkannt")
        audio, t0, t1 = _group_audio(win, grp)
        lang = job.adj_lang if which == "de" else job.ref_lang
        if model is not None and not SP.has_speech(audio):
            iv, words = [], []                       # still: Whisper würde hier nur Sätze erfinden
            n_skip += 1
        else:
            iv, words = SP.speech_mask(audio, lang, model)
        ff.dbg(f"[Sprache] Fenster {', '.join(str(g) for g in grp)} ({which}) {ff.fmt_time(t0)}–{ff.fmt_time(t1)}: "
               + (" ".join(t for s_, e_, t, p_ in words).strip()[:300] if words else "(still)" if not iv else ""))
        for wid in grp:
            masks[wid] = [(s + t0, e + t0) for s, e in iv]
            win[wid]["words"] = [(s + t0, e + t0, t) for s, e, t, p in words]
    if groups:
        ff.dbg(f"[Sprache] {len(ids)} Fenster in {len(groups)} Durchgängen erkannt, {n_skip} still übersprungen")
    res["masks"] = masks
    T.update(1.0)


def _speech_transitions(job, res, segs, log, T, warns):
    """Verschiebt die Grenzen der englischen Stellen in Sprechpausen (Spracherkennung nur beim ersten Mal)."""
    T = T or _NoTracker()
    if res.get("masks") is None:
        _speech_masks(job, res, log, T, warns)
    masks = res["masks"]
    ext = max(0.0, float(job.speech_ext_s))
    xmin = job.xfade_ms / 1000
    info = []
    segs = list(segs)
    i = 0
    while i < len(segs):
        s = segs[i]
        prev = segs[i - 1] if i > 0 else None
        nxt = segs[i + 1] if i + 1 < len(segs) else None
        if s["src"] == "en" and (not s.get("glitch") or (res.get("edit_mode") and s["b"] - s["a"] > 0.25)):
            # ohne TV-Aufnahme auch echte Lücken (fehlende Stücke) in Sprechpausen legen – nie mitten im Satz
            key = s["key"]
            if prev is not None and prev["src"] == "de":
                ivG, ivE = masks.get(("deA", key)), masks.get(("enA", key))
                if ivG is not None or ivE is not None:
                    t, c, cg, ce = _best_cut(max(prev["a"] + 0.5, s["a"] - ext), s["a"], s["a"], ivG or [], ivE or [])
                    info.append(dict(at=t, moved=t - s["a"], de_speech=cg == 0, en_speech=ce == 0, kind="Start"))
                    ff.dbg(f"[Übergang] Start Englisch: {ff.fmt_time(s['a'])} → {ff.fmt_time(t)} "
                           f"(Kosten {c:.2f}, Abstand dt. Sprache {cg * 1000:.0f} ms, engl. {ce * 1000:.0f} ms)")
                    prev["b"] = s["a"] = t
                    s["xf"] = _xf_for(cg, ce, xmin)
                    s["moved_in"] = info[-1]
            if nxt is not None and nxt["src"] == "de":
                ivG, ivE = masks.get(("deB", key)), masks.get(("enB", key))
                if ivG is not None or ivE is not None:
                    t, c, cg, ce = _best_cut(s["b"], min(nxt["b"] - 0.5, s["b"] + ext), s["b"], ivG or [], ivE or [])
                    info.append(dict(at=t, moved=t - s["b"], de_speech=cg == 0, en_speech=ce == 0, kind="Ende"))
                    ff.dbg(f"[Übergang] Ende Englisch: {ff.fmt_time(s['b'])} → {ff.fmt_time(t)} "
                           f"(Kosten {c:.2f}, Abstand dt. Sprache {cg * 1000:.0f} ms, engl. {ce * 1000:.0f} ms)")
                    s["b"] = nxt["a"] = t
                    nxt["xf"] = _xf_for(cg, ce, xmin)
                    s["moved_out"] = info[-1]
        elif s["src"] == "de" and nxt is not None and nxt["src"] == "de" \
                and (nxt.get("soft_in") or abs(nxt["d"] - s["d"]) <= SOFT_MAX):
            # nur ein kleiner Ton-Sprung: nie eine Brücke mit Referenz-Ton (sekundenlang für ein paar Millisekunden)
            nxt["xf"] = max(nxt.get("xf", xmin), 0.03)
        elif s["src"] == "de" and nxt is not None and nxt["src"] == "de" and abs(nxt["a"] - s["b"]) < 1e-6 \
                and s.get("bid") is not None:
            # deutsche Szene entfernt: Schnitt Deutsch -> Deutsch
            k = s["bid"]
            c0 = s["b"]
            ivA, ivB = masks.get(("deA", k)), masks.get(("deB", k))
            ivE = (masks.get(("enA", k)) or []) + (masks.get(("enB", k)) or [])
            if res.get("vE") is not None:
                # Der Schnitt sitzt am Bild; Referenz-Ton würde hier nur vorhandenen Ton überdecken
                nxt["xf"] = max(nxt.get("xf", xmin), 0.08)
            elif ivA is not None and ivB is not None:
                inA, inB = _clear(ivA, c0 - 0.02) == 0, _clear(ivB, c0 + 0.02) == 0
                if inA or inB:
                    t1, c1, g1, e1 = _best_cut(max(s["a"] + 0.5, c0 - ext), c0, c0, ivA, ivE)
                    t2, c2, g2, e2 = _best_cut(c0, min(nxt["b"] - 0.5, c0 + ext), c0, ivB, ivE)
                    if c1 + c2 < 9 and t2 - t1 > 0.05:
                        br = dict(src="en", a=t1, b=t2, key=k, bridge=True, xf=_xf_for(g1, e1, xmin))
                        s["b"] = t1
                        nxt["a"] = t2
                        nxt["xf"] = _xf_for(g2, e2, xmin)
                        segs.insert(i + 1, br)
                        info.append(dict(at=t1, moved=t1 - c0, de_speech=g1 == 0, en_speech=e1 == 0,
                                         kind="Brücke"))
                        log(f"  Schnitt bei {ff.fmt_time(c0)} lag mitten in Sprache ({AN(job)}) – Brücke ({RN(job)}) "
                            f"{ff.fmt_time(t1)} – {ff.fmt_time(t2)} eingesetzt.")
                        i += 2
                        continue
                    nxt["xf"] = 0.2
                else:
                    nxt["xf"] = _xf_for(min(_clear(ivA, c0), _clear(ivB, c0)), 10, xmin)
        i += 1
    moved = [x for x in info if abs(x["moved"]) > 0.005]
    bad = [x for x in info if x["de_speech"]]
    log(f"Übergänge: {len(info)} geprüft, {len(moved)} in eine Sprechpause verschoben"
        + (f", {len(bad)} liegen weiter mitten in Sprache ({AN(job)}, weich überblendet)." if bad else "."))
    for x in bad:
        warns.append(f"Übergang bei {ff.fmt_time(x['at'])} liegt mitten in Sprache ({AN(job)}) "
                     f"(keine Pause innerhalb ±{ext:.1f} s gefunden) – bitte anhören.")
    res["transitions"] = info
    return segs


# ---------------------------------------------------------------------------
# Untertitel automatisch (Whisper + Übersetzung)
# ---------------------------------------------------------------------------
def _gather_en(win, a, b):
    """Englischen Ton (16 kHz) für [a, b] aus den gelesenen Ausschnitten zusammensetzen."""
    n = int((b - a) * SP.SR16)
    out = np.zeros(n, np.float32)
    cov = np.zeros(n, bool)
    for wid, w in win.items():
        if w["which"] != "en" or "audio" not in w:
            continue
        s0 = int(round((w["t0"] - a) * SP.SR16))
        lo, hi = max(0, s0), min(n, s0 + len(w["audio"]))
        if hi > lo:
            out[lo:hi] = w["audio"][lo - s0:hi - s0]
            cov[lo:hi] = True
    return out, (cov.mean() if n else 0.0)


def _wrap(text, width=42):
    words = text.split()
    if len(text) <= width:
        return text
    best = None
    for k in range(1, len(words)):
        l1, l2 = " ".join(words[:k]), " ".join(words[k:])
        sc = max(len(l1), len(l2))
        if best is None or sc < best[0]:
            best = (sc, l1 + "\n" + l2)
    return best[1] if best else text


def _make_cues(words):
    cues, cur = [], []
    for w in words:
        if cur:
            text = "".join(x[2] for x in cur).strip()
            gap = w[0] - cur[-1][1]
            if len(text) + len(w[2]) > 84 or w[1] - cur[0][0] > 6.0 or gap > 0.7 or \
                    (text[-1:] in ".?!" and len(text) > 25):
                cues.append(cur)
                cur = []
        cur.append(w)
    if cur:
        cues.append(cur)
    out = []
    for i, c in enumerate(cues):
        a, b = c[0][0], c[-1][1] + 0.3
        nxt = cues[i + 1][0][0] if i + 1 < len(cues) else None
        b = max(b, a + 1.0)
        if nxt is not None:
            b = min(b, nxt - 0.05)
        out.append([a, max(b, a + 0.3), "".join(x[2] for x in c).strip()])
    return out


def _auto_subs(job, res, segs, log, T, warns):
    """Liefert {sprachcode: [(start, ende, text)]} in Zeit der englischen Spur."""
    T.begin("subs", "Spracherkennung wird vorbereitet")
    if not SP.whisper_available():
        warns.append("Untertitel konnten nicht erstellt werden: faster-whisper ist nicht installiert.")
        return {}
    T.update(0.0, "Whisper-Modell wird geladen (beim ersten Mal Download)")
    model = SP.get_model(job.whisper_model, log, job.whisper_device,
                         progress=lambda f, t: T.update(0.2 * f, t))
    win = res.get("speech_win", {})
    ins = [s for s in segs if s["src"] == "en"]
    cues = []
    for n, s in enumerate(ins):
        T.update(0.2 + 0.55 * n / max(1, len(ins)), f"Eingefügte Stelle {n + 1} von {len(ins)} wird erkannt")
        a0, a1 = max(0.0, s["a"] - 1.0), s["b"] + 1.0
        audio, cov = _gather_en(win, a0, a1)
        if cov < 0.9:
            warns.append(f"Untertitel: Referenz-Ton bei {ff.fmt_time(s['a'])} nicht vollständig verfügbar.")
        words = SP.transcribe_words(model, audio, job.ref_lang,
                                    progress=lambda f, n=n: T.update(0.2 + 0.55 * (n + f) / max(1, len(ins))))
        words = [(a0 + ws, a0 + we, w) for ws, we, w, p in words if s["a"] - 0.05 <= a0 + (ws + we) / 2 <= s["b"]]
        cues += _make_cues(words)
    log(f"Spracherkennung: {len(cues)} Untertitel-Zeilen für die eingefügten Stellen ({RN(job)}).")
    for c in cues:
        ff.dbg(f"[Untertitel] {ff.fmt_time(c[0])} → {ff.fmt_time(c[1])}: {c[2]}")
    result = {}
    langs = list(job.subs_langs) or [job.adj_lang]
    for n, lang in enumerate(langs):
        T.update(0.75 + 0.25 * n / len(langs), f"Übersetzung nach {TR.lang_name(lang)}")
        try:
            texts, service = TR.translate([c[2] for c in cues], lang, job.deepl_key, log, source=job.ref_lang,
                                          progress=lambda t, n=n: T.update(0.75 + 0.25 * n / len(langs), t))
            result[lang] = [(c[0], c[1], _wrap(t)) for c, t in zip(cues, texts)]
            for c, t in zip(cues, texts):
                ff.dbg(f"[Übersetzung {lang}] {c[2]}  ⇒  {t}")
            log(f"Untertitel {TR.lang_name(lang)}: {len(texts)} Zeilen ({service}).")
            same = sum(1 for c, t in zip(cues, texts) if t.strip().lower() == c[2].strip().lower())
            if service == "Original" and lang != job.ref_lang:
                pass
            elif service == "Original" and lang == job.ref_lang and lang == job.adj_lang:
                msg = (f"Untertitel bleiben unübersetzt: Die Sprache der Referenz ist auf {TR.lang_name(lang)} "
                       "eingestellt bzw. wurde so erkannt. Bitte unter „4. Sprachen und Untertitel“ die Sprache der "
                       "Referenz (z. B. Englisch) richtig einstellen.")
                warns.append(msg)
                log("WARNUNG: " + msg)
            elif texts and service != "Original" and same >= 0.5 * len(texts):
                msg = (f"Übersetzung nach {TR.lang_name(lang)} hat fast nichts geändert ({same} von {len(texts)} "
                       "Zeilen unverändert) – Untertitel bitte prüfen.")
                warns.append(msg)
                log("WARNUNG: " + msg)
        except ff.Cancelled:
            raise
        except Exception as e:
            hint = ("Tipp: Python 3.12 verwenden (im DubSync-Ordner „.venv“ löschen und neu starten) oder einen "
                    "kostenlosen DeepL-API-Schlüssel eintragen.")
            msg = f"Übersetzung nach {TR.lang_name(lang)} nicht möglich – die Untertitel bleiben in der Originalsprache. " \
                  f"Grund: {e}. {hint}"
            warns.append(msg)
            log("WARNUNG: " + msg)
    T.update(1.0)
    return result


# ---------------------------------------------------------------------------
# Zusammenbau
# ---------------------------------------------------------------------------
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
                       C, BLK, "Anzupassen")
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
    if job.boost == "max":
        up = float(min(BOOST_MAX, max(0.0, BOOST_PEAK - peak)))
    elif aim is not None:
        want = aim - have - DY.change(np.sqrt(power), gain)
        up = float(np.clip(want, -BOOST_MAX, max(0.0, min(BOOST_MAX, DY.headroom(tall, gain, BOOST_PEAK)))))
    else:
        up = float(job.boost or 0.0)
    red = DY.limit(tall, gain + up, BOOST_PEAK) if job.boost != "max" or lifted else np.zeros(len(tall))
    if job.boost not in ("ref", "") and not job.boost.startswith("lufs") and not job.dynamics and up <= 0:
        red[:] = 0                                              # nur leiser gestellt: nichts zu begrenzen
    total = gain - red
    after = have + up + DY.change(np.sqrt(power), total) if have is not None else None
    busy = bool(np.abs(total).max() > 0.05)
    return dict(up=up, peak=peak, aim=aim, have=have, lifted=lifted, cut=float(red.max()), after=after, curve=DY.Curve(total, SR) if busy else None)


def _tones(job, ea, da, res, segs, SR, layout, C, alt):
    """Klangunterschied der Quellen lernen, aus denen Stücke eingesetzt werden: {"en": Tone, "alt1": Tone, …}."""
    if not job.match_sound:
        return {}
    kind = lambda s: f"alt{int(s['alt'])}" if s.get("alt") else s["src"]
    need = [k for k in ("en", *(f"alt{n}" for n in range(1, len(alt or ()) + 1))) if sum(s["b"] - s["a"] for s in segs if kind(s) == k) >= 0.5]
    places = MA.spots(segs)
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
        out = {k: MA.learn(lambda t, n: D[t], lambda t, n, k=k: S[k][t], places, SR) for k in need}
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 – ohne Angleichen geht es auch
        ff.dbg(f"[Klang] Angleichen nicht möglich: {e}")
        return {}
    return {k: t for k, t in out.items() if t is not None}


def _assemble(job, ea, da, res, segs, SR, layout, C, wcmd, prev_dir, P, delay=0, boost=0.0, alt=None, tones=None, curve=None):
    hs = [0] + [int(s.get("xf", job.xfade_ms / 1000) * SR / 2) for s in segs[1:]]
    de_flt = de_pre(job, res["ratio"], da)
    BLK = SR * 5
    en = ff.SeekStream(ff.decode_cmd(job.en_path, ea["rel"], SR, layout=layout, pre_filters=en_pre(job)), C, BLK + SR * 2, "Referenz")
    de = ff.SeekStream(ff.decode_cmd(job.de_path, da["rel"], SR, layout=layout, pre_filters=de_flt),
                       C, BLK + SR * 2, "Anzupassen")
    al = _alt_stream(alt, SR, layout, C, BLK + SR * 2)
    w = subprocess.Popen(wcmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, **ff._POPEN_KW)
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
                    blk = tone.shape(stream.read(src0 + j - tone.half, m + 2 * tone.half))
                else:
                    blk = stream.read(src0 + j, m) if stream is not None else np.zeros((m, C), np.float32)
                if g != 1:
                    blk *= g
                if tone is not None and tone.noise is not None:
                    blk += (tone.hum(s["n0"] - pre + j, m) * np.float32(10 ** (boost / 20)))[:, None]
                if curve is not None:
                    blk *= curve.at(s["n0"] - pre + j, m)[:, None]
                if g != 1 or tone is not None or curve is not None:
                    _softclip(blk)
                if j < ov_in:
                    e = min(ov_in, j + m)
                    blk[: e - j] = blk[: e - j] * fin[j:e] + pending[j:e] * fout[j:e]
                emit_end = min(m, n_total - ov_out - j)
                if emit_end < m:
                    new_pending.append(blk[max(0, emit_end):])
                if emit_end > 0:
                    part = blk[:emit_end]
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
            w.kill()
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


# ---------------------------------------------------------------------------
# Hauptfunktion
# ---------------------------------------------------------------------------
def run_job(job: Job, log, progress, debug=None, ask=None, review=None):
    ff.check_tools()
    t_start = time.time()
    dbg_lines = []

    def _dbg(msg):
        line = f"{time.strftime('%H:%M:%S')} {msg}"
        dbg_lines.append(line)
        if debug:
            debug(line)
    ff.set_debug(_dbg)
    ff.set_gentle(job.gentle)
    try:
        if job.clip:
            from . import clip
            return clip.run(job, log, progress, dbg_lines, t_start, ask)
        return _run_job(job, log, progress, dbg_lines, t_start, ask, review)
    except Exception as e:
        import traceback
        _dbg("[Fehler] " + traceback.format_exc())
        why = DG.explain(str(e)) if not isinstance(e, ff.Cancelled) else None
        if why:
            log(f"{why['title']}. {why['cause']} Was tun: {why['advice']}")
        raise
    finally:
        for f_ in list(ff.AUDIO_CACHE.values()):   # Kopien gehören zu diesem Auftrag (auch bei Abbruch löschen)
            try:
                if os.path.exists(f_):
                    os.remove(f_)
            except OSError as e:
                ff.dbg(f"[Aufräumen] {os.path.basename(f_)} nicht gelöscht: {e}")
        ff.AUDIO_CACHE.clear()
        if getattr(job, "_tmp", None):             # auch nach Abbruch oder Fehler bleibt nichts Unfertiges liegen
            shutil.rmtree(job._tmp, ignore_errors=True)
        ff.set_debug(None)
        if job.debug and dbg_lines:
            try:
                stem = safe_name(job.out_name) or default_name(job.en_path, job.adj_lang, job.de_path)
                os.makedirs(job.out_dir, exist_ok=True)
                with open(os.path.join(job.out_dir, f"{stem}_Debug.log"), "w", encoding="utf-8") as f:
                    f.write(ff.anon("\n".join(dbg_lines)))
            except Exception:
                pass


def _deliver(src, dst, keep):
    """Fertige Datei aus dem Zwischenordner an ihren Platz legen. Gibt den Pfad zurück.
    keep: Eine schon vorhandene Datei nicht ersetzen (die neue hat Mängel). Dann, oder wenn die alte gerade geöffnet
    ist, bekommt die neue einen eigenen Namen."""
    if not (keep and os.path.exists(dst)):
        try:
            os.replace(src, dst)
            return dst
        except PermissionError:
            pass
    base, ext = os.path.splitext(dst)
    n = 1
    while True:
        p = f"{base} (neu{'' if n == 1 else f' {n}'}){ext}"
        if not os.path.exists(p):
            os.replace(src, p)
            return p
        n += 1


# ---------------------------------------------------------------------------
# Ton für Kontrolle / Untertitel nachladen
# ---------------------------------------------------------------------------
def _collect(job, ea, da, res, en_req, de_req, store, SR, layout, C, P_en, P_de):
    def handler(key, data):
        store.setdefault(key[1], {})[key[2]] = SP.resample_to_16k(data.mean(1), SR)
    _snippet_pass(job.en_path, ea["rel"], en_pre(job), SR, layout, C, en_req, handler, P_en)
    _snippet_pass(job.de_path, da["rel"], de_pre(job, res["ratio"], da), SR, layout, C, de_req, handler, P_de)


def _fetch_boundary_audio(job, ea, da, res, segs, SR, layout, C, T):
    """Ton (16 kHz, mono) um jede Grenze und um jeden Prüfpunkt (für alle Möglichkeiten) – für das Anhören
    im Prüf-Fenster. Ein Lesedurchgang je Datei; danach werden keine Daten mehr nachgeladen."""
    W = 4.0 + max(1.0, float(job.speech_ext_s))
    want = {}

    def need(which, d, t):
        t0, t1 = max(0.0, t - W), min(res["E_dur"], t + W)
        if t1 - t0 < 0.5:
            return
        k = (which, round(float(d), 3) if which == "de" else 0.0, round(t0, 1))
        want.setdefault(k, (t0, t1, float(d)))
    for i in range(1, len(segs)):
        t = segs[i]["a"]
        need("en", 0.0, t)
        for sg in (segs[i - 1], segs[i]):
            if sg["src"] == "de":
                need("de", sg["d"], t)
    base, sh = res.get("base") or [], job.shift_ms / 1000
    for t in [(x["a"] + x["b"]) / 2 for x in res.get("dialog") or []] + [(a + b) / 2 for a, b in res.get("silent") or []]:
        need("en", 0.0, t)
        for sg in segs:
            if sg["src"] == "de" and sg["a"] - 3 < t < sg["b"] + 3:
                need("de", sg["d"], t)
    for c in res.get("checks", []):
        for t in (c["a"], c["b"]):
            need("en", 0.0, t)
            for o in c["opts"]:
                if o["src"] == "de":
                    need("de", o["d"] - sh, t)
            for sg in base:
                if sg["src"] == "de" and sg["a"] - W <= t <= sg["b"] + W:
                    need("de", sg["d"] - sh, t)
    en_req, de_req, keys = [], [], list(want.items())
    for n, (k, (t0, t1, d)) in enumerate(keys):
        lst = en_req if k[0] == "en" else de_req
        _add_long(lst, int(round((t0 + (d if k[0] == "de" else 0.0)) * SR)), int((t1 - t0) * SR), ("bw", n), SR)
    store = {}
    _collect(job, ea, da, res, en_req, de_req, store, SR, layout, C,
             T.part(0, 0.5, "Referenz: Ton an den Übergängen"), T.part(0.5, 1, "Anzupassen: Ton an den Übergängen"))
    res["bw2"] = [dict(which=k[0], d=d, t0=t0, audio=np.concatenate([store[n][j] for j in sorted(store[n])]))
                  for n, (k, (t0, t1, d)) in enumerate(keys) if n in store]
    res["bw_W"] = W


def _bw_find(res, which, d, a0, a1):
    """Passendes vorab gelesenes Tonstück für [a0, a1] (Zeit der Referenz) – oder None."""
    best, cov = None, 0.0
    for w in res.get("bw2", []):
        if w["which"] != which or (which == "de" and abs(w["d"] - d) > 0.002):
            continue
        c = min(a1, w["t0"] + len(w["audio"]) / SP.SR16) - max(a0, w["t0"])
        if c > cov:
            best, cov = w, c
    return best


def _fetch_insert_audio(job, ea, res, segs, SR, layout, C, T):
    """Referenz-Ton der eingefügten Stellen (für Untertitel, wenn keine Analyse-Daten vorliegen)."""
    en_req, store = [], {}
    for n, s_ in enumerate(x for x in segs if x["src"] == "en"):
        t0, t1 = max(0.0, s_["a"] - 1.5), min(res["E_dur"], s_["b"] + 1.5)
        _add_long(en_req, int(round(t0 * SR)), int((t1 - t0) * SR), ("sp", ("sa", n)), SR)
        res.setdefault("speech_win", {})[("sa", n)] = dict(which="en", t0=t0, t1=t1)

    def handler(key, data):
        store.setdefault(key[1], {})[key[2]] = SP.resample_to_16k(data.mean(1), SR)
    _snippet_pass(job.en_path, ea["rel"], en_pre(job), SR, layout, C, en_req, handler,
                  T.part(0, 0.2, "Referenz-Ton der eingefügten Stellen"))
    for k, v in store.items():
        res["speech_win"][k]["audio"] = np.concatenate([v[j] for j in sorted(v)])


def render_at(res, segs, t, path, span=3.0):
    """Hörprobe (16 kHz) um den Zeitpunkt t mit der aktuellen Schnittliste als WAV schreiben.
    Übergänge werden wie in der fertigen Spur überblendet. Gibt (Pfad, fehlende Teile) zurück."""
    sr = SP.SR16
    a0 = t - span
    n = int(2 * span * sr)
    out = np.zeros(n, np.float32)
    tt = a0 + np.arange(n) / sr
    missing = 0
    for i, sg in enumerate(segs):
        if sg["b"] <= a0 or sg["a"] >= a0 + 2 * span or sg["src"] == "sil":
            continue
        xin = max(0.005, sg.get("xf", 0.02)) if i else 0.0
        xout = max(0.005, segs[i + 1].get("xf", 0.02)) if i + 1 < len(segs) else 0.0
        lo, hi = max(a0, sg["a"] - xin / 2), min(a0 + 2 * span, sg["b"] + xout / 2)
        w = _bw_find(res, sg["src"], sg.get("d", 0.0), lo, hi)
        if w is None:
            missing += 1
            continue
        i0, i1 = max(0, int((lo - a0) * sr)), min(n, int(np.ceil((hi - a0) * sr)))
        if i1 <= i0:
            continue
        src0 = int(round((a0 - w["t0"]) * sr)) + i0
        buf = np.zeros(i1 - i0, np.float32)
        s0, s1 = max(0, src0), min(len(w["audio"]), src0 + (i1 - i0))
        if s1 > s0:
            buf[s0 - src0:s1 - src0] = w["audio"][s0:s1]
        x = tt[i0:i1]
        wgt = np.ones(i1 - i0, np.float32)
        if xin:
            k = np.clip((x - (sg["a"] - xin / 2)) / xin, 0, 1)
            wgt *= np.sin(np.pi / 2 * k)
        if xout:
            k = np.clip((x - (sg["b"] - xout / 2)) / xout, 0, 1)
            wgt *= np.cos(np.pi / 2 * k)
        out[i0:i1] += buf * wgt * (10 ** (sg.get("gain", 0.0) / 20))
    peak = float(np.abs(out).max()) or 1.0
    out = out / max(peak, 0.3) * 0.9
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())
    return path, missing


def render_preview(res, segs, i, path, span=3.0):
    """Hörprobe des Übergangs i (Anfang von Stück i)."""
    return render_at(res, segs, segs[i]["a"], path, span)[0]


def set_error_action(segs, err, action, res):
    """Behandlung eines einzelnen Empfangsfehlers im Prüf-Fenster ändern: keep | bridge."""
    for i, sg in enumerate(segs):
        if sg.get("err") is err or (sg.get("err") and sg["err"].get("at") == err.get("at")
                                    and sg["err"].get("type") == err.get("type")):
            if err["type"] == "loss":           # Lücke: Referenz-Ton (Stille nur, wenn die Referenz still ist)
                quiet = action == "keep" and ref_quiet(res, sg["a"], sg["b"])
                sg["src"] = "sil" if quiet else "en"
                sg["glitch"] = sg["src"] == "en"
                sg["gain"] = 0.0 if quiet else max(-20.0, min(20.0, _loud_diffs(res)[1]))
                err["action"] = ("übernommen (Referenz ist hier auch still)" if quiet else
                                 "übernommen, Lücke mit Referenz-Ton gefüllt (keine Stille)" if action == "keep"
                                 else "Referenz eingesetzt")
                return segs
            if action == "keep" and sg.get("glitch") and 0 < i < len(segs) - 1:
                L, R = segs[i - 1], segs[i + 1]   # Flicken entfernen, Nachbarn wieder verbinden
                L["b"] = R["b"]
                segs[i:i + 2] = []
                err["action"] = "übernommen"
                return segs
            return segs
    if action == "bridge" and err["type"] in ("dropout", "click"):
        a, b = err["at"] - 0.02, err["end"] + 0.02
        for i, sg in enumerate(segs):
            if sg["src"] == "de" and sg["a"] + 0.05 < a and b < sg["b"] - 0.05:
                left, right = dict(sg, b=a), dict(sg, a=b)
                patch = dict(src="en", a=a, b=b, key=sg.get("bid"), glitch=True, keep_short=True, err=err,
                             xf=0.01, gain=next((x["gain"] for x in segs if x["src"] == "en" and
                                                 not x.get("glitch")), 0.0))
                right["xf"] = 0.01
                segs[i:i + 1] = [left, patch, right]
                err["action"] = "Referenz eingesetzt"
                break
    return segs


def _first_picture(path, default):
    """Zeit des ersten Bildes, wenn fehlende Zeitstempel ergänzt sind (so schreibt sie auch O.mux_mkv)."""
    p = ff.run([ff.FFPROBE, "-v", "error", "-fflags", "+genpts", "-select_streams", "V:0", "-read_intervals", "%+2",
                "-show_entries", "packet=pts_time", "-of", "csv=p=0", path], check=False)
    ts = [float(x) for x in (p.stdout or "").replace(",", " ").split() if x[:1].isdigit()]
    return min(ts) if ts else default


def _verify_output(job, final, audio_files, video_info, plan, res, segs, log, P, eng_off=0.0):
    """Die fertige Datei noch einmal einlesen und prüfen. Gibt dict(ok, lines, problems) zurück."""
    lines, problems = [], []
    try:
        info = ff.probe(final)
    except Exception as e:
        return dict(ok=False, lines=[], problems=[f"Fertige Datei nicht lesbar: {e}"])
    if video_info is not None:
        exp_v = len(video_info["video"])
        exp_a, exp_s = len(plan[0]), len(plan[1])
        if len(info["video"]) != exp_v:
            pics = sum(1 for v in info["video"] if v["codec"] in ("mjpeg", "png", "bmp", "gif", "webp"))
            problems.append(f"{len(info['video'])} Videospur(en) statt {exp_v}" +
                            (f" ({pics} davon vermutlich Coverbilder – manche Player bleiben dann stumm)"
                             if pics else ""))
        if info.get("covers"):
            problems.append(f"{info['covers']} Coverbild(er) als zusätzliche Videospur – manche Player bleiben "
                            "dann stumm")
        if len(info["audio"]) != exp_a:
            problems.append(f"{len(info['audio'])} Tonspur(en) statt {exp_a}")
        if len(info["subs"]) != exp_s:
            problems.append(f"{len(info['subs'])} Untertitelspur(en) statt {exp_s}")
        # Kennzeichen, Sprache und Name jeder Spur müssen so sein wie vorgesehen
        keep_ = {"forced", "comment", "hearing_impaired", "visual_impaired"}
        for kind_, xs, what in (("audio", plan[0], "Tonspur"), ("subs", plan[1], "Untertitelspur")):
            for k_, (x_, n_) in enumerate(zip(xs, info[kind_]), 1):
                o_ = video_info[kind_][x_["rel"]] if x_["new"] is None else {}
                diff = keep_ & (set(x_["flags"]) ^ set(n_.get("flags", ())))
                if diff:
                    problems.append(f"{what} {k_}: Kennzeichen falsch ({', '.join(O.FLAG_NAMES[d_] for d_ in sorted(diff))})")
                want = x_["lang"] or o_.get("lang", "und")
                if want != "und" and TR.lang_from_tag(n_["lang"]) != TR.lang_from_tag(want):
                    problems.append(f"{what} {k_}: Sprache {n_['lang']} statt {want}")
                name_ = o_.get("title", "") if x_["title"] is None else x_["title"]
                if n_["title"].strip() != name_.strip():
                    problems.append(f"{what} {k_}: Name „{n_['title']}“ statt „{name_}“")
        gone = TI.lost_hdr(TI.read(video_info["path"]), TI.read(final))
        if gone:
            problems.append(f"Farbangaben der Bildquelle fehlen ({', '.join(gone)}): Das Bild kann blass oder verfärbt wirken")
        nd = sum(1 for a in info["audio"] if a.get("default"))
        if nd != 1:
            problems.append(f"{nd} Tonspuren als Standard markiert (richtig wäre genau eine)")
        if not problems:
            lines.append(f"Spuren in Ordnung: {len(info['video'])} Video, {len(info['audio'])} Ton, "
                         f"{len(info['subs'])} Untertitel, keine überflüssigen Spuren.")
    # Ein Durchlauf über alle Pakete: Zeitstempel der neuen Tonspur(en) (lückenlos, Beginn, Ende) und
    # Verzahnung aller Tonspuren mit dem Bild – bei Fehlern einmal neu zusammenfügen und erneut prüfen
    P(0.0, "Zeitstempel und Verzahnung werden geprüft")
    tracks = [(i, x["title"]) for i, x in enumerate(plan[0]) if x["new"] is not None] if video_info is not None else [(0, "")]
    if video_info is not None:
        exp_start = eng_off
        vs0 = video_info["video"][0]["start_time"] - video_info["start_time"] if video_info["video"] else 0.0
        if video_info["video"] and "avi" in video_info["format_name"]:
            # AVI nennt als Beginn 0, das erste Bild erscheint bei B-Bildern aber ein Bild später (wie im MKV)
            vs0 = _first_picture(video_info["path"], vs0)
        if info["video"]:
            exp_start = (info["video"][0]["start_time"] - info["start_time"]) + eng_off - vs0
        titles = {a["rel"]: a.get("title") or f"{a['lang']} {a['codec'].upper()}" for a in info["audio"]}
        titles.update({i: t for i, t in tracks})
        sc = FC.scan(final, lambda f: P(0.15 * f, "Zeitstempel und Verzahnung werden geprüft"))
        late = 0.04 if res.get("copied") else 0.005
        bad, tl = FC.ts_problems(sc, tracks, exp_start, res["E_dur"], late)
        il = FC.il_problems(sc, titles)
        for a_rel, (title, pr) in bad.items():
            log(f"  ! Zeitstempel von „{title}“: " + "; ".join(pr) + " – wird korrigiert …")
        for a_rel, txt in il.items():
            log(f"  ! Verzahnung: {txt} – Datei wird neu zusammengefügt …")
        if bad or il:
            def fail(why):
                for a_rel, (title, pr) in bad.items():
                    problems.append(f"Zeitstempel von „{title}“: " + "; ".join(pr) + f" – {why}")
                for a_rel, txt in il.items():
                    problems.append(f"Verzahnung: {txt} – {why}. {FC.HANG}")
            need = FC.space_needed(final)
            if shutil.disk_usage(os.path.dirname(os.path.abspath(final))).free < need:
                fail(f"Korrektur nicht möglich, zu wenig freier Speicher ({need / 1e9:.1f} GB nötig)")
            else:
                tmp = final[:-4] + ".neu.mkv"
                try:
                    FC.remux(final, tmp, {a_rel: exp_start for a_rel in bad},
                             lambda f: P(0.15 + 0.15 * f, "Datei wird neu zusammengefügt"), video_info["duration"],
                             sep_audio=list(il))
                    sc2 = FC.scan(tmp)
                    bad2, tl2 = FC.ts_problems(sc2, tracks, exp_start, res["E_dur"], late)
                    il2 = FC.il_problems(sc2, titles)
                    moved = [x for x in FC.shifted(sc, sc2) if not any(f"Tonspur {r + 1} " in x for r in bad)]
                    if bad2 or il2 or moved:
                        for x in moved:
                            problems.append("Neu zusammenfügen: " + x)
                        os.remove(tmp)
                        bad, il = bad2, il2
                        fail("Korrektur hat nicht geholfen")
                    else:
                        os.replace(tmp, final)
                        info = ff.probe(final)
                        tl = tl2
                        if bad:
                            lines.append("Zeitstempel korrigiert: " + ", ".join(f"„{t}“" for t, _ in bad.values()) +
                                         " – jetzt lückenlos.")
                        if il:
                            lines.append("Spuren neu verzahnt – jetzt liegen alle Tonspuren richtig beim Bild.")
                        il = {}
                except ff.Cancelled:
                    raise
                except Exception as e:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                    fail(f"Korrektur fehlgeschlagen: {e}")
        lines += tl
        if sc["video"] and not any("Verzahnung" in x or "verzahnt" in x for x in problems + lines) and not il:
            lines.append(f"Spuren richtig verzahnt: alle {len(info['audio'])} Tonspur(en) liegen in der Datei "
                         f"beim passenden Bild.")
    else:
        for path, lang3, title in audio_files:
            bad, tl = FC.ts_problems(FC.scan(path), [(0, title)], 0.0, res["E_dur"])
            for a_rel, (t, pr) in bad.items():
                problems.append(f"Zeitstempel von „{t}“: " + "; ".join(pr))
            lines += tl
    main = tracks[0][0]
    xo = ff.read_all_mono(final, main, A.AN_SR, expected_dur=res["E_dur"],
                          progress=lambda f: P(0.3 + 0.5 * f, "Neue Tonspur wird eingelesen"))
    if ff.read_note(final, main):
        problems.append("Neue Tonspur: " + ff.read_note(final, main))
    if res.get("copied"):          # beginnt an einer Paketgrenze, nicht genau am Filmanfang: auf die Zeitachse des Films bringen
        k_ = int(round((sc["audio"][main]["first"] - exp_start) * A.AN_SR))
        xo = np.concatenate([np.zeros(k_, xo.dtype), xo]) if k_ > 0 else xo[-k_:]
    dur = len(xo) / A.AN_SR
    if abs(dur - res["E_dur"]) > 0.25:
        problems.append(f"Neue Tonspur ist {ff.fmt_time(dur)} lang, der Film {ff.fmt_time(res['E_dur'])}")
    else:
        lines.append(f"Länge der neuen Tonspur stimmt ({ff.fmt_time(dur)}).")
    # überall Ton, wo welcher sein muss?
    envO = _envelope(xo)
    if res.get("envE") is None or res.get("FE16") is None:       # Auftrag aus einem Projekt: Vergleichsdaten neu lesen
        ea, da = (ff.probe(p_)["audio"][t_] for p_, t_ in ((job.en_path, job.en_track), (job.de_path, job.de_track)))
        for k_, p_, a_, flt in (("E", job.en_path, ea, en_pre(job)), ("G", job.de_path, da, de_pre(job, res["ratio"], da))):
            P(0.8 if k_ == "E" else 0.9, "Quellen werden zum Vergleich gelesen")
            x_ = ff.read_all_mono(p_, a_["rel"], A.AN_SR, pre_filters=flt)
            res["env" + k_], res["F" + k_ + "16"] = _envelope(x_), A.features(x_).astype(np.float16)
        del x_
    eE, eG = res.get("envE"), res.get("envG")
    if eE is not None and eG is not None and len(envO):
        exp = np.full(len(envO), -120.0, np.float32)
        for sg in segs:
            i0, i1 = max(0, int(sg["a"] * ENV_HZ)), min(len(envO), int(sg["b"] * ENV_HZ))
            if i1 <= i0 or sg["src"] == "sil" or sg.get("alt"):
                continue
            idx = np.arange(i0, i1)
            if sg["src"] == "de":
                j = idx + int(round(sg["d"] * ENV_HZ))
                ok = (j >= 0) & (j < len(eG))
                exp[idx[ok]] = eG[j[ok]]
            else:
                ok = idx < len(eE)
                exp[idx[ok]] = eE[idx[ok]] + sg.get("gain", 0.0)
        bad = (exp > -45) & (envO < exp - 20)
        quiet = CK._runs(bad, int(2 * ENV_HZ))
        for i0, i1 in quiet[:10]:
            problems.append(f"Stumm oder viel zu leise: {ff.fmt_time(i0 / ENV_HZ)}–{ff.fmt_time(i1 / ENV_HZ)}")
        if not quiet:
            lines.append("Überall Ton, wo Ton sein muss.")
    # Inhalt und Synchronität an Stichproben
    FE, FG = res.get("FE16"), res.get("FG16")
    if FE is not None and FG is not None:
        FOf = A.fine_feat(A.features(xo))
        del xo
        FEf, FGf = A.fine_feat(FE.astype(np.float32)), A.fine_feat(FG.astype(np.float32))
        cand = [sg for sg in segs if sg["src"] in ("de", "en") and not sg.get("alt") and sg["b"] - sg["a"] >= 3.0]
        if len(cand) > 40:
            cand = [cand[int(i)] for i in np.linspace(0, len(cand) - 1, 40)]
        n_ok, worst, bad_c, bad_s, n_quiet = 0, 0, [], [], 0

        def src_level(sg, m):
            """Pegel der Quelle um m (dB, Median über 2 s) – stille Stellen taugen nicht als Stichprobe."""
            env = eG if sg["src"] == "de" else eE
            if env is None:
                return 0.0
            sh = sg["d"] if sg["src"] == "de" else 0.0
            i0, i1 = int((m - 1.0 + sh) * ENV_HZ), int((m + 1.0 + sh) * ENV_HZ)
            v = env[max(0, i0):max(0, min(len(env), i1))]
            return float(np.median(v)) if len(v) else -120.0

        def probe(sg, m):
            x0 = int(round((m - 1.0 - A.FRAME_T0) * A.FPS))
            xs = np.arange(max(0, x0), min(FOf.shape[1], x0 + 200))
            S = FGf if sg["src"] == "de" else FEf
            dd = int(round(sg["d"] * A.FPS)) if sg["src"] == "de" else 0
            vals = []
            for k in range(-8, 9):
                gs = xs + dd + k
                ok = (gs >= 0) & (gs < S.shape[1])
                vals.append(float((FOf[:, xs[ok]] * S[:, gs[ok]]).sum(0).mean()) if ok.sum() > 100 else -1.0)
            return int(np.argmax(vals)) - 8, max(vals)

        for sg in cand:
            # Stichproben-Stellen: Mitte zuerst, dann weitere über das Stück verteilt; stille Stellen überspringen
            ms = [(sg["a"] + sg["b"]) / 2] + list(np.linspace(sg["a"] + 1.2, sg["b"] - 1.2, 5))
            ms = [m for m in ms if sg["a"] + 1.0 <= m <= sg["b"] - 1.0] or [(sg["a"] + sg["b"]) / 2]
            loud = [m for m in ms if src_level(sg, m) > -45.0]
            if not loud:
                n_quiet += 1          # Stück ist (fast) still: Inhalt nicht prüfbar, kein Fehler
                continue
            res_ = None
            for m in loud[:3]:        # eine unpassende Stelle an einer zweiten bestätigen lassen
                k, v = probe(sg, m)
                if v >= 0.5 and abs(k) <= 1:
                    res_ = ("ok", m, k)
                    break
                if res_ is None:
                    res_ = ("c", m, k) if v < 0.5 else ("s", m, k)
            kind_, m, k = res_
            if kind_ == "c":
                bad_c.append(m)
            elif kind_ == "s":
                bad_s.append((m, k * 10))
            else:
                n_ok += 1
                worst = max(worst, abs(k) * 10)
        for m in bad_c[:5]:
            problems.append(f"Inhalt passt nicht zur Schnittliste bei {ff.fmt_time(m)}")
        for m, ms in bad_s[:5]:
            problems.append(f"Versatz von {ms:+d} ms bei {ff.fmt_time(m)}")
        if cand and n_quiet == len(cand):
            lines.append("Inhalt und Synchronität nicht prüfbar – an den Stichproben ist es überall still.")
        elif cand and not bad_c and not bad_s:
            lines.append(f"Inhalt und Synchronität an {len(cand) - n_quiet} Stichproben geprüft – alles passt "
                         f"(Abweichung ≤ {max(worst, 10)} ms, Messraster 10 ms)"
                         + (f"; {n_quiet} stille(s) Stück(e) nicht prüfbar." if n_quiet else "."))
    ok = not problems
    for ln in lines:
        log("  ✓ " + ln)
    for pr in problems:
        log("  ✗ " + pr)
    return dict(ok=ok, lines=lines, problems=problems)


# ---------------------------------------------------------------------------
# Referenz-Ton nur mit Beweis
# ---------------------------------------------------------------------------
PREFER = dict(   # je Empfindlichkeit: kurze Lücken ohne Beweis schließen, Schwellen für Bild/Ton
    normal=dict(short=0.25, video=0.60, audio=0.35),
    tolerant=dict(short=1.00, video=0.50, audio=0.20))


def _quiet_cut(res, lo, hi, d1, d2, pref):
    """Leiseste Stelle zwischen lo und hi für einen Sprung Deutsch(d1) -> Deutsch(d2)."""
    eG = res.get("envG")
    if eG is None or not len(eG) or hi - lo < 0.1:
        return pref
    ts = np.arange(lo, hi, 1 / ENV_HZ)
    i1 = np.clip(((ts + d1) * ENV_HZ).astype(int), 0, len(eG) - 1)
    i2 = np.clip(((ts + d2) * ENV_HZ).astype(int), 0, len(eG) - 1)
    cost = np.maximum(eG[i1], eG[i2]) + np.abs(ts - pref) * 2.0      # leise + nah an der gemessenen Stelle
    return float(ts[int(np.argmin(cost))])


def _prefer_de(job, res, segs, log):
    """Referenz-Ton zwischen zwei deutschen Abschnitten nur behalten, wenn wirklich etwas fehlt.
    Gilt auch für TV-Aufnahmen: Sonst wächst eine Lücke von ein paar Millisekunden beim Verschieben in die nächste
    Sprechpause auf mehrere Sekunden Referenz-Ton an. Dort bleiben nur die Empfangsfehler selbst („glitch“) bei der
    gewählten Fehler-Behandlung.
    Zeigt das Bild (oder deutlich der Ton), dass die Szene in der deutschen Fassung vorhanden ist, bleibt der
    deutsche Ton – der Sprung im Versatz wird in eine leise Stelle gelegt. Sehr kurze Lücken (z. B. durch
    schwankende Geschwindigkeit) werden immer so geschlossen."""
    if len(segs) < 3:
        return segs
    cfg = PREFER.get(job.sensitivity, PREFER["normal"])
    ctx = CK.Ctx(res)
    ext = max(0.3, float(job.speech_ext_s))
    out = [dict(x) for x in segs]
    rescued, kept = [], 0
    i = 1
    while i < len(out) - 1:
        p_, s_, n_ = out[i - 1], out[i], out[i + 1]
        if s_["src"] != "en" or p_["src"] != "de" or n_["src"] != "de" or s_.get("check") is not None \
                or (s_.get("glitch") and not res.get("edit_mode")):
            i += 1
            continue
        a, b = s_["a"], s_["b"]
        L = b - a
        cands = []
        for side, nb in (("l", p_), ("r", n_)):
            # Gegenprobe: Fehlt das Stück wirklich, zeigt die deutsche Spur bei diesem Versatz das, was in der
            # Referenz direkt danach (links) bzw. davor (rechts) kommt. Beweis nur, wenn „vorhanden“ klar besser passt.
            ga, gb, gd = (b, b + L, nb["d"] - L) if side == "l" else (a - L, a, nb["d"] + L)
            vm = vm0 = am = am0 = None
            if ctx.video:
                vm, vm0 = ctx.video_sim(a, b, nb["d"]), ctx.video_sim(ga, gb, gd)
            am, am0 = ctx.audio_sim(a, b, nb["d"]), ctx.audio_sim(ga, gb, gd)
            raw = (vm, vm0, am, am0)               # echte Messwerte (für die Lern-Daten)
            if vm is not None and vm0 is not None and vm < vm0 + 0.10:
                vm = None if vm >= cfg["video"] else vm        # kein Beweis (Bild davor/danach zu ähnlich)
                vm = -1.0 if vm is None else vm
            if am is not None and am0 is not None and am < am0 + 0.10:
                am = -1.0
            cands.append((side, nb, vm, am, raw))
        why, pick = None, None
        if L <= cfg["short"]:
            why, pick = f"kurze Lücke ({L * 1000:.0f} ms)", max(cands, key=lambda c: (c[2] or -1, c[3] or -1))
        else:
            vs = [c for c in cands if c[2] is not None and c[2] >= cfg["video"]]
            if vs:
                pick = max(vs, key=lambda c: c[2])
                why = f"Szene im Bild vorhanden ({pick[2] * 100:.0f} %)"
            elif not any(c[2] is not None for c in cands):      # kein Bild: nur bei deutlichem Ton (mit Gegenprobe)
                as_ = [c for c in cands if c[3] is not None and c[3] >= cfg["audio"]]
                if as_ and (job.sensitivity == "tolerant" or L <= 3.0):
                    pick = max(as_, key=lambda c: c[3])
                    why = f"Ton passt ({pick[3] * 100:.0f} %)"
        ff.dbg(f"[Beweis] Referenz {ff.fmt_time(a)}–{ff.fmt_time(b)} ({L:.2f} s): " +
               "; ".join(f"{c[0]} Bild {c[2] if c[2] is None else round(c[2], 2)} Ton "
                         f"{c[3] if c[3] is None else round(c[3], 2)}" for c in cands) +
               (f" → Deutsch ({why})" if pick else " → Referenz bleibt"))
        rd = lambda v: None if v is None else round(float(v), 3)      # noqa: E731
        ev = dict(L=round(L, 3))
        for c in cands:      # Bild/Ton bei diesem Versatz und bei der Gegenprobe („fehlt wirklich“)
            ev.update({f"v{c[0]}": rd(c[4][0]), f"v{c[0]}_gegen": rd(c[4][1]),
                       f"a{c[0]}": rd(c[4][2]), f"a{c[0]}_gegen": rd(c[4][3])})
        if pick is None:
            s_["ev"] = ev                    # Messwerte merken (für die Lern-Daten)
            kept += 1
            i += 1
            continue
        # links bzw. rechts weiterlaufen lassen; der Sprung zum anderen Versatz kommt an eine leise Stelle
        lo, hi = max(p_["a"] + 0.3, a - ext), min(n_["b"] - 0.3, b + ext)
        t = _quiet_cut(res, lo, hi, p_["d"], n_["d"], b if pick[0] == "l" else a)
        p_["b"] = t
        n_["a"] = t
        n_["xf"] = 0.06
        n_.pop("kind_in", None)
        n_["soft_in"] = True             # der deutsche Ton läuft weiter: später keine Brücke darüberlegen
        n_["rescue_at"] = t              # nur zur Anzeige im Kontrollfenster
        if s_.get("err"):
            s_["err"]["action"] = "deutscher Ton behalten (" + why + ")"
        del out[i]
        rescued.append((a, b, why))
        n_["rescue_ev"] = dict(ev, at=round(t, 3))
    if rescued:
        tot = sum(b - a for a, b, _ in rescued)
        log(f"Referenz-Ton vermieden: {len(rescued)} Stelle(n), zusammen {tot:.1f} s – der deutsche Ton ist dort "
            f"vorhanden (Empfindlichkeit: {job.sensitivity}).")
        for a, b, why in rescued[:20]:
            log(f"  {ff.fmt_time(a)} ({(b - a) * 1000:.0f} ms): {why}")
        if len(rescued) > 20:
            log(f"  … und {len(rescued) - 20} weitere")
    res["rescued"] = [dict(a=a, b=b, why=w) for a, b, w in rescued]
    return out


# ---------------------------------------------------------------------------
# Gründliche Übergangsprüfung
# ---------------------------------------------------------------------------
TC_MAX = 10.0      # so weit (s) wird an jedem Übergang geprüft
TC_STEP = 0.4      # Schrittweite
_CTX_CACHE = {}


def _tc_ctx(res):
    k = id(res)
    if k not in _CTX_CACHE:
        _CTX_CACHE.clear()
        _CTX_CACHE[k] = CK.Ctx(res)
    return _CTX_CACHE[k]


def _tc_proof(res, t0, t1, d, d_other):
    """Läuft in t0..t1 die Szene in der anzupassenden Fassung (Versatz d) weiter?
    Gegenprobe: Fehlt das Stück wirklich, zeigt die anzupassende Fassung dort, was in der Referenz bei
    Versatz d_other liegt. -> True (weiter), False (fehlt), None (unklar)"""
    vE, vG = res.get("vE"), res.get("vG")
    if vE is not None and vG is not None:
        ts = np.arange(t0, t1, 0.2)
        if len(ts) < 2:
            return None
        s1 = vE.sim(vG, ts, ts + d)
        s0 = vE.sim(vG, ts + d - d_other, ts + d)
        ok = np.isfinite(s1) & np.isfinite(s0)
        if ok.sum() < 2:
            return None
        m1, m0 = float(np.median(s1[ok])), float(np.median(s0[ok]))
        if m1 >= 0.6 and m1 >= m0 + 0.1:
            return True
        if m1 < 0.45 or m0 >= m1 + 0.1:
            return False
        return None
    ctx = _tc_ctx(res)                       # kein Bild: mit dem Ton prüfen (1-s-Fenster)
    a = ctx.audio_sim(t0 - 0.3, t1 + 0.3, d)
    a0 = ctx.audio_sim(t0 - 0.3 + d - d_other, t1 + 0.3 + d - d_other, d_other)
    if a is None:
        return None
    if a >= 0.35 and (a0 is None or a >= a0 + 0.1):
        return True
    if a < 0.1:
        return False
    return None


def _tc_scan(res, t, lim, d, d_other, forward):
    """Von t aus (vorwärts oder rückwärts) prüfen, wie weit die Szene in der anzupassenden Fassung weiterläuft.
    -> (sicher bis e_true, erste klar andere Szene e_false oder None, Anfangsbefund)"""
    e, e_true, e_false, first = 0.0, 0.0, None, "leer"
    while e + TC_STEP <= lim + 1e-9:
        a, b = (t + e, t + e + TC_STEP) if forward else (t - e - TC_STEP, t - e)
        r = _tc_proof(res, a, b, d, d_other)
        if first == "leer":
            first = r
        if r is False:
            e_false = e
            break
        e += TC_STEP
        if r is True:
            e_true = e
    return e_true, e_false, first


def _tc_cut(res, lo, hi, forward):
    """Bildschnitt im Bereich lo..hi – vorwärts der früheste, rückwärts der späteste."""
    vE = res.get("vE")
    cuts = getattr(vE, "cuts", None) if vE is not None else None
    if cuts is None or not len(cuts):
        return None
    c = [float(x) for x in cuts if lo <= x <= hi]
    if not c:
        return None
    return min(c) if forward else max(c)


def _transition_check(job, res, segs, log, dyn):
    """Jeden Wechsel anzupassende Fassung ↔ Referenz gründlich prüfen: Läuft die Szene in der anzupassenden
    Fassung über den Wechsel hinaus weiter, bleibt ihr Ton, bis das Bild das Ende zeigt (bis zu 10 s)."""
    out = [dict(x) for x in segs]
    moved, unsure, total = [], [], 0
    i = 1
    while i < len(out):
        L, R = out[i - 1], out[i]
        pair = (L["src"], R["src"])
        en_ = R if pair == ("de", "en") else L
        if pair not in (("de", "en"), ("en", "de")) or L.get("check") is not None or R.get("check") is not None \
                or en_.get("glitch") or en_.get("bridge") or en_.get("err") or en_["b"] - en_["a"] < 1.0:
            # nur eingefügte Szenen prüfen – Fehler-Füllstücke und Brücken sind bewusst so gesetzt
            i += 1
            continue
        total += 1
        t = R["a"]
        if pair == ("de", "en"):                 # Deutsch → Referenz: läuft Deutsch nach t weiter?
            de, en, fw = L, R, True
            other = next((x for x in out[i + 1:] if x["src"] == "de"), None)
            lim = min(TC_MAX, en["b"] - t)
        else:                                     # Referenz → Deutsch: begann Deutsch schon vor t?
            en, de, fw = L, R, False
            other = next((x for x in reversed(out[:i - 1]) if x["src"] == "de"), None)
            lim = min(TC_MAX, t - en["a"])
        d_other = other["d"] if other is not None else de["d"]
        e_true, e_false, first = _tc_scan(res, t, lim, de["d"], d_other, fw)
        sg = 1 if fw else -1
        if e_true == 0.0:
            if first is None and _lev_at(res, t - (0 if fw else 0.5), de["d"]) > -35:
                unsure.append(t)
                en["tc_unsure"] = True
        else:
            sure = t + sg * e_true                         # bis hier sicher dieselbe Szene
            stop = t + sg * (e_false if e_false is not None else lim)
            reach = sure + sg * 3.0                       # unklare Strecke höchstens 3 s mitnehmen
            far = min(stop, reach) if fw else max(stop, reach)
            whole = (en["b"] - 0.3) if fw else (en["a"] + 0.3)
            cut = _tc_cut(res, min(sure, far), max(sure, far), fw)
            if cut is not None:
                nt, how = cut, "Bildschnitt"
            else:
                nt = _quiet_cut(res, min(sure, sure - sg * 0.3), max(sure, sure - sg * 0.3), de["d"], de["d"], sure)
                how = "leise Stelle"
            if (fw and nt >= whole) or (not fw and nt <= whole):
                nt, how = (en["b"], "ganzes Stück") if fw else (en["a"], "ganzes Stück")
            r0, r1 = min(t, nt), max(t, nt)
            de_sp = _speech_in(res, "de", r0, r1, de["d"])
            en_sp = _speech_in(res, "en", r0, r1)
            if de_sp is False and en_sp is True:
                # dort spricht nur die Referenz (z. B. Satz läuft über den Bildschnitt) – Satz nicht abschneiden
                ff.dbg(f"[Übergang] {ff.fmt_time(t)}: Szene vorhanden, aber dort spricht nur die Referenz – "
                       "Wechsel bleibt (Satz wird nicht abgeschnitten)")
            elif abs(nt - t) > 0.05 and (nt > t) == fw:
                if fw:
                    de["b"] = en["a"] = nt
                else:
                    en["b"] = de["a"] = nt
                de["tc_moved"] = round(nt - t, 2)
                moved.append((t, nt - t, how))
        out = [x for x in out if x["b"] - x["a"] > 1e-6]      # nur durch die Prüfung leer gewordene Stücke
        i += 1
    # gleiche Nachbarn zusammenfassen (Referenz-Stück ganz verschwunden)
    merged = []
    for x in out:
        if merged and merged[-1]["src"] == x["src"] == "de" and abs(merged[-1]["d"] - x["d"]) < 1e-6:
            merged[-1]["b"] = x["b"]
            continue
        merged.append(x)
    for t, dt, how in moved:
        ff.dbg(f"[Übergang] {ff.fmt_time(t)}: Szene läuft in der anzupassenden Fassung weiter – Wechsel um "
               f"{dt:+.2f} s verlegt ({how})")
    for t in unsure:
        ff.dbg(f"[Übergang] {ff.fmt_time(t)}: unklar – anzupassende Spur ist hier hörbar, Bild nicht eindeutig")
    if total:
        log(f"Übergangsprüfung: {total} Übergänge geprüft, {len(moved)} verlegt "
            f"(zusammen {sum(abs(d) for _, d, _ in moved):.1f} s mehr {AN(job)})"
            + (f", {len(unsure)} unklar – im Kontrollfenster markiert" if unsure else "") + ".")
    if unsure:
        dyn.append(f"{len(unsure)} Übergang/Übergänge unklar (Bild nicht eindeutig, {AN(job)} hörbar) – bitte im "
                   "Kontrollfenster anhören.")
    return merged


def _speech_in(res, which, t0, t1, d=None):
    """Wird in t0..t1 gesprochen? (Spracherkennung um die Übergänge) -> True/False, None = nicht untersucht."""
    win, masks = res.get("speech_win") or {}, res.get("masks") or {}
    covered = False
    for wid, w in win.items():
        if w.get("which") != which or wid not in masks:
            continue
        if d is not None and "d" in w and abs(w["d"] - d) > 0.05:
            continue
        if w["t0"] > t0 + 0.05 or w["t1"] < t1 - 0.05:
            continue
        covered = True
        if any(s_ < t1 and e_ > t0 for s_, e_ in masks[wid]):
            return True
    return False if covered else None


def _lev_at(res, t, d):
    eG = res.get("envG")
    if eG is None or not len(eG):
        return -120.0
    i = int((t + d) * ENV_HZ)
    return float(np.max(eG[max(0, i - 3):i + 4])) if 0 <= i < len(eG) else -120.0


def build_segments(job, res, SR, log):
    """Grund-Schnittliste + Prüfpunkte -> fertige Schnittliste. Gibt (segs, wechselnde Hinweise) zurück."""
    dyn = []
    segs = CK.apply_checks(res["base"], res.get("checks", []))
    if res.get("masks") is not None:
        segs = _speech_transitions(job, res, segs, log, None, dyn)
    lost = res.get("lost") or {}
    if not lost.get("traced"):      # sonst liegen die Übergänge genau dort, wo der Ton springt: nichts verschieben
        segs = _transition_check(job, res, segs, log, dyn)
    if lost.get("spans"):
        segs, errs = LS.fill_holes(segs, lost, SOFT_MAX)
        LS.room_tone(segs, lost)
        res["errors"] = sorted([e for e in res.get("errors", []) if not e.get("hole")] + errs, key=lambda e: e["at"])
    if res.get("voices") and not lost.get("traced"):     # sonst sitzt der Sprung genau dort, wo die Aufnahme springt
        n = CT.whole_words(segs, res["voices"][1], SOFT_MAX)
        if n:
            log(f"{n} Schnitt(e) in eine Sprechpause verlegt, damit kein Wort zerteilt wird.")
    segs = _finalize(segs, res, SR, job.xfade_ms, job.extra_gain_db, job.loudness)
    _video_verify(res, segs, dyn, log)
    if job.loudness:
        CK.level_fix(res, segs, log)         # Pegelsprünge an den Übergängen ausgleichen
    CK.level_jumps(res, segs, dyn)
    return segs, dyn


def _control(job, ea, da, res, sound, T, log):
    """Kontrolle aus Sicht des Zuschauers (control.py). Gibt eine Funktion zurück, die eine Schnittliste prüft und das
    Ergebnis in res ablegt – nach jeder Änderung im Kontrollfenster schnell wiederholbar."""
    from . import track as TK
    try:
        if sound is None:
            with ThreadPoolExecutor(2) as ex:
                a = ex.submit(ff.read_all_mono, job.en_path, ea["rel"], TK.SR, en_pre(job))
                b = ex.submit(ff.read_all_mono, job.de_path, da["rel"], TK.SR, de_pre(job, res["ratio"], da))
                sound = (a.result(), b.result())
        pE, pG = res.get("voices") or (CT.voice(sound[0]), CT.voice(sound[1]))
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 – eine Zusatzkontrolle darf den Auftrag nicht scheitern lassen
        ff.dbg(f"[Dialoge] Kontrolle nicht möglich: {e}")
        return None

    def run(segs):
        ok = pE is not None and pG is not None
        res["dialog"] = CT.dialogs(pE, pG, segs, sound) if ok else []
        res["silent"] = CT.missing(pE, pG, segs, sound) if ok else []
        res["chopped"] = CT.chopped(segs, pG) if ok and not (res.get("lost") or {}).get("traced") else []
        res["why"] = CT.reasons(res, segs, sound, pE if ok else None, pG, AN(job))
        if ok:
            log("Sätze nachgeprüft: " + (f"An {len(res['silent'])} Stelle(n) fehlen Stimmen – " + ", ".join(ff.fmt_time(a, ms=False) for a, _ in res["silent"][:8])
                                         if res["silent"] else "keiner fehlt.") +
                (f" {len(res['chopped'])} Schnitt(e) liegen mitten im Wort." if res["chopped"] else ""))
        n = len(res["dialog"])
        log("Dialoge nachgeprüft: " + (f"{n} Stelle(n) wirken versetzt – " + ", ".join(
            ff.fmt_time(x["a"], ms=False) for x in res["dialog"][:8]) if n else "alle passen zum Original.") if ok else
            "Dialoge nicht nachgeprüft: Dafür wird die Spracherkennung (faster-whisper) gebraucht.")
    run.sound, run.voices = sound, (pE, pG) if pE is not None and pG is not None else None      # für Ankerpunkte
    return run


def _foreign_ends(segs, dur, least=60.0):
    """Bereich der Referenz, den es auch in der anderen Fassung gibt: (von, bis). Kurze Logos und Abspänne bleiben dran."""
    own = [s for s in segs if s["src"] == "de" and not s.get("room") or s.get("alt")]
    if not own:
        return 0.0, float(dur)
    a, b = min(s["a"] for s in own), max(s["b"] for s in own)
    for s in segs:                              # das Logo direkt davor bzw. der Abspann direkt danach gehört zum Film
        if s["src"] == "en" and s.get("check") and s["b"] - s["a"] < least:
            a, b = s["a"] if abs(s["b"] - a) < 0.05 else a, s["b"] if abs(s["a"] - b) < 0.05 else b
    return (float(a) if a >= least else 0.0), (float(b) if dur - b >= least else float(dur))


def _loose(plan):
    """Bereiche ohne sichere Messung: [(von, bis)]. Hat ein gemessener Nachbar denselben Versatz, läuft die Fassung einfach weiter."""
    out = []
    for i, p in enumerate(plan):
        if p["n_anchor"] or p.get("by_picture"):
            continue
        near = [q for q in (plan[i - 1] if i else None, plan[i + 1] if i + 1 < len(plan) else None) if q and (q["n_anchor"] or q.get("by_picture"))]
        if not any(abs(q["d_fine"] - p["d_fine"]) < 0.08 for q in near):
            out.append((float(p["start"]), float(p["end"])))
    return out


def _look_at_pictures(en_info, de_info):
    """Einzelbilder beider Fassungen nebenher ansehen. Rückgabe: Liste, die sich füllt, und der Faden dazu."""
    out = [None, None]

    def run():
        for i, x in enumerate((en_info, de_info)):
            try:
                if x["video"]:
                    out[i] = PIC.look(x["path"], x)
                    out[i]["lost"] = PIC.zero_frames(x["path"], x)
            except Exception as e:      # noqa: BLE001 – eine Zugabe, daran scheitert kein Auftrag
                ff.dbg(f"[Bildprüfung] {e}")
    th = threading.Thread(target=run, daemon=True)
    th.start()
    return out, th


def _shared(seen, segs, ratio, offs):
    """Was in beiden Fassungen an derselben Stelle zu sehen ist, gehört zum Film: aus beiden Listen streichen."""
    def ref_time(t):
        g = (t - offs[1]) * float(ratio)
        s = next((s for s in segs if s["src"] == "de" and s["a"] + s["d"] - 2 <= g <= s["b"] + s["d"] + 2), None)
        return None if s is None else g - s["d"] + offs[0]
    E, G = seen
    pairs = [(x, y) for x in E for y in G if x["kind"] == y["kind"] and (m := ref_time((y["a"] + y["b"]) / 2)) is not None and x["a"] - 3 <= m <= x["b"] + 3]
    return [x for x in E if not any(x is p for p, _ in pairs)], [y for y in G if not any(y is q for _, q in pairs)]


def _picture_findings(job, pics, en_info, de_info, segs, ratio, offs):
    """Befunde zum Bild beider Fassungen für die Diagnose."""
    if not pics:
        return []
    pics[1].join(60)
    fps = getattr(job, "_vfp", None) or (None, None)
    out = []
    try:
        seen = _shared([PIC.faults(f) if f else [] for f in fps], segs, ratio, offs)
    except Exception as e:      # noqa: BLE001
        ff.dbg(f"[Bildprüfung] {e}")
        seen = [], []
    for i, (info, who) in enumerate(((en_info, "der Referenz"), (de_info, "der anzupassenden Fassung"))):
        if job.video_path and i == 0:
            continue
        try:
            out += PIC.findings(who, seen[i], pics[0][i], i == 0, info["duration"])
        except Exception as e:      # noqa: BLE001
            ff.dbg(f"[Bildprüfung] {e}")
    return out


def _by_meaning(job, res, segs, sound, voices, log, T):
    """Dialoge, die versetzt wirken, nach ihrer Bedeutung gegenprüfen: Manche Übersetzung setzt nur früher oder später ein, manche liegt falsch."""
    todo = (res.get("dialog") or [])[:8]
    if not todo or sound is None or not SP.whisper_available():
        return
    from . import meaning as MN
    keep = []
    for n, x in enumerate(todo):
        T.update(0.97, f"Dialog {n + 1} von {len(todo)} wird nach der Bedeutung geprüft")
        mid = (x["a"] + x["b"]) / 2
        s = next((s for s in segs if s["src"] == "de" and s["a"] <= mid < s["b"]), None)
        got = MN.find(*sound, 8000, mid - 4, mid + 4, s["d"], job.ref_lang, job.adj_lang, reach=6.0, voices=voices, hz=CT.HZ, model=job.whisper_model, log=log) if s else []
        if not MN.sure(got):
            keep.append(x)
            continue
        off = s["d"] - got[0][0]                    # > 0: der Ton kommt zu spät
        ff.dbg(f"[Bedeutung] {ff.fmt_time(mid)}: vermutet {x['lag']:+.2f} s, nach der Bedeutung {off:+.2f} s ({got[0][2]} Sätze)")
        if abs(off) >= 0.35:
            keep.append(dict(x, lag=round(off, 2), sure=True, meant=got[0][2]))
    if len(keep) < len(todo):
        log(f"Nach der Bedeutung geprüft: {len(todo) - len(keep)} von {len(todo)} Dialogstellen liegen doch richtig.")
    res["dialog"] = keep + (res.get("dialog") or [])[8:]


def _control_words(res):
    out = []
    if res.get("dialog"):
        out.append(f"{len(res['dialog'])} Dialogstelle(n) wirken versetzt")
    if res.get("silent"):
        out.append(f"{len(res['silent'])} Stelle(n) ohne Stimmen, wo im Original gesprochen wird")
    if res.get("chopped"):
        out.append(f"{len(res['chopped'])} Schnitt(e) mitten im Wort")
    n = sum(1 for x in res.get("why") or [] if x["open"])
    if n:
        out.append(f"{n} eingefügte Stelle(n), zu denen es vielleicht doch passenden Ton gibt")
    return out


# ---------------------------------------------------------------------------
# Zweite anzupassende Fassung
# ---------------------------------------------------------------------------
def _use_copy(path, rel, new):
    """Ab jetzt diese Datei statt der Tonspur lesen (gleiche Länge und Lage)."""
    key = ff._cache_key(path, rel)
    old = ff.AUDIO_CACHE.get(key)
    ff.AUDIO_CACHE[key] = new
    if old and old != new and os.path.exists(old):
        os.remove(old)


def _versions(job):
    """Alle zusätzlichen Fassungen als [(Pfad, Spur)]."""
    return ([(job.de2_path, job.de2_track)] if job.de2_path else []) + [(p, int(t)) for p, t in job.de_more or ()]


def _second_source(job, res, C, SR, tmp, log, T, warns, path, track, n=1, of=1):
    """Eine weitere Fassung ganz für sich an die Referenz anpassen. Rückgabe: dict(path=Spur auf der Zeitachse der Referenz,
    segs=ihre Schnittliste) oder None."""
    from dataclasses import replace
    which = "Zweite Fassung" if n == 1 else f"{n + 1}. Fassung"
    if n == 1:
        T.begin("second", which + " wird untersucht")
    name = {1: "mono", 2: "stereo", 6: "5.1", 8: "7.1"}[C]
    sub = replace(job, de_path=path, de_track=track, de2_path="", de_more=(), out_dir=os.path.join(tmp, f"fassung{n + 1}"),
                  out_name=f"fassung{n + 1}", mux_mkv=False, fmt=next(n for n in O.FORMAT_NAMES if n.startswith("FLAC")), bitrate="",
                  channels=name, sample_rate=SR, boost="", dynamics="", extra_tracks=(), subs_mode="none", adj_subs_mode="none", review=False,
                  previews=False, save_project=False, film_folder=False, checksum=False, container="mkv", project_file="", debug=False, chapters=False, track_title="")
    log(f"--- {which}: {os.path.basename(path)} ---")
    try:
        r = _run_job(sub, lambda m: log("  " + m), lambda d: T.update((n - 1 + d["overall"]) / of, d["step"]), [], time.time(),
                     ask=lambda q: True)
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001
        warns.append(f"{which} konnte nicht genutzt werden: {e}")
        log(f"--- {which} nicht nutzbar ---")
        return None
    log(f"--- {which} fertig ---")
    return dict(n=n, name=which, path=r["output"], segs=r["segments"], light=r["ampel"][0])


def _take_better(job, da, res, segs, second, have, gain, log, ask=None):
    """Längere Stellen, an denen die erste Fassung schlecht und die zweite deutlich besser klingt, aus der zweiten nehmen."""
    pG = (res.get("voices") or (None, None))[1]
    with ThreadPoolExecutor(2) as ex:
        one = ex.submit(SC.measure, job.de_path, da["rel"], pG, CT.HZ, None, de_pre(job, res["ratio"], da))
        two = ex.submit(SC.measure, second["path"], 0)
        one, two = one.result(), two.result()
    a, b = SC.points(one), SC.points(two)
    if pG is not None:                                      # die Verständlichkeit kennt nur die erste Messung
        one["clear"][:] = np.nan
        a = SC.points(one)
    n = len(b)
    gap, low = np.full(n, np.nan), np.full(n, np.nan)
    for s in segs:
        if s["src"] != "de" or s.get("room") or s.get("edited_src"):
            continue
        for i in range(max(0, int(np.ceil(s["a"] / SC.WIN - 0.5))), min(n, int(np.ceil(s["b"] / SC.WIN - 0.5)))):
            j = int(round(i + s["d"] / SC.WIN))
            if 0 <= j < len(a):
                gap[i], low[i] = b[i] - a[j], a[j]
    good = (np.nan_to_num(SC._med(gap, 1)) >= BETTER_LEAD) & (np.nan_to_num(SC._med(low, 1), nan=100) <= BETTER_BELOW)
    places = []
    for i, j in SC._runs(good, 3):
        x, y = i * SC.WIN, j * SC.WIN
        h = next(((u, v) for u, v in have if u <= x + 5 and v >= y - 5), None)
        if h:
            places.append((max(x, h[0]), min(y, h[1])))
    if ask is not None and places:              # mit Kontrolle: nichts ohne Zustimmung austauschen
        tell = lambda x, y: f"{ff.fmt_time(x, ms=False)} bis {ff.fmt_time(y, ms=False)}: {np.nanmedian(low[int(x // SC.WIN):int(np.ceil(y / SC.WIN))]):.0f} statt " \
                            f"{np.nanmedian(b[int(x // SC.WIN):int(np.ceil(y / SC.WIN))]):.0f} Punkte"
        flip = lambda t: " → ".join((t.split(": ")[0] + ": jetzt " + t.split(": ")[1].split(" statt ")[0], "dann " + t.split(" statt ")[1]))
        if len(places) <= 5:
            places = [p for p in places if ask(f"Die {second['name'][0].lower() + second['name'][1:]} klingt hier deutlich besser:\n\n{flip(tell(*p))}\n\nDiese Stelle daraus nehmen?")]
        elif not ask(f"Die {second['name'][0].lower() + second['name'][1:]} klingt an {len(places)} Stellen deutlich besser:\n\n" + "\n".join(flip(tell(*p)) for p in places[:12]) + "\n\nAlle diese Stellen daraus nehmen?"):
            places = []
    out, sec = [dict(s) for s in segs], 0.0
    for x, y in places:
        new = []
        for s in out:
            u, v = max(x, s["a"]), min(y, s["b"])
            if s["src"] != "de" or s.get("room") or v - u < 5:
                new.append(s)
                continue
            u, v = (CT.pause_near(pG, t + s["d"], 4.0) - s["d"] if s["a"] + 1 < t < s["b"] - 1 else t for t in (u, v))
            plain = {k: z for k, z in s.items() if k not in ("check", "bridge", "level_jump", "moved_in", "moved_out")}
            if u > s["a"]:
                new.append(dict(s, b=u))
            if new and new[-1].get("better") and abs(new[-1]["b"] - u) < 1e-6:          # dieselbe Aufnahme läuft einfach weiter
                new[-1]["b"] = v
            else:
                new.append(dict({k: z for k, z in plain.items() if k != "d"}, src="en", key=None, a=u, b=v, alt=second["n"], better=True, gain=gain, xf=0.06))
            if v < s["b"]:
                new.append(dict(plain, a=v, xf=0.06))
            sec += v - u
        out = new
    if sec:
        res["better"] = [(s["a"], s["b"]) for s in out if s.get("better")]
        log(f"Bessere Aufnahme: An {len(res['better'])} Stelle(n), zusammen {sec:.0f} s, klingt die {second['n'] + 1}. Fassung deutlich besser und wird genommen ("
            + ", ".join(ff.fmt_time(x, ms=False) for x, _ in res["better"][:8]) + ").")
    else:
        log(f"Bessere Aufnahme: Aus der {second['n'] + 1}. Fassung wird nichts genommen, weil sie nirgends deutlich besser klingt oder du es nicht wolltest.")
    return out


BETTER_LEAD, BETTER_BELOW = 25, 75       # Punkte (scenes.points): so viel besser muss die zweite klingen, so schlecht die erste


def _splice_second(job, da, res, segs, second, SR, log, T, ask=None):
    """Stellen mit Referenz-Ton durch die zweite Fassung ersetzen, soweit sie dort vorhanden sind."""
    have = [(s["a"], s["b"]) for s in second["segs"] if s["src"] == "de" and not s.get("video_bad")]
    # Pegel: beide Fassungen dort vergleichen, wo sie dieselbe Stelle haben
    e1 = res.get("envG")
    if e1 is None or not len(e1):
        e1 = _envelope(ff.read_all_mono(job.de_path, da["rel"], A.AN_SR, de_pre(job, res["ratio"], da)))
    e2 = _envelope(ff.read_all_mono(second["path"], 0, A.AN_SR))
    diff = []
    for s in segs:
        if s["src"] != "de":
            continue
        for a, b in have:
            i = np.arange(int(max(a, s["a"]) * ENV_HZ), int(min(b, s["b"]) * ENV_HZ))
            j = i + int(round(s["d"] * ENV_HZ))
            ok = (i < len(e2)) & (j >= 0) & (j < len(e1))
            x, y = e1[j[ok]], e2[i[ok]]
            loud = (x > -45) & (y > -45)
            diff.append(x[loud] - y[loud])
    diff = np.concatenate(diff) if diff else np.zeros(0)
    gain = float(np.clip(np.median(diff), -20, 20)) if len(diff) > 5 * ENV_HZ else 0.0
    out, n, sec = [], 0, 0.0
    for s in segs:
        if s["src"] != "en" or s.get("alt") or s.get("glitch") or s.get("edited_src"):
            out.append(dict(s))
            continue
        pos = s["a"]
        for a, b in have:
            a, b = max(a, pos), min(b, s["b"])
            if a - pos < 0.3:
                a = pos
            if s["b"] - b < 0.3 and b > a:
                b = s["b"]
            if b - a < 0.8:
                continue
            if a > pos:
                out.append(dict(s, a=pos, b=a))
            out.append(dict({k: v for k, v in s.items() if k not in ("check", "bridge", "level_jump")}, a=a, b=b, alt=second["n"],
                            gain=gain, xf=max(0.02, s.get("xf", 0.02))))
            n, sec, pos = n + 1, sec + b - a, b
        if s["b"] - pos > 1e-4:
            out.append(dict(s, a=pos, xf=s.get("xf", 0.02) if pos == s["a"] else 0.02))
    if job.de2_better:
        T.update(0.98, "Klang beider Fassungen wird verglichen")
        out = _take_better(job, da, res, out, second, have, gain, log, ask)
    out = _to_samples(fix_edited(out, res, job), SR)
    for s in out:
        if s.get("alt"):
            s["src0"] = s["n0"] - int(round(job.shift_ms / 1000 * SR))
    log(f"{second['name']}: {n} Stelle(n), zusammen {sec:.1f} s, statt Referenz-Ton eingesetzt (Pegel {gain:+.1f} dB)." if n else
        f"{second['name']}: Die fehlenden Stellen gibt es auch dort nicht.")
    return out


def _frame_info(job, ea, da, en_info, de_info, res):
    """Wo die Standbilder für das Prüf-Fenster herkommen (Datei + Zeitumrechnung)."""
    fi = dict(ratio=float(res["ratio"]), en_video=None, en_off=0.0, de_video=None, de_off=0.0)
    if job.video_path:
        try:
            if ff.probe(job.video_path)["video"]:
                fi["en_video"] = job.video_path
        except Exception as e:      # noqa: BLE001
            ff.dbg(f"[Hinweis] pipeline:2051 ignoriert: {e}")
    elif en_info["video"]:
        fi["en_video"], fi["en_off"] = job.en_path, ea["start_time"] - en_info["start_time"]
    if de_info["video"]:
        fi["de_video"], fi["de_off"] = job.de_path, da["start_time"] - de_info["start_time"]
    return fi


# ---------------------------------------------------------------------------
# Projekt (gespeicherte Analyse)
# ---------------------------------------------------------------------------
PROJECT_VERSION = 1
SEG_KEYS = ("src", "a", "b", "d", "key", "gain", "xf", "glitch", "bridge", "reorder", "keep_short", "err", "soft_in",
            "run", "pid", "bid", "moved_in", "moved_out", "vmatch", "video_bad", "check", "level_jump", "manual", "edited_src", "anchor", "room")


def _fileinfo(path):
    try:
        st = os.stat(path)
        return dict(path=path, size=st.st_size, mtime=int(st.st_mtime))
    except OSError:
        return dict(path=path)


def save_project(path, job, res, segs, warns):
    import json
    jd = asdict(job)
    jd["deepl_key"] = ""
    jd["project_file"] = ""
    plan = [{k: p.get(k) for k in ("start", "end", "d", "d_fine", "ncc", "n_anchor", "by_picture", "by_sound", "d_spread_ms", "cut_in",
                                    "cut_out", "reorder", "kind_in", "pid", "extra", "cut_video_ms")}
            for p in res["plan"]]
    data = dict(version=PROJECT_VERSION, program="DubSync", created=time.strftime("%Y-%m-%d %H:%M:%S"),
                job=jd, sources=dict(en=_fileinfo(job.en_path), de=_fileinfo(job.de_path)),
                ratio=[res["ratio"].numerator, res["ratio"].denominator], tempo_name=res.get("tempo_name"),
                E_dur=res["E_dur"], G_dur=res["G_dur"], match_frac=res.get("match_frac"),
                plan=plan, errors=res.get("errors", []), transitions=res.get("transitions", []),
                segs=[{k: s_[k] for k in SEG_KEYS if k in s_} for s_ in segs], warns=warns,
                base=[{k: s_[k] for k in SEG_KEYS if k in s_} for s_ in (res.get("base") or [])] or None,
                checks=res.get("checks", []), edit_mode=bool(res.get("edit_mode")),
                ampel=res.get("ampel"), different=res.get("different") or [], patched=bool((res.get("lost") or {}).get("spans")),
                lost={k: res["lost"][k] for k in ("steps", "total")} if res.get("lost") else None)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, default=float)


def load_project(path, job, log, warns):
    import json
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if data.get("version") != PROJECT_VERSION:
        raise RuntimeError("Projektdatei stammt aus einer anderen Programmversion.")
    for k, cur in (("en", job.en_path), ("de", job.de_path)):
        old = data["sources"].get(k, {})
        now = _fileinfo(cur)
        if old.get("size") and now.get("size") and old["size"] != now["size"]:
            raise RuntimeError(f"Die Datei {os.path.basename(cur)} hat sich seit der Analyse geändert – "
                               "bitte neu analysieren.")
    res = dict(plan=data["plan"], ratio=Fraction(*data["ratio"]), tempo_name=data.get("tempo_name", ""),
               E_dur=data["E_dur"], G_dur=data["G_dur"], match_frac=data.get("match_frac", 1.0),
               errors=data.get("errors", []), transitions=data.get("transitions", []), speech_win={}, chunks=[],
               base=data.get("base"), checks=data.get("checks") or [], edit_mode=data.get("edit_mode", False),
               different=data.get("different") or [])
    if data.get("lost"):
        res["lost"] = dict(data["lost"], spans=data.get("patched"))
    for L_, R_ in zip(data["segs"], data["segs"][1:]):          # Meldungen älterer Versionen, die keine sind
        if CK.goes_on(L_, R_):
            R_.pop("level_jump", None)
    warns += [w for w in data.get("warns", []) if w not in warns]
    log(f"Projekt geladen ({data.get('created', '?')}): Analyse wird übernommen.")
    return res, data["segs"]


def fix_edited(segs, res, job):
    """Nach Handänderungen: Lücken/Überlappungen schließen, fehlende Pegel und Überblendungen ergänzen."""
    diffs, glob = _loud_diffs(res)
    out = []
    for s_ in sorted((dict(x) for x in segs if x["b"] - x["a"] > 1e-4), key=lambda x: x["a"]):
        if out:
            s_["a"] = out[-1]["b"]
            if s_["b"] <= s_["a"] + 1e-4:
                continue
        out.append(s_)
    if out:
        out[0]["a"] = 0.0
        out[-1]["b"] = max(out[-1]["b"], res["E_dur"])
    for i, s_ in enumerate(out):
        s_.setdefault("xf", job.xfade_ms / 1000)
        if i == 0:
            s_["xf"] = 0.0
        if "gain" not in s_ or (s_.get("edited_src") and not s_.get("gain_manual")):
            if s_["src"] == "en":          # wie _finalize: Pegelausgleich der Referenz an diese Fassung
                g = seg_gain(res, out, i) if job.loudness else 0.0
                s_["gain"] = g + job.extra_gain_db
            else:
                s_["gain"] = 0.0
        if s_["src"] == "de" and "d" not in s_:
            raise ValueError("deutsches Stück ohne Versatz")
    for i in range(1, len(out)):              # Überblendung höchstens 90 % des kürzeren Nachbarn
        lim = min(out[i - 1]["b"] - out[i - 1]["a"], out[i]["b"] - out[i]["a"])
        out[i]["xf"] = max(0.0, min(out[i]["xf"], lim * 0.9))
    return out


def _to_samples(segs, SR):
    for s_ in segs:
        s_["n0"] = int(round(s_["a"] * SR))
        s_["n1"] = int(round(s_["b"] * SR))
        if s_["src"] == "de":
            s_["src0"] = int(round((s_["a"] + s_["d"]) * SR))
        else:
            s_["src0"] = s_["n0"]
    return segs


# ---------------------------------------------------------------------------
# Untertitel der anzupassenden Fassung auf die Referenz übertragen
# ---------------------------------------------------------------------------
def map_adj_cues(cues, segs, ratio, de_off):
    """cues in Zeit der anzupassenden DATEI -> Zeit der Referenz-Spur (nur deutsche Stücke)."""
    r = float(ratio)
    out = []
    for a, b, txt in cues:
        ga, gb = (a - de_off) * r, (b - de_off) * r
        pieces = []
        for s_ in segs:
            if s_["src"] != "de":
                continue
            lo, hi = s_["a"] + s_["d"], s_["b"] + s_["d"]
            x0, x1 = max(ga, lo), min(gb, hi)
            if x1 - x0 > 0.05:
                pieces.append((x0 - s_["d"], x1 - s_["d"]))
        if not pieces:
            continue
        pieces.sort()
        merged = [list(pieces[0])]
        for p0, p1 in pieces[1:]:
            if p0 - merged[-1][1] < 0.3:
                merged[-1][1] = max(merged[-1][1], p1)
            else:
                merged.append([p0, p1])
        for p0, p1 in merged:
            if p1 - p0 >= 0.3:
                out.append((p0, p1, txt))
    out.sort()
    return out


def _disk_check(job, en_info, dur, fmt, C, SR, bitrate, log, ask, n_tracks, ea=None, da=None, review=False):
    spec = O.FORMATS[fmt]
    if spec["codec"] == "flac":
        audio = SR * C * 3 * dur * 0.65
    elif spec["codec"].startswith("pcm"):
        audio = SR * C * 3 * dur
    else:
        br = int(str(bitrate or "640k").rstrip("k")) * 1000
        audio = br / 8 * dur
    audio *= n_tracks
    need = audio * 2 + 300e6
    # Kopien der beiden Tonspuren (die großen Dateien werden nur einmal gelesen)
    for a_ in (ea, da):
        if a_:
            need += (a_.get("bit_rate") or 1_536_000) / 8 * dur
    if review:              # Vorschau im Kontrollfenster: 3 Spuren Stereo, 24 kHz, 16 Bit
        need += dur * 24000 * 2 * 2 * 3
    if job.mux_mkv:
        vp = job.video_path or job.en_path
        try:
            need += os.path.getsize(vp)
        except OSError:
            pass
    os.makedirs(job.out_dir, exist_ok=True)
    free = shutil.disk_usage(job.out_dir).free
    ff.dbg(f"[Speicher] benötigt ca. {need / 1e9:.2f} GB, frei {free / 1e9:.2f} GB im Zielordner")
    if free < need:
        msg = (f"Im Zielordner sind nur {free / 1e9:.1f} GB frei, benötigt werden voraussichtlich etwa "
               f"{need / 1e9:.1f} GB (fertige Datei, Zwischendateien und Vorschau im Kontrollfenster).")
        if ask is None or not ask(msg + "\n\nTrotzdem starten?"):
            raise RuntimeError(msg + " Bitte Platz schaffen oder einen anderen Zielordner wählen.")


def _run_job(job, log, progress, dbg_lines, t_start, ask=None, review=None):
    from_project = bool(job.project_file)
    want_speech = bool(job.speech_cuts) and not from_project
    want_subs = job.subs_mode == "auto"
    want_review = bool(job.review and review)
    second = ["second"] if _versions(job) else []
    job._ask = ask
    if abs(job.shift_ms) > 2000:
        raise RuntimeError("Der Versatz der ganzen Spur darf höchstens 2000 ms betragen.")
    if from_project:
        keys = ["probe"] + second + (["subs"] if want_subs else []) + (["review"] if want_review else []) + \
            ["build"] + (["mux"] if job.mux_mkv else []) + ["verify"]
    else:
        keys = ["probe", "en", "de"] + (["vid"] if job.video_match else []) + ["offs", "fine"] + \
            ["errs", "check"] + \
            (["speech"] if want_speech else []) + second + (["subs"] if want_subs else []) + \
            (["review"] if want_review else []) + ["build"] + (["mux"] if job.mux_mkv else []) + ["verify"]
    T = Tracker(progress, keys, {"en": f"Referenz-Spur ({RN(job)}) einlesen",
                                 "de": f"Anzupassende Spur ({AN(job)}) einlesen, Tempo prüfen"})
    T.begin("probe", "Dateien werden untersucht")
    ff.dbg(f"[Auftrag] {asdict(job) | {'deepl_key': '***' if job.deepl_key else ''}}")
    ff.dbg(f"[System] ffmpeg: {ff.FFMPEG}, soxr: {ff.has_soxr()}, CPU-Threads: {os.cpu_count()}")
    warns = []
    en_info = ff.probe(job.en_path)
    de_info = ff.probe(job.de_path)
    job._fps_hint = _fps_ratio(en_info, de_info)
    if job.en_track >= len(en_info["audio"]) or job.de_track >= len(de_info["audio"]):
        raise RuntimeError("Gewählte Tonspur existiert nicht.")
    ea = en_info["audio"][job.en_track]
    da = de_info["audio"][job.de_track]
    extra = [de_info["audio"][x] for x in job.extra_tracks
             if 0 <= x < len(de_info["audio"]) and x != job.de_track]
    if job.ts_gapfill:
        job._en_ts = "mpegts" in en_info.get("format_name", "")
        job._de_ts = "mpegts" in de_info.get("format_name", "")
        if job._en_ts or job._de_ts:
            log("TV-Aufnahme (MPEG-TS) erkannt: Lücken im Datenstrom werden anhand der Zeitstempel "
                "in der richtigen Länge aufgefüllt.")
    job._vid_ok = False
    job._vfp = None
    if job.video_match and not from_project:
        vref_info = en_info if en_info["video"] else (ff.probe(job.video_path) if job.video_path else None)
        if vref_info and vref_info["video"] and de_info["video"]:
            job._vid_ok = True
            job._vref_path, job._vref_info, job._de_info = vref_info["path"], vref_info, de_info
            job._ea_off = ea["start_time"] - en_info["start_time"] if vref_info is en_info else 0.0
            job._da_off = da["start_time"] - de_info["start_time"]
        else:
            log("Bildabgleich nicht möglich (eine der Dateien hat kein Video) – es wird nur der Ton verglichen.")
    try:
        tech = TI.compare(TI.read(job.en_path), TI.read(job.de_path), job.en_track, job.de_track)
        for n_ in tech["notes"]:
            log("Quellen: " + n_)
    except (RuntimeError, ValueError, KeyError) as e:       # nur eine Zusatzangabe für den Bericht
        ff.dbg(f"[Quellen] Vergleich nicht möglich: {e}")
        tech = None
    pics = _look_at_pictures(en_info, de_info) if job.video_match else None
    log(f"Referenz ({RN(job)}): {ff.describe_audio(ea)}")
    log(f"Anzupassen ({AN(job)}): {ff.describe_audio(da)}")
    for x in extra:
        log(f"Zusätzlich anzupassen: {ff.describe_audio(x)}")

    if job.dialog_check and not from_project and not getattr(job, "_lang_ok", False):
        T.update(0.4, "Gesprochene Sprache wird erkannt")
        _check_language(job, da, log, warns, ask)

    fmt = O.resolve_format(job.fmt, da)
    spec = O.FORMATS[fmt]
    C = O.resolve_channels(job.channels, da)
    if C > spec["maxch"]:
        warns.append(f"{fmt} kann höchstens {spec['maxch']} Kanäle – es wird auf "
                     f"{O.LAYOUTS[spec['maxch']]} heruntergemischt.")
        C = spec["maxch"]
    layout = O.LAYOUTS[C]
    SR = job.sample_rate or (48000 if da["sample_rate"] >= 48000 or ea["sample_rate"] >= 48000 else 44100)
    if spec.get("srs") and SR not in spec["srs"]:
        SR = 48000 if 48000 in spec["srs"] else spec["srs"][-1]
    same = job.fmt == O.SAME_AS_GERMAN and da["codec"] in ("ac3", "eac3", "dts", "aac", "opus", "mp3")
    bitrate = job.bitrate or O.default_bitrate(fmt, C, da, same)
    log(f"Ziel: {fmt}, {layout}, {SR} Hz" + (f", {bitrate}" if bitrate else ""))
    if da["codec"] == "truehd" or "MA" in (da.get("profile") or "") or "X" in (da.get("profile") or ""):
        warns.append("Die anzupassende Quelle ist ein HD-/Objekt-Format (TrueHD/Atmos/DTS-HD/DTS:X). "
                     "Es wird als PCM verarbeitet; Atmos-/DTS:X-Objektdaten können nicht erhalten werden.")
    _disk_check(job, en_info, ea["duration"] or en_info["duration"], fmt, C, SR, bitrate, log, ask, 1 + len(extra),
                ea=ea, da=da, review=want_review)
    stem = safe_name(job.out_name) or default_name(job.en_path, job.adj_lang, job.de_path)
    if job.film_folder and not job.clip:
        job.out_dir = LI.folder_for(job.out_dir, stem, "film")
    os.makedirs(job.out_dir, exist_ok=True)
    goal = os.path.join(job.out_dir, stem)
    for p_ in (job.en_path, job.de_path, job.video_path, *(x_ for x_, _ in _versions(job))):
        if p_ and any(os.path.exists(goal + e_) and os.path.samefile(p_, goal + e_) for e_ in (".mkv", ".mp4", "." + spec["ext"])):
            raise RuntimeError(f"Der Name der neuen Datei ist derselbe wie der einer Quelle ({os.path.basename(p_)}). "
                               "Bitte einen anderen Namen oder Zielordner wählen.")

    # Zwischenordner gleich zu Beginn: dort landen auch die Kopien der Tonspuren
    tmp = os.path.join(job.out_dir, f"_{stem}_tmp")
    os.makedirs(tmp, exist_ok=True)
    job._tmp = tmp
    holes = _patch_audio(job, de_info, [da] + extra, tmp, log, T, warns)

    # --- Analyse ---------------------------------------------------------
    if from_project:
        res, segs = load_project(job.project_file, job, log, warns)
        _to_samples(segs, SR)
    else:
        res = _analyze(job, ea, da, log, T)
        slope = _fine(job, ea, da, res, SR, layout, C, log, T, want_speech, want_subs)
        # Unter 15 Millionstel sind es auch in zwei Stunden höchstens 0,1 s, und der Feinabgleich zieht das ohnehin nach
        if abs(slope) > 15e-6 and job.tempo_auto:
            s_ = 1 + slope
            newr = Fraction(float(res["ratio"]) / s_).limit_denominator(1000000)
            log(f"Leichte Tempoabweichung erkannt ({slope * 1e6:+.1f} ppm) – Analyse wird mit Faktor "
                f"{float(newr):.7f} wiederholt.")
            res = _analyze(job, ea, da, log, T, forced_ratio=newr)
            res["tempo_name"] = f"individuell ({float(newr):.6f})"
            slope = _fine(job, ea, da, res, SR, layout, C, log, T, want_speech, want_subs)
        for p_, r_, n_ in ((job.en_path, ea["rel"], RN(job)), (job.de_path, da["rel"], AN(job))):
            if ff.read_note(p_, r_):
                warns.append(f"Quelle {n_} ({os.path.basename(p_)}): {ff.read_note(p_, r_)}.")
                log("Achtung: " + warns[-1])
        if abs(slope) > 4e-6:
            warns.append(f"Restliche Tempoabweichung von {slope * 1e6:+.1f} ppm (≈ "
                         f"{abs(slope) * res['E_dur'] * 1000:.0f} ms über den Film).")
        sound = _read_sound(job, ea, da, res, T)
        if holes:
            res["lost"] = _known_losses(job, res, sound, holes)
        lossy = not holes and _close_losses(job, res, sound, log, T, warns)
        drifting = lossy or _follow_sound(res, sound, log, T)
        if not lossy:
            _detect_errors(job, ea, da, res, SR, layout, C, log, T, warns)
        if not drifting:
            _follow_picture(res, log)
            _fill_from_shots(res, sound, log)
            _confirm_by_sound(res, sound, log)
            _ask_neighbours(res, sound, log)
        if not lossy:
            _keep_sentences(res, sound, log)
        res["loose"] = _loose(res["plan"])
        for a_, _ in res["loose"]:
            warns.append(f"Bereich ab {ff.fmt_time(a_)}: Feinabgleich nicht möglich, "
                         "der Ton kann hörbar neben dem Bild liegen – bitte Dialoge prüfen.")
        base = _segments_sec(res, job.err_mode)
        T.begin("check", "Ton und Bild werden gegengeprüft")
        if lossy:
            LS.room_tone(base, res["lost"])
        else:
            base = _prefer_de(job, res, base, log)
        if job.dialog_check and not lossy:
            base = CT.refill(res, base, sound, log, CK.Ctx(res).video_sim)
        checks = CK.find_checks(job, res, base, log, AN(job), RN(job))
        res["base"], res["checks"] = base, checks
        if checks:
            log(f"Prüfrunde: {len(checks)} Prüfpunkt(e) – " + ", ".join(
                f"{c['title']} ({ff.fmt_time(c['a'])})" for c in checks[:6]) + (" …" if len(checks) > 6 else ""))
        else:
            log("Prüfrunde: alles eindeutig, keine Prüfpunkte.")
        if want_speech and not lossy:
            _speech_masks(job, res, log, T, warns)
    if not from_project:
        if job.dialog_check:
            v_ = [CT.voice(x_) for x_ in sound]
            res["voices"] = tuple(v_) if all(x_ is not None for x_ in v_) else None
        segs, dyn = build_segments(job, res, SR, log)
    else:                     # Projekt: gespeicherte Schnittliste unverändert übernehmen
        dyn = []
    if job.shift_ms:
        segs = _to_samples(shifted(segs, job.shift_ms), SR)
        log(f"Ganze Spur um {abs(job.shift_ms):.0f} ms {'später' if job.shift_ms > 0 else 'früher'} gelegt.")
    control = _control(job, ea, da, res, None if from_project else sound, T, log) if job.dialog_check else None
    if not from_project:
        del sound
    if control:
        control(segs)
        try:
            _by_meaning(job, res, segs, getattr(control, "sound", None), getattr(control, "voices", None), log, T)
        except ff.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001 – eine Zusatzkontrolle darf den Auftrag nicht scheitern lassen
            ff.dbg(f"[Bedeutung] Prüfung nicht möglich: {e}")

    def ins_list():
        return [s_ for s_ in segs if s_["src"] == "en" and not s_.get("glitch") and not s_.get("alt")]

    # --- Plausibilität ------------------------------------------------------
    share = sum(s_["b"] - s_["a"] for s_ in ins_list()) / max(1.0, res["E_dur"])
    mf = res.get("match_frac", 1.0)
    ff.dbg(f"[Prüfung] Anteil Referenz-Ton {share * 100:.1f} %, zugeordnete Abschnitte {mf * 100:.0f} %")
    if not from_project:       # bei Projekten steht der Hinweis schon in den übernommenen Hinweisen
        res["different"] = CK.very_different(job, res, segs, en_info, de_info)
    if res.get("different") and not from_project:
        msg_d = ("Die beiden Fassungen sind sehr verschieden: " + ", ".join(res["different"]) +
                 ". Bitte die markierten Stellen besonders genau prüfen.")
        warns.append(msg_d)
        log("Achtung: " + msg_d)
    if share > 0.2 or mf < 0.5:
        res["plaus"] = True
        msg = (f"Auffällig: {share * 100:.0f} % der neuen Spur wären Ton der Referenz ({RN(job)}), "
               f"nur {mf * 100:.0f} % der Abschnitte wurden in der anzupassenden Spur gefunden.\n"
               "Vielleicht ist die falsche Datei, Folge oder Tonspur gewählt.")
        warns.append(msg.replace("\n", " "))
        if ask is not None and not ask(msg + "\n\nTrotzdem fortfahren?"):
            raise ff.Cancelled()

    # --- Ausgabe vorbereiten --------------------------------------------
    video_info = None
    if job.mux_mkv:
        vp = job.video_path or job.en_path
        video_info = en_info if vp == job.en_path else ff.probe(vp)
        if not video_info["video"]:
            warns.append("Die Videoquelle enthält kein Video – es wird nur die Tonspur ausgegeben.")
            video_info = None
    if video_info is not None and video_info["path"] == job.en_path:
        eng_off = ea["start_time"] - video_info["start_time"]
    else:
        eng_off = 0.0

    more = _versions(job)
    second = [x for x in (_second_source(job, res, C, SR, tmp, log, T, warns, p_, t_, n_, len(more)) for n_, (p_, t_) in enumerate(more, 1)) if x]
    for n_, x_ in enumerate(second, 1):
        x_["n"] = n_

    # --- Prüfen vor dem Schreiben ------------------------------------------
    if want_review:
        T.begin("review", "Übergänge werden für die Kontrolle vorbereitet")
        _fetch_boundary_audio(job, ea, da, res, segs, SR, layout, C, T)
        T.update(1.0, "Warte auf Bestätigung im Prüf-Fenster")
        state = dict(dyn=dyn)

        def rebuild():
            sg, dy = build_segments(job, res, SR, lambda m: None)
            state["dyn"] = dy
            return _to_samples(shifted(sg, job.shift_ms), SR)
        col, why = CK.traffic_light(res, segs, res.get("checks", []), _control_words(res))
        edited = review(dict(job=job, res=res, segs=segs, rn=RN(job), an=AN(job), SR=SR,
                             checks=res.get("checks", []), rebuild=rebuild if res.get("base") is not None else None,
                             frames=_frame_info(job, ea, da, en_info, de_info, res),
                             ampel=(col, why), different=res.get("different") or [],
                             edit_mode=bool(res.get("edit_mode")),
                             ea=ea, da=da, tmp=tmp, control=control, second=bool(second),
                             video=dict(path=job.en_path if en_info["video"] else None,
                                        off=ea["start_time"] - en_info["start_time"])))
        if edited is None:
            raise ff.Cancelled()
        dyn = state["dyn"]
        try:                                  # Lern-Daten (nur lokal): Vorschlag gegen Ergebnis, nur Zahlen
            LR.save_record(LR.build_record(job, res, segs, edited, res.get("checks")))
        except Exception as e:      # noqa: BLE001
            ff.dbg(f"[Lernen] Datensatz nicht gespeichert: {e}")
        segs = _to_samples(fix_edited(edited, res, job), SR)
        if control:
            control(segs)
        ff.dbg("[Prüfung] Schnittliste nach Kontrolle übernommen: " +
               ", ".join(f"{s_['src']} {s_['a']:.3f}-{s_['b']:.3f}" for s_ in segs))
    control = None                       # gibt den Ton im Speicher frei
    first_segs = segs
    for x_ in second:
        segs = _splice_second(job, da, res, segs, x_, SR, log, T, ask if want_review else None)
    inserts = ins_list()
    log(f"{len(inserts)} Stelle(n) mit Ton der Referenz ({RN(job)}), insgesamt "
        f"{sum((s_['n1'] - s_['n0']) for s_ in inserts) / SR:.1f} s.")
    for s_ in inserts:
        log(f"  {RN(job)} {ff.fmt_time(s_['a'])} – {ff.fmt_time(s_['b'])} "
            f"({(s_['n1'] - s_['n0']) / SR:.3f} s, Pegel {s_['gain']:+.1f} dB)" +
            next((" – " + w_["why"] for w_ in res.get("why") or [] if abs(w_["a"] - s_["a"]) < 0.05), ""))
    for x_ in res.get("dialog") or []:
        warns.append(f"{ff.fmt_time(x_['a'], ms=False)}–{ff.fmt_time(x_['b'], ms=False)}: {CT.text(x_, AN(job))} – bitte ansehen.")
    for a_, b_ in res.get("silent") or []:
        warns.append(f"{ff.fmt_time(a_, ms=False)}–{ff.fmt_time(b_, ms=False)}: Im Original wird hier gesprochen, in der neuen "
                     "Spur nicht – bitte anhören.")
    if job.save_project and not from_project:
        try:
            pj = os.path.join(job.out_dir, f"{stem}.dubsync.json")
            save_project(pj, job, res, shifted(first_segs, -job.shift_ms), warns)     # der Versatz gilt nur für diese Ausgabe
            log(f"Analyse gespeichert: {os.path.basename(pj)} (über „Projekt laden“ wiederverwendbar)")
        except Exception as e:
            ff.dbg(f"[Projekt] Speichern fehlgeschlagen: {e}")

    # --- Untertitel -----------------------------------------------------------
    image_subs = []
    sub_sets = []   # [(cues in Zeit der Referenz-Spur, sprache3, titel, forced)]
    if job.subs_mode != "none" and inserts:
        try:
            if job.subs_mode == "auto":
                if not res.get("speech_win"):
                    _fetch_insert_audio(job, ea, res, segs, SR, layout, C, T)
                for lang, cues in _auto_subs(job, res, segs, log, T, warns).items():
                    if cues:
                        sub_sets.append((cues, TR.BY_CODE[lang][2],
                                         f"Forced – {TR.lang_name(lang)} (automatisch)", True))
            else:
                if job.subs_mode == "track":
                    src = video_info or (ff.probe(job.video_path) if job.video_path else en_info)
                    sinfo = src["subs"][job.subs_track]
                    sub_lang = sinfo["lang"] if sinfo["lang"] != "und" else TR.iso3(job.adj_lang)
                    cues = O.extract_sub_track(src["path"], job.subs_track, tmp)
                else:
                    sub_lang = TR.iso3(job.adj_lang)
                    cues = O.parse_srt(O.read_text_file(job.subs_file))
                fc = O.forced_cues(cues, [(s_["a"], s_["b"]) for s_ in inserts], eng_off)
                if fc:
                    sub_sets.append((fc, sub_lang, f"Forced (Stellen in {RN(job)})", True))
                else:
                    warns.append("Für die eingefügten Stellen wurden keine passenden Untertitel gefunden.")
        except ff.Cancelled:
            raise
        except Exception as e:
            warns.append(f"Untertitel konnten nicht erstellt werden: {e}")
    if job.adj_subs_mode != "none":
        try:
            de_off = da["start_time"] - de_info["start_time"]
            sinfo = de_info["subs"][job.adj_subs_track] if job.adj_subs_mode == "track" else None
            lang3 = sinfo["lang"] if sinfo and sinfo["lang"] != "und" else TR.iso3(job.adj_lang)
            if sinfo and sinfo["codec"] in SS.IMAGE:
                cues = mc = None
                if not video_info:
                    warns.append("Bild-Untertitel lassen sich nur in eine Filmdatei übernehmen, nicht einzeln speichern.")
                else:
                    pth = os.path.join(tmp, "subs_bild.mks")
                    n0, n1 = SS.move_images(job.de_path, job.adj_subs_track, sinfo["codec"], segs, res["ratio"], de_off, pth)
                    if n1:
                        image_subs.append((pth, lang3, f"{AN(job)} (angepasst)", False))
                        log(f"Bild-Untertitel ({SS.IMAGE[sinfo['codec']]}) der anzupassenden Fassung übertragen: {n1} von {n0} Paketen.")
                    else:
                        warns.append("Die Untertitel der anzupassenden Fassung passten an keiner Stelle.")
            elif sinfo:
                cues = O.extract_sub_track(job.de_path, job.adj_subs_track, tmp)
            else:
                cues = O.parse_srt(O.read_text_file(job.adj_subs_file))
                if res.get("voices"):                   # eine fremde Datei passt oft nicht zum Film
                    fit = SS.align([((a_ - de_off) * float(res["ratio"]), (b_ - de_off) * float(res["ratio"]), t_) for a_, b_, t_ in cues], res["voices"][1], CT.HZ)
                    log("Untertitel-Datei geprüft: " + SS.words(fit))
                    if fit and fit["sure"] and SS.words(fit) != "Die Untertitel passen zum Film.":
                        cues = SS.corrected(cues, dict(fit, shift=fit["shift"] / float(res["ratio"])))
                        log("Die Zeiten wurden berichtigt.")
                    elif fit and not fit["sure"]:
                        warns.append("Die Untertitel-Datei passt nicht erkennbar zur anzupassenden Fassung – bitte prüfen.")
            if cues is not None:
                mc = map_adj_cues(cues, segs, res["ratio"], de_off)
            if cues is None:
                pass
            elif mc:
                sub_sets.append((mc, lang3, f"{AN(job)} (angepasst)", False))
                log(f"Untertitel der anzupassenden Fassung übertragen: {len(mc)} von {len(cues)} Zeilen.")
            else:
                warns.append("Die Untertitel der anzupassenden Fassung passten an keiner Stelle.")
        except Exception as e:
            warns.append(f"Untertitel der anzupassenden Fassung konnten nicht übertragen werden: {e}")
    sub_files = []
    for n, (cues, lang3, title, forced) in enumerate(sub_sets):
        if video_info:
            pth = os.path.join(tmp, f"subs_{n}.srt")
            O.write_srt(cues, pth)
        else:
            pth = os.path.join(tmp, f"{stem}.{'forced.' if forced else ''}{lang3}.srt")
            O.write_srt([(a + eng_off, b + eng_off, t) for a, b, t in cues], pth)
        sub_files.append((pth, lang3, title, forced))
        log(f"Untertitel „{title}“: {len(cues)} Zeilen.")
    sub_files += image_subs
    n_forced = sum(len(c) for c, _, _, f in sub_sets if f)

    # Alles entsteht im Zwischenordner und kommt erst nach der Kontrolle an seinen Platz: Ein Abbruch lässt so weder
    # Unfertiges zurück noch beschädigt er eine Datei, die es unter diesem Namen schon gibt
    prev_dir = os.path.join(tmp, "Hoerproben") if job.previews else None

    # --- Zusammenbau ------------------------------------------------------
    T.begin("build", "Encoder wird geprüft")
    delay = calibrate_delay(fmt, C, SR, bitrate, tmp, video_info is not None)
    if delay:
        log(f"Encoder-Verzögerung {delay} Samples ({delay / SR * 1000:.2f} ms) wird ausgeglichen.")
    total_s = segs[-1]["n1"] / SR
    tracks = [(da, track_title(job), TR.iso3(job.adj_lang))]
    for n, x in enumerate(extra, 2):
        tracks.append((x, (x.get("title") or f"{AN(job)} #{n}") + " (angepasst)",
                       x["lang"] if x["lang"] != "und" else TR.iso3(job.adj_lang)))
    audio_files = []
    prev_files = []
    n_out = 0
    alt = [x_["path"] for x_ in second]
    if job.declip:
        for ti, (dx, *_) in enumerate(tracks):
            o_ = os.path.join(tmp, f"entzerrt_{ti}.mka")
            s_ = RS.declip(job.de_path, dx["rel"], dx, o_, [TS_FIX] if job._de_ts else (),
                           lambda f: T.update(0.0, f"Übersteuerte Spitzen werden rekonstruiert ({f * 100:.0f} %)"))
            _use_copy(job.de_path, dx["rel"], o_)
            log(f"Übersteuerung der Fassung {AN(job)}: " + (f"abgeschnittene Spitzen an Stellen von zusammen {s_:.0f} s rekonstruiert." if s_ else "keine gefunden."))
    if job.restore:
        for ti, (dx, *_) in enumerate(tracks):
            o_ = os.path.join(tmp, f"aufgefrischt_{ti}.flac")
            RS.clean(job.de_path, dx["rel"], dx, o_, job.restore, [TS_FIX] if job._de_ts and not job.declip else (),
                     lambda f, ti=ti: T.update(0.45 * (ti + f) / len(tracks), "Alter Ton wird aufgefrischt"))
            _use_copy(job.de_path, dx["rel"], o_)
        log(f"Ton der Fassung {AN(job)} aufgefrischt (" + ("vorsichtig" if job.restore == "light" else "kräftig") +
            "): Rauschen, Brummen und Knackser gemindert.")
    b0 = 0.45 if job.restore else 0.0
    leads = {}
    for ti, (dx, title, lang3) in enumerate(tracks):
        d_copy = _copy_offset(job, dx, segs if ti == 0 else first_segs, res, SR) if video_info and not holes else None
        if d_copy is not None:
            out_x = os.path.join(tmp, f"{stem}.kopie{ti + 1}.{dx['codec']}")
            T.update(b0 + (1 - b0) * ti / len(tracks), "Tonspur wird unverändert übernommen")
            lead = O.copy_packets(job.de_path, dx["rel"], dx["codec"], d_copy, res["E_dur"], eng_off, out_x)
            if lead is not None:
                leads[ti] = lead
                audio_files.append((out_x, lang3, title))
                if ti == 0:
                    n_out = segs[-1]["n1"]
                    res["copied"] = True
                log((f"Spur {ti + 1}: " if len(tracks) > 1 else "") + f"Nichts zu schneiden: Der Ton wird unverändert übernommen, ohne Neukodieren (Versatz {d_copy:+.3f} s).")
                continue
        sg_x = segs if ti == 0 else first_segs          # weitere Spuren (z. B. Kommentar) gibt es in der zweiten Fassung nicht
        Cx = C if ti == 0 or job.channels != "auto" else min(spec["maxch"], O.resolve_channels("auto", dx))
        layx = O.LAYOUTS[Cx]
        brx = bitrate if Cx == C else (job.bitrate or O.default_bitrate(fmt, Cx, dx, same))
        dl = delay if Cx == C else calibrate_delay(fmt, Cx, SR, brx, tmp, video_info is not None)
        out_x = os.path.join(tmp,
                             f"{stem}.{spec['ext']}" if ti == 0 else f"{stem}.spur{ti + 1}.{spec['ext']}")
        wcmd = O.writer_cmd(fmt, Cx, SR, brx, out_x, lang=lang3, title=title)
        a_, b_ = b0 + (1 - b0) * ti / len(tracks), b0 + (1 - b0) * (ti + 1) / len(tracks)
        up, curve = 0.0, None
        if job.boost or job.dynamics or job.declip:
            mid = a_ + (b_ - a_) * 0.35
            lp = _level_plan(job, ea, dx, res, sg_x, SR, layx, Cx,
                                 lambda f, a_=a_, mid=mid: T.update(a_ + (mid - a_) * f, "Pegel der neuen Spur wird gemessen"),
                                 alt, ti == 0)
            up, peak, aim, have, curve = (lp[k] for k in ("up", "peak", "aim", "have", "curve"))
            a_ = mid
            which = f"Spur {ti + 1}: " if len(tracks) > 1 else ""
            if aim is not None and have is not None:
                log(f"{which}Lautheit {have:.1f} → {lp['after']:.1f} LUFS (Ziel {aim:.1f}), Änderung {up:+.1f} dB.")
                if aim - lp["after"] > 1.0:
                    warns.append(f"{which}Das Lautheitsziel von {aim:.1f} LUFS geht nicht ohne hörbares Übersteuern. Die neue Spur hat {lp['after']:.1f} LUFS.")
            elif up:
                log(f"{which}Neue Spur um {up:+.1f} dB geändert (höchster Pegel {peak:.1f} → {min(BOOST_PEAK if curve else 0.0, peak + up):.1f} dB).")
            elif job.boost:
                log(f"{which}Lautstärke bleibt: Die neue Spur ist schon voll ausgesteuert (höchster Pegel {peak:.1f} dB).")
            if job.dynamics and ti == 0:
                log(f"{which}Leise Dialoge: {lp['lifted']} Äußerungen angehoben." if lp["lifted"] else f"{which}Leise Dialoge: nichts anzuheben, alle Stimmen sind ähnlich laut.")
                res["lifted"] = lp["lifted"]
            if lp["cut"] >= 0.5:
                log(f"{which}Einzelne Spitzen um bis zu {lp['cut']:.1f} dB begrenzt, damit nichts übersteuert.")
            if lp["cut"] > DY.LIMIT_MAX + 2:
                warns.append(f"{which}Die Anhebung um {up:.1f} dB übersteuert laute Stellen, sie wurden um bis zu {lp['cut']:.0f} dB begrenzt. Ohne "
                             f"Begrenzen gehen höchstens {max(0.0, BOOST_PEAK - peak):.1f} dB.")

        def prog_build(f, a_=a_, b_=b_, ti=ti):
            T.update(a_ + (b_ - a_) * f, (f"Spur {ti + 1}/{len(tracks)}: " if len(tracks) > 1 else "") +
                     f"{ff.fmt_time(f * total_s, ms=False)} von {ff.fmt_time(total_s, ms=False)} geschrieben")
        tones = _tones(job, ea, dx, res, sg_x, SR, layx, Cx, alt)
        if tones and ti == 0:
            res["tone"] = "; ".join(("Stücke aus der zweiten Fassung: " if k == "alt1" else f"Stücke aus der {int(k[3:]) + 1}. Fassung: " if k.startswith("alt") else f"Stücke aus {RN(job)}: ") + t.text() for k, t in tones.items())
            log("Eingesetzte Stücke im Klang angeglichen. " + res["tone"] + ".")
        nx, pf = _assemble(job, ea, dx, res, sg_x, SR, layx, Cx, wcmd, prev_dir if ti == 0 else None,
                           prog_build, dl, up, alt, tones, curve)
        if ti == 0:
            n_out, prev_files = nx, pf
        audio_files.append((out_x, lang3, title))
    log(f"Länge neue Spur: {ff.fmt_time(n_out / SR)} (Referenz: {ff.fmt_time(res['E_dur'])})")
    with ThreadPoolExecutor(2) as ex:
        fs = ex.submit(track_loudness, audio_files[0][0], 0), ex.submit(track_loudness, job.en_path, ea["rel"], en_pre(job))
        res["loud"] = dict(new=fs[0].result(), ref=fs[1].result())
    if None not in res["loud"].values():
        gap = res["loud"]["new"] - res["loud"]["ref"]
        log(f"Lautheit: neue Spur {res['loud']['new']:.1f} LUFS, Referenz {res['loud']['ref']:.1f} LUFS.")
        if abs(gap) >= 4 and not job.boost:
            warns.append(f"Die neue Spur ist {abs(gap):.0f} dB {'lauter' if gap > 0 else 'leiser'} als der Originalton. Mit der Einstellung "
                         "„So laut wie der Originalton“ gleicht DubSync das an.")

    # --- Kapitel + MKV -----------------------------------------------------
    final, plan = audio_files[0][0], None
    if video_info:
        T.begin("mux", "Video, Ton und Untertitel werden zusammengefügt")
        plan = O.plan_tracks(video_info, audio_files, sub_files, job.keep_orig, job.default_audio,
                             orig_names(job, video_info["audio"]), job.tracks)
        if job.keep_langs and not job.tracks:
            plan, gone = O.only_langs(plan, video_info, job.keep_langs)
            if gone:
                log(f"Nur gewünschte Sprachen behalten: {gone} Spur(en) der Referenz weggelassen.")
        if job.tracks:
            log(f"Spuren nach Auswahl: {len(plan[0])} Ton, {len(plan[1])} Untertitel.")
        chap = None
        moved = SS.move_chapters([dict(c, start=c["start"] - de_info["start_time"]) for c in de_info["chapters"]], segs, res["ratio"], da["start_time"] - de_info["start_time"]) \
            if job.chapters and len(de_info["chapters"]) > 1 else []
        own = [c["start"] - video_info["start_time"] for c in video_info["chapters"]]
        if moved and len(own) > 1:
            log(f"Kapitel verglichen: {SS.same_chapters([t_ + eng_off for t_, _ in moved], own)} von {len(moved)} der Fassung {AN(job)} gibt es auch in der Referenz. Es gelten die der Referenz.")
        elif moved:
            log(f"Kapitel: Die Referenz hat keine, {len(moved)} werden aus der Fassung {AN(job)} übernommen.")
        if job.chapters and (inserts or moved and len(own) <= 1):
            chs = [(c["start"] - video_info["start_time"], c["title"] or f"Kapitel {i + 1}")
                   for i, c in enumerate(video_info["chapters"])]
            if len(own) <= 1 and moved:
                chs = [(t_ + eng_off, n_ or f"Kapitel {i + 1}") for i, (t_, n_) in enumerate(moved)]
            if not chs:
                chs.append((0.0, "Anfang"))
            for n, s_ in enumerate(inserts, 1):
                chs.append((s_["a"] + eng_off, f"{RN(job)} eingefügt #{n} ({(s_['b'] - s_['a']):.1f} s)"))
                if s_["b"] < res["E_dur"] - 1:
                    chs.append((s_["b"] + eng_off, f"{AN(job)} weiter (nach #{n})"))
            chap = os.path.join(tmp, "chapters.txt")
            O.write_chapters(chap, chs, video_info["duration"])
        final = os.path.join(tmp, "fertig", f"{stem}.mkv")
        os.makedirs(os.path.dirname(final), exist_ok=True)
        meta = dict(job.mkv_ids or ())
        if job.mkv_title.strip():
            meta["title"] = job.mkv_title.strip()
        O.mux_mkv(video_info, audio_files, eng_off, final, plan, sub_files, chap, progress=lambda f: T.update(f), meta=meta, leads=leads)
        T.update(1.0)

    # --- Kontrolle der fertigen Datei, unbenutzte Teile, Ampel ---------------
    T.begin("verify", "Fertige Datei wird eingelesen")
    log("Kontrolle der fertigen Datei:")
    try:
        fc = _verify_output(job, final, audio_files, video_info, plan, res, segs, log,
                            lambda f, txt="Fertige Datei wird geprüft": T.update(f, txt), eng_off)
    except ff.Cancelled:
        raise
    except Exception as e:
        fc = dict(ok=False, lines=[], problems=[f"Kontrolle nicht möglich: {e}"])
        log(f"  ✗ Kontrolle nicht möglich: {e}")
    res["final_check"] = fc
    if not fc["ok"]:
        warns.append("Kontrolle der fertigen Datei: " + "; ".join(fc["problems"]))
    T.update(1.0)
    CK.unused_report(res, segs, AN(job), warns)
    try:
        T.update(1.0, "Übergänge werden benotet")
        new_rel = next((i_ for i_, p_ in enumerate(plan[0]) if p_["new"] == 0), 0) if plan else 0
        with ThreadPoolExecutor(2) as ex:
            x_ = ex.submit(ff.read_all_mono, final, new_rel, TN.SR)
            y_ = ex.submit(ff.read_all_mono, job.en_path, ea["rel"], TN.SR, en_pre(job))
            res["cuts"] = TN.rate(x_.result(), y_.result(), segs)
        log(TN.summary(res["cuts"]))
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 – eine Zugabe
        ff.dbg(f"[Übergänge] nicht benotet: {e}")
    if job.previews and res.get("dialog"):
        os.makedirs(prev_dir, exist_ok=True)
        for n, x_ in enumerate(res["dialog"][:20], 1):
            f_ = os.path.join(prev_dir, f"Dialog_{n:02d}.wav")
            if CT.snippet(final, next(i_ for i_, p_ in enumerate(plan[0]) if p_["new"] == 0) if plan else 0, (x_["a"] + x_["b"]) / 2, f_, start=eng_off if video_info else 0.0):
                x_["wav"] = f_
    if video_info and job.trim and not job.clip and fc["ok"]:
        x0, x1 = _foreign_ends(segs, res["E_dur"])
        if x0 or x1 < res["E_dur"]:
            T.update(1.0, "Fremder Anfang und Schluss werden abgeschnitten")
            cut = os.path.join(tmp, "fertig", f"{stem}.zugeschnitten.mkv")
            at = O.trim(final, cut, x0 + eng_off if x0 else 0.0, x1 + eng_off if x1 < res["E_dur"] else video_info["duration"])
            os.replace(cut, final)
            res["trimmed"] = (at, x1)
            log(f"Zugeschnitten: Der Film beginnt jetzt bei {ff.fmt_time(at, ms=False)} der Referenz" + (f" und endet bei {ff.fmt_time(x1, ms=False)}." if x1 < res["E_dur"] else "."))
            warns.append(f"Zeitangaben im Bericht zählen ab dem Beginn der Referenz. Die fertige Datei beginnt {ff.fmt_time(at, ms=False)} später.")
        else:
            log("Zuschneiden: Die Referenz hat keinen fremden Anfang oder Schluss.")
    if video_info and job.container == "mp4":
        T.update(1.0, "Als MP4 speichern")
        mp4 = os.path.join(tmp, "fertig", f"{stem}.mp4")
        try:
            gone = LI.to_mp4(final, mp4)
            final = mp4
            if gone:
                warns.append("MP4 kann nicht alles aufnehmen, weggelassen wurde: " + ", ".join(gone) + ".")
        except RuntimeError as e:
            warns.append(f"Als MKV gespeichert, MP4 geht hier nicht: {str(e).splitlines()[0]}")
    done = [final] if video_info else [a[0] for a in audio_files] + [s_[0] for s_ in sub_files]
    done = [_deliver(p_, os.path.join(job.out_dir, os.path.basename(p_)), not fc["ok"]) for p_ in done]
    for p_ in done:
        if " (neu" in os.path.basename(p_):
            warns.append(f"Die neue Datei heißt „{os.path.basename(p_)}“: Die vorhandene Datei " +
                         ("ist gerade geöffnet." if fc["ok"] else "wurde nicht ersetzt, weil die neue bei der Kontrolle auffiel."))
    final = done[0]
    if job.release is not None and video_info:
        rec = RL.record(job, res, segs, plan, ff.probe(final), video_info, de_info, os.path.splitext(os.path.basename(final))[0])
        tag = rec["audio"][next(i_ for i_, p_ in enumerate(plan[0]) if p_["new"] == 0)]["processing_tag"]
        if "AI-ADAPT" in rec["release_name"] and tag != "AI-ADAPT":      # der Name darf nur nennen, was wirklich geschah
            final = _deliver(final, final.replace("AI-ADAPT", tag), False)
            rec["release_name"] = os.path.splitext(os.path.basename(final))[0]
        log("NFO und Spurdaten: " + ", ".join(os.path.basename(p_) for p_ in RL.write(final, rec)))
    if job.checksum and not job.clip:
        for p_ in [final] if video_info else done:
            log("Prüfsumme: " + os.path.basename(LI.checksum(p_, lambda f: T.update(1.0, f"Prüfsumme wird berechnet ({f * 100:.0f} %)"))))
    log("Fertig: " + (final if video_info else ", ".join(os.path.basename(p_) for p_ in done)))
    old_prev = os.path.join(job.out_dir, f"{stem}_Hoerproben")
    if prev_dir:
        shutil.rmtree(old_prev, ignore_errors=True)
        if os.path.isdir(prev_dir):
            shutil.copytree(prev_dir, old_prev, dirs_exist_ok=True)
        prev_files = [(i_, os.path.join(old_prev, os.path.basename(f_))) for i_, f_ in prev_files]
        for x_ in res.get("dialog") or []:
            if x_.get("wav"):
                x_["wav"] = os.path.join(old_prev, os.path.basename(x_["wav"]))

    # --- Diagnose, Ampel, Bericht ----------------------------------------------
    warns = warns + [w_ for w_ in dyn if w_ not in warns]
    res["picture"] = _picture_findings(job, pics, en_info, de_info, segs, res["ratio"], (eng_off, da["start_time"] - de_info["start_time"]))
    res["diagnose"] = DG.findings(job, res, segs, warns, RN(job), AN(job))
    res["ampel"] = col, why = DG.light(res["diagnose"])
    log(f"Ergebnis: {col.upper()} – {why}")
    rep = os.path.join(job.out_dir, f"{stem}_Bericht.html")
    res["tech"] = tech
    jd = asdict(job)
    jd["deepl_key"] = "***" if job.deepl_key else ""
    report.write(rep, dict(job=jd, rn=RN(job), an=AN(job), ea=ff.describe_audio(ea), da=ff.describe_audio(da),
                           fmt=fmt, layout=layout, sr=SR, bitrate=bitrate, res=res, segs=segs, warns=warns,
                           previews=prev_files, out=final, n_out=n_out, n_forced=n_forced,
                           secs=time.time() - t_start, report_dir=job.out_dir))
    shutil.rmtree(tmp, ignore_errors=True)
    for x_ in DG.lines(res["diagnose"]):
        log(x_)
    if warns:
        log("Alle Einzelhinweise stehen im Bericht.")
    res["video_used"] = res.get("vE") is not None
    for k_ in ("FE16", "FG16", "vE", "vG", "bw2", "masks"):    # Speicher freigeben (Warteschlange)
        res.pop(k_, None)
    for k_ in ("voice", "level", "spans"):
        (res.get("lost") or {}).pop(k_, None)
    return dict(output=final, report=rep, warnings=warns, segments=segs, res=res, SR=SR, ampel=res["ampel"])
