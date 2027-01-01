"""Der Auftrag: alle Einstellungen, Namen und Sprachen, Fortschritt, kleine Helfer. Diese Datei hängt von keinem anderen Schritt ab."""
import os
import re
import time
from dataclasses import dataclass
from fractions import Fraction

from . import analysis as A, azimuth as AZ, ff, output as O, translate as TR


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
    calm_inserts: float = 0.0        # s: eingesetzte Stücke der Referenz bis zu dieser Länge ohne Stimme (0: aus)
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
    no_cuts: bool = False        # beide Fassungen sind gleich geschnitten: nur Tempo und Beginn angleichen
    min_insert_s: float = 0.0    # Einfügungen der Referenz, die kürzer sind, weglassen (0 = alle behalten)
    err_mode: str = "keep"       # keep (übernehmen) | bridge (Referenz einsetzen) | smooth (glätten)
    ts_gapfill: bool = True      # MPEG-TS: Lücken laut Zeitstempel auffüllen
    keep_pitch: bool = False
    mux_mkv: bool = True
    container: str = "mkv"       # mkv | mp4 (ohne Neukodieren umgepackt; MP4 nimmt nicht alles auf)
    film_folder: bool = False    # im Zielordner einen eigenen Ordner „Titel (Jahr)“ anlegen
    cutter: str = ""             # statt eines Films nur das Projekt für dieses Schnittprogramm schreiben, siehe studio.PROGRAMS
    cut_out: tuple = ()          # ((von, bis), …) in s: beim Schreiben ganz aus dem Film nehmen, Bild und Ton
    trim: bool = False           # fremden Anfang und Schluss der Referenz (Trailer, Hinweise) abschneiden
    checksum: bool = False       # SHA-256-Prüfsumme neben die fertige Datei schreiben
    azimuth: bool = False        # schiefen Tonkopf ausgleichen: links und rechts zeitgleich machen (azimuth.py)
    carry: str = ""              # Projekt mit anderer Referenz, dessen eigene Änderungen übernommen werden
    subs_text: bool = False      # übernommene Bild-Untertitel zusätzlich als Text (Texterkennung)
    dub_subs: bool = False       # Untertitel aus der anzupassenden Spur selbst mitschreiben (Spracherkennung)
    media_files: bool = False    # NFO-Datei und Plakat für Kodi, Jellyfin, Emby und Plex dazulegen (mediafiles.py)
    manifest: bool = False       # Herkunft und Änderungen als JSON neben die fertige Datei schreiben (manifest.py)
    channel_map: str = ""        # Kanäle der anzupassenden Spur umsortieren: je Zielkanal die Nummer des Quellkanals ab 0, z. B. "1,0"
    video_path: str = ""         # "" = englische Quelle
    keep_orig: bool = True
    tracks: tuple = ()           # Track Manager: gewünschte Spuren in Reihenfolge (siehe output.plan_tracks), leer = keep_orig
    keep_langs: str = ""         # nur Original-Spuren in diesen Sprachen übernehmen, z. B. "de,en" ("" = alle)
    follow_picture: bool = False # wo sich Ton und Bild widersprechen, nach dem Bild richten (apart.py)
    gentle: bool = False         # andere Programme vorlassen: niedrige Priorität, halbe Kerne
    default_audio: int = 0       # 0 = neue Spur, n = n-te Original-Tonspur
    plain_subs: bool = False     # gestaltete Untertitel (ASS) der anderen Fassung als einfachen Text übernehmen
    no_default: bool = False     # keine Spur als Standard markieren, dann gilt die Einstellung des Players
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
    air: bool = False             # Höhen, die auf dem Band fehlen, an Stellen ohne Sprache vom Original leihen
    clearer: bool = False         # dumpfe Synchronfassung oben anheben, gemessen am Original
    restore: str = ""             # alten Ton auffrischen: "" = nein | light | strong
    fix_hum: bool = False         # Netzbrummen gezielt entfernen
    fix_clicks: bool = False      # Knackser entfernen, ohne zu entrauschen
    fix_balance: bool = False     # schiefe Balance zwischen links und rechts ausgleichen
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
    aspect: str = ""              # Seitenverhältnis des fertigen Films, etwa "4:3", wenn die Bildquelle falsch gekennzeichnet ist
    adj_subs_more: tuple = ()     # weitere: ((Pfad oder "" für die anzupassende Datei, Spur, Sprache, "" | forced | sdh), …)
    review: bool = True           # vor dem Schreiben prüfen (nur mit Fenster)
    project_file: str = ""        # gespeicherte Analyse laden statt neu zu analysieren
    save_project: bool = True     # Analyse als <Name>.dubsplice.json speichern
    debug: bool = False           # Debug-Protokoll zusätzlich als Datei speichern
    chapters: bool = True
    previews: bool = True
    xfade_ms: float = 20.0
    maxshift_min: float = 15.0
    keep_better: bool = True      # liegt dort schon eine besser benotete Fassung aus denselben Quellen, bleibt sie
    grade: bool = True            # fertigen Film mit dem Dub Doctor prüfen und benoten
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


TS_FIX = ff.FILL   # Lücken laut Zeitstempel mit Stille füllen


def en_pre(job):
    return [TS_FIX] if getattr(job, "_en_ts", False) else []


def channel_filter(text, a):
    """„1,0“ -> pan-Filter, der die Kanäle der Spur a umsortiert. Nicht genannte Kanäle bleiben, wie sie sind. ValueError bei Unsinn."""
    if not text:
        return []
    n = a["channels"]
    try:
        ks = [int(x) for x in str(text).split(",")]
    except ValueError:
        raise ValueError("Die Kanalzuordnung besteht aus Nummern mit Komma, zum Beispiel 1,0.") from None
    if len(ks) > n or any(not 0 <= k < n for k in ks):
        raise ValueError(f"Die Kanalzuordnung {text} passt nicht: Die anzupassende Spur hat {n} " + ("Kanal." if n == 1 else "Kanäle, gezählt ab 0."))
    ks += range(len(ks), n)
    return [f"pan={a.get('layout') or O.LAYOUTS.get(n) or f'{n}c'}|" + "|".join(f"c{i}=c{k}" for i, k in enumerate(ks))]


def de_pre(job, r, da):
    return ([TS_FIX] if getattr(job, "_de_ts", False) else []) + (channel_filter(job.channel_map, da) + AZ.filters(getattr(job, "_skew", None) or 0.0) if da["rel"] == job.de_track else []) + \
        A.tempo_filters(r, da["sample_rate"], job.keep_pitch)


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
    "again": "Dialoge und Übergänge nachprüfen",
    "verify": "Fertige Datei kontrollieren",
    "speech": "Sprechpausen an den Übergängen erkennen",
    "subs": "Untertitel erstellen",
    "second": "Zweite Fassung einlesen und zuordnen",
    "build": "Neue Tonspur zusammensetzen und kodieren",
    "mux": "MKV erstellen",
    "review": "Kontrolle vor dem Schreiben",
    "doctor": "Fertigen Film benoten (Dub Doctor)",
    "handover": "Projekt für dein Schnittprogramm schreiben",
}
STEP_WEIGHTS = {"handover": 25, "doctor": 14, "check": 6, "again": 6, "verify": 6, "vid": 14, "review": 3, "probe": 1, "en": 8, "de": 10, "offs": 10, "fine": 8, "errs": 5, "speech": 8, "subs": 12,
                "second": 90, "build": 38, "mux": 5}


class Tracker:
    """Fortschritt: aktueller Schritt + gesamt, jeweils mit Restzeit."""

    def __init__(self, cb, keys, names=None, start=0.0):
        """start: So weit war der Balken schon, wenn die Analyse von vorn beginnt. Er läuft von dort weiter und nie zurück"""
        self.start = min(0.9, max(0.0, start))
        self.cb, self.keys = cb, list(keys)
        self.names = dict(STEP_NAMES, **(names or {}))
        self.total_w = sum(STEP_WEIGHTS[k] for k in self.keys)
        self.t0 = time.time()
        self.key = None
        self.ts = self.t0
        self.detail = ""
        self.last = 0.0
        self.times = {}             # Schritt -> Sekunden

    def spent(self):
        """Dauer je Schritt bis jetzt, das Längste zuerst: [(Name, Sekunden)]"""
        d = dict(self.times)
        if self.key:
            d[self.key] = d.get(self.key, 0.0) + time.time() - self.ts
        return sorted(((self.names[k], v) for k, v in d.items()), key=lambda x: -x[1])

    def begin(self, key, detail=""):
        if key not in self.keys:
            self.keys.append(key)
            self.total_w += STEP_WEIGHTS[key]
        now = time.time()
        if self.key:
            self.times[self.key] = self.times.get(self.key, 0.0) + now - self.ts
            ff.dbg(f"[Schritt] „{self.names[self.key]}“ fertig nach {now - self.ts:.1f} s")
        ff.dbg(f"[Schritt] ▶ {self.names[key]}" + (f" – {detail}" if detail else ""))
        if self.key and self.keys.index(key) < self.keys.index(self.key):          # noch einmal von vorn, etwa mit berichtigtem Tempo: vom jetzigen Stand aus weiter
            self.start, self.last, self.t0 = min(0.9, self.shown()), 0.0, now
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
        self.cb(dict(overall=self.shown(), step_no=i + 1, n_steps=len(self.keys), step=self.names[self.key],
                     step_frac=f, detail=self.detail, eta_step=eta_s, eta_total=eta_t, steps=self.steps()))

    def shown(self):
        """Was der Balken zeigt, 0 bis 1"""
        return self.start + (1 - self.start) * self.last

    def steps(self):
        """Alle Schritte dieses Auftrags: [(Name, fertig | läuft | offen | entfällt, Sekunden)]. Was übersprungen wurde, entfällt."""
        i = self.keys.index(self.key)
        return [(self.names[k], "läuft" if n == i else "offen" if n > i else "fertig" if k in self.times else "entfällt", round(self.times.get(k, 0))) for n, k in enumerate(self.keys)]

    def part(self, a, b, detail=None):
        """Funktion f -> update(a + (b-a) f) für Unterschritte."""
        return lambda f, *x: self.update(a + (b - a) * max(0.0, min(1.0, f)), detail)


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


def guess_tv(path):
    """Einschätzung anhand von Dateiname/-endung: (True/False/None, Begründung)."""
    name = os.path.basename(path or "")
    low = name.lower()
    ext = os.path.splitext(low)[1]
    if ext in (".ts", ".m2t", ".trp", ".tp", ".rec", ".mts"):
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


def _use_copy(path, rel, new):
    """Ab jetzt diese Datei statt der Tonspur lesen (gleiche Länge und Lage)."""
    key = ff._cache_key(path, rel)
    old = ff.AUDIO_CACHE.get(key)
    ff.AUDIO_CACHE[key] = new
    if old and old != new and os.path.exists(old):
        os.remove(old)
