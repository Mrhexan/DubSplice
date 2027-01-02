"""Kommandozeile (für Tests und Stapelbetrieb ohne Fenster)."""
import argparse
import json
import os
import re
import sys
import time
import zipfile

from . import dvd, ff, output as O, projectfile as PF, release as RL
from .pipeline import Job, default_name, run_job, safe_name, valid_boost


def boost(x):
    x = x.replace(",", ".").strip()
    if not valid_boost(x):
        raise argparse.ArgumentTypeError("„max“, „ref“, „lufs-23“ (Zielwert von -40 bis -8) oder eine Zahl von -20 bis 20 (dB)")
    return "" if x in ("0", "0.0") else x


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] == "--info":
        return info(argv[1:])
    if argv and argv[0] == "--check-pair":
        return check_pair(argv[1:])
    if argv and argv[0] == "--compare-picture":
        return compare_picture(argv[1:])
    if argv and argv[0] == "--list-tracks":
        return list_tracks(argv[1:])
    if argv and argv[0] == "--doctor":
        return doctor(argv[1:])
    if argv and argv[0] in ("--transcript", "--find-text", "--find-sound", "--same-dub"):
        return listen(argv[0], argv[1:])
    if argv and argv[0] == "--doctor-folder":
        return doctor_folder(argv[1:])
    if argv and argv[0] == "--repair":
        return repair(argv[1:])
    if argv and argv[0] == "--surround":
        return surround(argv[1:])
    if argv and argv[0] in ("--flow", "--flows"):
        return flow(argv[1:])
    if argv and argv[0] in ("--tool", "--tools"):
        return file_tool(argv[1:])
    if argv and argv[0] == "--sort-tracks":
        return sort_tracks(argv[1:])
    if argv and argv[0] == "--refresh-sound":
        return refresh(argv[1:])
    if argv and argv[0] in ("--steady", "--inside"):
        return finished(argv[0], argv[1:])
    if argv and argv[0] in ("--sign-subs", "--new-ref"):
        return from_project(argv[0], argv[1:])
    if argv == ["--get-ffmpeg"]:
        from . import getff
        if not getff.offer():
            print("ffmpeg ist schon da: " + ff.FFMPEG if ff.FFMPEG and ff.FFPROBE else "Für dieses System gibt es keine fertige Fassung. Installiere ffmpeg mit der Paketverwaltung.")
            return 0 if ff.FFMPEG and ff.FFPROBE else 1
        o, last = getff.offer(), [-1]

        def say(f, t=""):
            if int(f * 10) != last[0]:
                last[0] = int(f * 10)
                print(f"[{f * 100:3.0f}%] {t}", flush=True)
        print(f"Quelle: {o['source']}, rund {o['mb']} MB, Ziel: {o['folder']}")
        try:
            print("Fertig: " + getff.install(say))
        except RuntimeError as e:
            print(e)
            return 1
        return 0
    if argv and argv[0] == "--setup":
        return setup(argv[1:])
    if argv and argv[0] in ("--unneeded", "--sort-folder", "--group-folder", "--offload", "--wishlist"):
        return clean(argv[0], argv[1:])
    if argv and argv[0] == "--discs":
        return discs(argv[1:])
    if argv and argv[0] == "--season":
        return season(argv[1:])
    if argv and argv[0] == "--mcp":
        from . import mcp
        return mcp.main(argv[1:])
    if argv and argv[0] == "--profiles":
        return profiles()
    if argv and argv[0] in ("--history", "--move-film", "--find-moved", "--missing-sources", "--needed-by", "--note", "--forget"):
        return shelf(argv[0], argv[1:])
    if argv and argv[0] == "--fill":
        return fill(argv[1:])
    if argv and argv[0] == "--read-subs":
        return read_subs(argv[1:])
    if argv and argv[0] == "--straighten":
        return straighten(argv[1:])
    if argv and argv[0] == "--gap-subs":
        return gap_subs(argv[1:])
    if argv and argv[0] == "--match-level":
        return match_level(argv[1:])
    if argv and argv[0] in ("--short-cut", "--mend-picture", "--cut-ads", "--titles"):
        return other_cut(argv[0], argv[1:])
    if argv and argv[0] in ("--share-times", "--share-project", "--tester-report", "--use-times", "--take-over", "--report-spot", "--sample-spot"):
        return times(argv[0], argv[1:])
    if argv and argv[0] in ("--missing", "--compare-results", "--evidence", "--spot"):
        return result_list(argv[0], argv[1:])
    if argv and argv[0] == "--recut":
        return recut(argv[1:])
    if argv and argv[0] == "--long-cut":
        return long_cut(argv[1:])
    if argv and argv[0] == "--wish":
        return wish(argv[1:])
    if argv and argv[0] == "--send-report":
        return send_report(argv[1:])
    if argv and argv[0] == "--fix-aspect":
        return fix_aspect(argv[1:])
    if argv and argv[0] == "--studio":
        return studio(argv[1:])
    if argv and argv[0] == "--guess-source":
        from . import origin as OG
        if len(argv) != 2:
            print("dubsplice --guess-source FILM – Quelle nach dem Bild vermuten: VHS, TV, HDTV oder DVD")
            return 2
        try:
            src, why = OG.guess(argv[1])
        except (RuntimeError, OSError) as e:
            print(str(e).splitlines()[0])
            return 2
        print(f"{src or 'Unbekannt'}: {why}")
        return 0 if src else 1
    if argv and argv[0] == "--gpu-test":
        from . import gputest as GT
        if not GT.possible():
            print("Hier gibt es keine Grafikkarte, die sich so prüfen lässt.")
            return 2
        r = GT.run(argv[1] if len(argv) > 1 else "small")
        print(r["text"])
        return 0 if r["ok"] else 1
    if argv and argv[0] == "--read-title":
        return read_title(argv[1:])
    if argv and argv[0] == "--context-menu":
        return context_menu(argv[1:])
    if argv and argv[0] == "--overview":
        return overview(argv[1:])
    if argv and argv[0] == "--english-report":
        return english_report(argv[1:])
    if argv and argv[0] == "--cut-report":
        return cut_report(argv[1:])
    if argv and argv[0] == "--adopt":
        return adopt(argv[1:])
    if argv and argv[0] == "--join":
        return join(argv[1:])
    if argv and argv[0] == "--proof-set":
        return proof_set(argv[1:])
    if argv and argv[0] == "--golden":
        return golden(argv[1:])
    if argv and argv[0] in ("--stock-read", "--stock-list", "--stock-pairs", "--stock-forget", "--stock-versions", "--stock-news", "--stock-run", "--imdb-load", "--imdb-get", "--stock-advice", "--stock-hide", "--spot-check"):
        return stock(argv[0], argv[1:])
    if argv and argv[0] in ("--archive", "--fit-matrix", "--same-films", "--catalog", "--check-tools", "--backup", "--restore-backup"):
        return archive(argv[0], argv[1:])
    if argv and argv[0] == "--meta-diff":
        return meta_diff(argv[1:])
    if argv and argv[0] == "--mistakes":
        return mistakes()
    if argv and argv[0] == "--sync-subs":
        return sync_subs(argv[1:])
    if argv and argv[0] == "--pair-folders":
        return pair_folders(argv[1:])
    if argv and argv[0] == "--rate":
        return rate(argv[1:])
    if argv and argv[0] == "--compare":
        return compare(argv[1:])
    if argv and argv[0] == "--dvd-list":
        return dvd_list(argv[1:])
    if argv and argv[0] in ("--selftest", "--update", "--bug-report"):
        return service(argv[0], argv[1:])
    if argv and argv[0] == "--film-facts":
        return film_facts(argv[1:])
    if argv and argv[0] in ("--plans", "--plan-take"):
        return plan_history(argv[0], argv[1:])
    if argv and argv[0] in ("--sound-lab", "--sound-take"):
        return sound_lab(argv[0], argv[1:])
    if argv and argv[0] == "--find-name":
        return find_name(argv[1:])
    if argv and argv[0] in ("--tidy-name", "--tidy-folder", "--untidy-name"):
        return tidy_name(argv[0], argv[1:])
    if argv and argv[0] == "--check-file":
        return check_file(argv[1:])
    ap = argparse.ArgumentParser(prog="dubsplice", description="Deutsche Tonspur an englische Fassung anpassen")
    ap.add_argument("--en", required=True, help="Referenz: Datei, DVD-Ordner oder DVD-Abbild (ISO)")
    ap.add_argument("--en-track", type=int, default=0, help="Tonspur der Referenz, ab 0")
    ap.add_argument("--de", required=True, help="anzupassende Fassung: Datei, DVD-Ordner oder DVD-Abbild (ISO)")
    ap.add_argument("--de-track", type=int, default=0, help="Tonspur der anzupassenden Fassung, ab 0")
    ap.add_argument("--en-title", type=int, default=None, help="DVD-Titel statt des längsten (siehe --dvd-list ORDNER)")
    ap.add_argument("--de-title", type=int, default=None)
    ap.add_argument("--de2", default="", help="zweite anzupassende Fassung: füllt, was in der ersten fehlt")
    ap.add_argument("--de2-track", type=int, default=0)
    ap.add_argument("--restore", default="", choices=["", "light", "strong"], help="Rauschen, Brummen und Knackser mindern")
    ap.add_argument("--air", action="store_true", help="fehlende Höhen an Stellen ohne Sprache vom Original leihen")
    ap.add_argument("--clearer", action="store_true", help="dumpfe Fassung aufhellen, gemessen am Klang des Originals")
    ap.add_argument("--fix-hum", action="store_true", help="Netzbrummen und dauernde Pfeiftöne gezielt entfernen, sofern messbar")
    ap.add_argument("--fix-clicks", action="store_true", help="Knackser entfernen, ohne zu entrauschen")
    ap.add_argument("--fix-balance", action="store_true", help="schiefe Balance zwischen links und rechts gerade rücken")
    ap.add_argument("--declip", action="store_true", help="übersteuerte Spitzen der anzupassenden Fassung rekonstruieren")
    ap.add_argument("--dynamics", default="", choices=["", "speech", "night"], help="speech = leise Dialoge anheben, night = dazu laute Stellen zurücknehmen")
    ap.add_argument("--de-more", action="append", default=[], metavar="DATEI[#SPUR]", help="noch eine Fassung, mehrfach möglich: füllt, was nach der zweiten fehlt")
    ap.add_argument("--de2-better", action="store_true", help="Stellen aus der zweiten Fassung nehmen, an denen sie deutlich besser klingt")
    ap.add_argument("--no-dialog-check", action="store_true", help="Dialoge und Lücken nicht einzeln nachprüfen")
    ap.add_argument("--out", default="", help="Zielordner, ohne Angabe der aus --setup")
    ap.add_argument("--out-name", default="", help="Name der neuen Datei ohne Endung")
    ap.add_argument("--boost", type=boost, default="", metavar="max|ref|lufs-23|DB",
                    help="Lautstärke der neuen Spur: max = so laut wie ohne Übersteuern möglich, ref = wie die Referenz, lufs-23 = Zielwert, oder dB")
    ap.add_argument("--format", default="Wie anzupassende Spur (automatisch)", help="Tonformat, zum Beispiel FLAC, AC3 oder AAC")
    ap.add_argument("--device", choices=["tv", "player", "mobile"], help="statt --format: Tonformat passend zum Abspielgerät (tv = Fernseher und Soundbar, player = Computer und Mediaplayer, mobile = Handy, Tablet, Browser)")
    ap.add_argument("--ref-lang", default="en", help="Sprache der Referenz")
    ap.add_argument("--adj-lang", default="", help="Sprache der anzupassenden Fassung, ohne Angabe die aus --setup, sonst de")
    ap.add_argument("--channels", default="auto", help="auto, stereo, 5.1, 7.1 oder mono")
    ap.add_argument("--bitrate", default="", help="zum Beispiel 448k, leer = automatisch")
    ap.add_argument("--shift", type=float, default=0.0, metavar="MS", help="ganze neue Spur verschieben, + = später (höchstens 2000 ms)")
    g = ap.add_argument_group("Release-Regeln", "Name nach den „DL / Multi Audio Release Rules“, dazu NFO und Spurdaten")
    g.add_argument("--rules", action="store_true", help="einschalten (mit --out-name bleibt der eigene Name)")
    for k, h in (("group", "Gruppe am Ende des Namens"), ("video-source", "/".join(RL.VIDEO_SOURCES)), ("audio-source", "/".join(RL.AUDIO_SOURCES)),
                 ("audio-source2", "für --de2"), ("dub-type", "/".join(RL.DUB_TYPES)), ("dub-type2", "für --de2"), ("edition", "z. B. Directors.Cut"),
                 ("title", ""), ("year", ""), ("template", "Aufbau des Namens, z. B. " + RL.TEMPLATE)):
        g.add_argument("--" + k, default="", help=h)
    ap.add_argument("--profile", default="", metavar="NAME", help="gespeichertes Profil anwenden; andere Angaben hier gehen vor")
    ap.add_argument("--mp4", action="store_true", help="als MP4 statt MKV speichern (ohne Neukodieren, nimmt nicht alles auf)")
    ap.add_argument("--film-folder", action="store_true", help="im Zielordner einen eigenen Ordner „Titel (Jahr)“ anlegen")
    ap.add_argument("--keep-langs", default="", metavar="de,en", help="nur Original-Spuren in diesen Sprachen übernehmen")
    ap.add_argument("--gentle", action="store_true", help="andere Programme vorlassen: niedrige Priorität, halbe Kerne")
    ap.add_argument("--cutter", default="", choices=["shotcut", "shotcut1", "resolve", "premiere", "nuendo", "studioone", "reaper", "samplitude", "other"], help="keinen Film schreiben, nur Bild, Tonstücke, Projekt und Prüfliste für dieses Schnittprogramm")
    ap.add_argument("--cut-out", nargs="+", default=(), metavar="VON-BIS", help="diese Stellen ganz aus dem Film nehmen, Bild und Ton, z. B. 0:00-0:45 (Zeit in der Referenz)")
    ap.add_argument("--trim", action="store_true", help="Anfang und Schluss der Referenz abschneiden, die es in der anderen Fassung nicht gibt (Trailer, ab 60 s)")
    ap.add_argument("--checksum", action="store_true", help="SHA-256-Prüfsumme neben die fertige Datei schreiben")
    ap.add_argument("--azimuth", action="store_true", help="schiefen Tonkopf ausgleichen: links und rechts zeitgleich machen (nur, wenn beide dieselbe Aufnahme sind)")
    ap.add_argument("--events", action="store_true", help="statt Text eine Zeile JSON je Ereignis ausgeben (progress, log, finished, error)")
    ap.add_argument("--subs-to-text", action="store_true", help="übernommene Bild-Untertitel (DVD, Blu-ray) zusätzlich als Textspur (Texterkennung)")
    ap.add_argument("--dub-subs", action="store_true", help="Untertitel aus der anzupassenden Spur mitschreiben (Spracherkennung, mit Hörfehlern)")
    ap.add_argument("--media-files", action="store_true", help="NFO-Datei und Plakat für Kodi, Jellyfin, Emby und Plex dazulegen")
    ap.add_argument("--manifest", action="store_true", help="Herkunft, Einstellungen und Änderungen als JSON neben die fertige Datei schreiben")
    ap.add_argument("--channel-map", default="", metavar="1,0", help="Kanäle der anzupassenden Spur umsortieren: je Zielkanal die Nummer des Quellkanals ab 0 (1,0 = links und rechts tauschen)")
    ap.add_argument("--no-mkv", action="store_true", help="nur die Tonspur schreiben")
    ap.add_argument("--tracks", default="", metavar="LISTE",
                    help="nur diese Spuren, in dieser Reihenfolge: neu = neue Tonspur, a0 a1 … Originalton, s0 s1 … Untertitel "
                         "(Nummern: --list-tracks DATEI). Stern = Standard, ! = Originalsprache, =Name umbenennen. Beispiel: neu*,a0=Englisch,s2")
    ap.add_argument("--subs-file", default="", help="SRT-Datei für eingefügte Stellen")
    ap.add_argument("--subs-track", type=int, default=None, help="Untertitelspur der Referenz für eingefügte Stellen, ab 0")
    ap.add_argument("--subs-auto", default="", help="Sprachen für automatische Untertitel, z. B. de,fr")
    ap.add_argument("--track-names", default="", choices=["", "german", "native"],
                    help="Tonspuren nach Sprache benennen: german = „Englisch“, native = „English“")
    ap.add_argument("--deepl-key", default="", help="Schlüssel für bessere Übersetzung der Untertitel, für DeepSeek mit „deepseek:“ davor")
    ap.add_argument("--whisper-model", default="small", help="small, medium, large-v3-turbo oder large-v3")
    ap.add_argument("--no-speech", action="store_true", help="Übergänge nicht in Sprechpausen legen")
    ap.add_argument("--ext", type=float, default=3.0, help="so viele Sekunden dürfen Übergänge für eine Sprechpause wandern")
    ap.add_argument("--err-mode", default="keep", choices=["keep", "bridge", "smooth"], help="Empfangsfehler übernehmen, durch die Referenz ersetzen oder glätten")
    ap.add_argument("--no-errors", action="store_true", help="keine Empfangsfehler suchen")
    ap.add_argument("--no-reorder", action="store_true", help="keine umgestellten Szenen suchen")
    ap.add_argument("--follow-picture", action="store_true", help="wo sich Ton und Bild widersprechen, nach dem Bild richten (wenn der Ton der Referenz selbst nicht zu ihrem Bild passt)")
    ap.add_argument("--no-video", action="store_true", help="keinen Bildabgleich verwenden")
    ap.add_argument("--not-tv", action="store_true",
                    help="anzupassende Fassung ist keine TV-Aufnahme (Versatzsprünge = Schnittunterschiede)")
    ap.add_argument("--no-video-hw", action="store_true", help="Videos ohne Grafikkarte dekodieren")
    ap.add_argument("--tolerant", action="store_true",
                    help="Empfindlichkeit tolerant (alte Filme, schwankende Geschwindigkeit, andere Abmischung)")
    ap.add_argument("--debug", action="store_true", help="Diagnose-Ausgaben anzeigen und als Datei speichern")
    ap.add_argument("--project", default="", help="gespeicherte Analyse (.dubsplice.json) verwenden")
    ap.add_argument("--no-match-sound", action="store_true", help="eingefügte Stücke nicht in Klangfarbe und Rauschen angleichen")
    ap.add_argument("--clip", nargs="?", const="", metavar="ZEIT",
                    help="nur einen Testclip von 30 s rechnen, z. B. --clip 12:30; ohne Zeit sucht DubSplice die Stelle selbst aus")
    ap.add_argument("--extra-tracks", default="", help="weitere Spuren der anzupassenden Datei, z. B. 1,2")
    ap.add_argument("--adj-subs-track", default="", metavar="0,2|all", help="Untertitelspuren der anzupassenden Datei mitnehmen, ab 0, oder all für alle")
    ap.add_argument("--adj-subs-file", action="append", default=[], metavar="DATEI[#de-forced]", help="eigene Untertitel zur anzupassenden Fassung mit anpassen, mehrfach möglich: SRT, ASS, VTT, SUP, IDX. Dahinter auf Wunsch Sprache und Art, etwa #de, #de-forced, #en-sdh")
    ap.add_argument("--aspect", default="", metavar="4:3", help="Seitenverhältnis des fertigen Films, wenn die Referenz falsch gekennzeichnet ist. Ohne Neukodieren")
    ap.add_argument("--video", default="", metavar="DATEI", help="Bild aus dieser Datei nehmen, sie muss so lang sein wie die Referenz")
    ap.add_argument("--title-tag", default="", metavar="TITEL", help="Titel, der in der Datei steht")
    ap.add_argument("--id", action="append", default=[], metavar="IMDB=tt…", help="Kennung in die Datei schreiben: IMDB, TMDB oder TVDB, mehrfach möglich")
    ap.add_argument("--track-title", default="", metavar="NAME", help="Name der neuen Tonspur")
    ap.add_argument("--plain-subs", action="store_true", help="gestaltete Untertitel (ASS) der anderen Fassung als einfachen Text übernehmen")
    ap.add_argument("--no-default", action="store_true", help="keine Spur als Standard markieren, dann gilt die Einstellung des Players")
    ap.add_argument("--default-audio", type=int, default=0, metavar="N", help="Standardspur im Player: 0 = neue Spur, N = N-te Originalspur")
    ap.add_argument("--sample-rate", type=int, default=0, choices=[0, 44100, 48000, 96000], help="Abtastrate, 0 = automatisch")
    ap.add_argument("--insert-gain", type=float, default=0.0, metavar="DB", help="eingefügte Stellen zusätzlich lauter oder leiser")
    ap.add_argument("--calm-inserts", type=float, default=0.0, metavar="S", help="eingefügte Stellen unter S Sekunden ohne Stimme: Musik und Geräusche des Originals bleiben (lädt einmalig ein Modell, 151 MB)")
    ap.add_argument("--no-loudness", action="store_true", help="eingefügte Stellen nicht in der Lautstärke angleichen")
    ap.add_argument("--no-tempo", action="store_true", help="Tempo nicht angleichen")
    ap.add_argument("--keep-pitch", action="store_true", help="beim Angleichen des Tempos die Tonhöhe lassen, wie sie ist")
    ap.add_argument("--only-new", action="store_true", help="Originalton und Untertitel der Referenz nicht übernehmen")
    ap.add_argument("--no-chapters", action="store_true", help="keine Kapitel ergänzen, wenn der Film keine hat")
    ap.add_argument("--no-previews", action="store_true", help="keine Hörproben und keinen Bericht")
    ap.add_argument("--crossfade", type=float, default=20.0, metavar="MS", help="Überblendung an Schnitten")
    ap.add_argument("--no-grade", action="store_true", help="fertigen Film nicht mit dem Dub Doctor benoten (spart etwa eine Minute)")
    ap.add_argument("--always-new", action="store_true", help="eine vorhandene Fassung am Zielort immer ersetzen, auch wenn sie besser benotet ist")
    ap.add_argument("--no-cuts", action="store_true", help="beide Fassungen sind gleich geschnitten: nur Tempo und Beginn angleichen")
    ap.add_argument("--min-insert", type=float, default=0.0, metavar="S", help="Einfügungen der Referenz unter S Sekunden weglassen")
    ap.add_argument("--max-shift", type=float, default=15.0, metavar="MIN", help="größter Versatz bei der Suche")
    ap.add_argument("--whisper-device", default="auto", help="auto, cpu, mps, cuda oder vulkan")
    a = ap.parse_args(argv)
    if not a.out or not a.adj_lang:
        from . import firstsetup
        home = firstsetup.home()
        a.adj_lang = a.adj_lang or home["lang"] or "de"
        if not a.out:
            if not home["there"]:
                ap.error("Der Zielordner ist gerade nicht erreichbar: " + home["out"] if home["out"] else "--out fehlt. Einen festen Zielordner merkt sich dubsplice --setup.")
            a.out = home["out"]
    try:
        a.en, a.de = dvd.resolve(a.en, print, title=a.en_title), dvd.resolve(a.de, print, title=a.de_title)
        a.de2 = dvd.resolve(a.de2, print)
    except dvd.DvdError as e:
        ap.exit(2, f"{e}\n")
    if a.de and os.path.isfile(a.de) and not ff.probe(a.de)["video"]:
        from . import twin
        near = twin.find(a.de, a.de_track or 0)
        print(f"Hinweis: Die Tonquelle hat kein Bild. Daneben liegt dieselbe Aufnahme mit Bild, damit wird die Zuordnung genauer: --de \"{near['path']}\" --de-track {near['track']}" if near
              else "Hinweis: Die Tonquelle hat kein Bild, die Zuordnung ist dann unsicherer. Hast du die Aufnahme auch mit Bild, nimm diese.")
    tracks = ()
    if a.tracks:
        try:
            tracks = O.clean_tracks(parse_tracks(a.tracks), ff.probe(a.en))
        except ValueError as e:
            ap.exit(2, f"--tracks: {e}\n")
    rules = None
    if a.rules:
        try:
            rules = {k: getattr(a, k) for k in ("group", "video_source", "audio_source", "audio_source2", "dub_type", "dub_type2",
                                               "edition", "title", "year", "template")}
            s = RL.suggest(a.en, a.de, ff.probe(a.en), rules, ref_track=a.en_track, ref_lang=a.ref_lang, adj_lang=a.adj_lang, tracks=tracks,
                           mux=not a.no_mkv)
        except ValueError as e:
            ap.exit(2, f"{e}\n")
        a.out_name = a.out_name or s["name"]
        print(f"Name: {a.out_name}" + (f"  (unbekannt und deshalb nicht im Namen: {', '.join(s['missing'])})" if s["missing"] else ""))
    try:
        from .recut import spans as _spans
        spans = _spans(a.cut_out)
    except ValueError as e:
        ap.exit(2, f"{e}\n")
    if a.device:
        a.format = list(O.DEVICES)[["tv", "player", "mobile"].index(a.device)]
    job = Job(air=a.air, fix_hum=a.fix_hum, fix_clicks=a.fix_clicks, fix_balance=a.fix_balance, match_sound=not a.no_match_sound, release=rules, shift_ms=a.shift, tracks=tracks, de2_path=a.de2, de2_track=a.de2_track, de_more=tuple(_version(x) for x in a.de_more), container="mp4" if a.mp4 else "mkv", film_folder=a.film_folder, checksum=a.checksum, manifest=a.manifest, media_files=a.media_files, channel_map=a.channel_map, azimuth=a.azimuth, dub_subs=a.dub_subs, subs_text=a.subs_to_text, trim=a.trim, cut_out=spans, cutter=a.cutter, keep_langs=a.keep_langs, gentle=a.gentle, follow_picture=a.follow_picture, restore=a.restore, clearer=a.clearer, declip=a.declip, dynamics=a.dynamics, de2_better=a.de2_better, dialog_check=not a.no_dialog_check, out_name=a.out_name, boost=a.boost, en_path=a.en, en_track=a.en_track, de_path=a.de, de_track=a.de_track, out_dir=a.out,
              fmt=a.format, channels=a.channels, bitrate=a.bitrate, mux_mkv=not a.no_mkv,
              speech_cuts=not a.no_speech, speech_ext_s=a.ext, whisper_model=a.whisper_model,
              deepl_key=a.deepl_key, ref_lang=a.ref_lang, adj_lang=a.adj_lang, track_names=a.track_names, err_mode=a.err_mode,
              detect_errors=not a.no_errors, allow_reorder=not a.no_reorder, project_file=a.project,
              video_match=not a.no_video, video_hw=not a.no_video_hw, tv_recording=not a.not_tv,
              sensitivity="tolerant" if a.tolerant else "normal",
              extra_tracks=tuple(int(x) for x in a.extra_tracks.split(",") if x.strip()),
              aspect=a.aspect, video_path=a.video, mkv_title=a.title_tag, mkv_ids=_ids(a.id, ap), track_title=a.track_title, default_audio=a.default_audio, no_default=a.no_default, plain_subs=a.plain_subs, sample_rate=a.sample_rate, calm_inserts=a.calm_inserts, extra_gain_db=a.insert_gain,
              loudness=not a.no_loudness, tempo_auto=not a.no_tempo, keep_pitch=a.keep_pitch, keep_orig=not a.only_new, chapters=not a.no_chapters, previews=not a.no_previews,
              grade=not a.no_grade, keep_better=not a.always_new, no_cuts=a.no_cuts, min_insert_s=a.min_insert, xfade_ms=a.crossfade, maxshift_min=a.max_shift, whisper_device=a.whisper_device)
    if a.profile:
        from . import store as ST
        ps = ST.offers()
        if a.profile not in ps:
            ap.exit(2, f"Dieses Profil gibt es nicht. Vorhanden: {', '.join(ps) or 'keine'}\n")
        first = Job(en_path="", en_track=0, de_path="", de_track=0, out_dir="", review=job.review, tv_recording=job.tv_recording)
        for k, v in ps[a.profile].items():
            if k != "release" and getattr(job, k) == getattr(first, k) or k == "fmt" and a.format == ap.get_default("format"):
                setattr(job, k, v)
    if a.calm_inserts:
        from . import stems as SM
        if not SM.have():
            print("Das Modell zum Trennen der Stimmen wird geladen (151 MB) …", flush=True)
        try:
            SM.load()
        except (OSError, RuntimeError) as e:
            ap.exit(1, f"{ff.anon(str(e))}\n")
    if a.adj_subs_file or a.adj_subs_track:
        from . import adjsubs as AS, output as O
        try:
            have = [x for x in O.track_list(ff.probe(job.de_path)) if x["kind"] == "sub"] if a.adj_subs_track else []
            want = {x["rel"] for x in have} if a.adj_subs_track == "all" else {int(x) for x in a.adj_subs_track.split(",") if x.strip()}
            if want - {x["rel"] for x in have}:
                raise ValueError("Diese Untertitelspur gibt es in der anzupassenden Datei nicht.")
            job.adj_subs_more = tuple([("", x["rel"], x["lang"], "forced" if "forced" in x["flags"] else "sdh" if "hearing_impaired" in x["flags"] else "") for x in have if x["rel"] in want] + [y for f in a.adj_subs_file for y in AS.parse(f)])
        except (ValueError, RuntimeError) as e:
            ap.exit(2, f"{e}\n")
    if a.subs_auto:
        job.subs_mode, job.subs_langs = "auto", tuple(x.strip() for x in a.subs_auto.split(",") if x.strip())
    elif a.subs_file:
        job.subs_mode, job.subs_file = "file", a.subs_file
    elif a.subs_track is not None:
        job.subs_mode, job.subs_track = "track", a.subs_track
    if a.clip is not None:
        from . import clip as CL
        try:
            job = CL.make(job, safe_name(job.out_name) or default_name(job.en_path, job.adj_lang, job.de_path), CL.parse(a.clip))
        except ValueError as e:
            ap.exit(2, f"{e}\n")
    last, began = [-1], time.time()

    def prog(d):
        p = int(d["overall"] * 100)
        if p != last[0] and p % 5 == 0:
            last[0] = p
            print(f"[{p:3d}%] Schritt {d['step_no']}/{d['n_steps']} {d['step']}: {d['detail']}", file=sys.stderr)

    job.debug = a.debug
    if a.events:                                # eine Zeile JSON je Ereignis, für eigene Skripte
        tell = lambda kind, **k: print(json.dumps(dict(event=kind, **k), ensure_ascii=False), flush=True)
        seen = [None]

        def step(d):
            at = (d["step_no"], round(d["overall"], 2))
            if at != seen[0]:
                seen[0] = at
                tell("progress", step=d["step"], number=d["step_no"], steps=d["n_steps"], overall=round(d["overall"], 3), left=d.get("eta_total"))
        try:
            r = run_job(job, lambda t: tell("log", text=t.strip()) if t.strip() else None, step)
        except (RuntimeError, OSError, ValueError) as e:
            tell("error", text=ff.anon(str(e)).splitlines()[0])
            return 1
        _remember(job, r, began)
        tell("finished", output=r["output"], light=(r.get("ampel") or ("", ""))[0], summary=(r.get("ampel") or ("", ""))[1], points=(r.get("grade") or {}).get("total"))
        return r
    r = run_job(job, print, prog, debug=(lambda m: print(m, file=sys.stderr)) if a.debug else None)
    _remember(job, r, began)
    return r


def _remember(job, r, began):
    """Fertige Filme stehen auch im Browser unter „Fertig“"""
    from . import store as ST
    if not r:
        return
    try:
        ST.add_history(job, r, time.time() - began)
    except (OSError, KeyError, ValueError) as e:
        ff.dbg(f"[Verlauf] {e}")


def adopt(argv):
    """--adopt ORDNER: fertige Filme samt Projektdatei unter „Fertig“ aufnehmen"""
    from . import store as ST
    if len(argv) != 1 or not os.path.isdir(argv[0]):
        print("Aufruf: dubsplice --adopt ORDNER", file=sys.stderr)
        return 2
    got = ST.adopt(argv[0])
    print("\n".join(got) + ("\n" if got else "") + (f"{len(got)} Filme aufgenommen." if len(got) != 1 else "Ein Film aufgenommen."))
    return 0


def _ids(items, ap):
    out = []
    for x in items:
        k, _, v = x.partition("=")
        if k.upper() not in ("IMDB", "TMDB", "TVDB") or not v.strip():
            ap.exit(2, "--id braucht zum Beispiel IMDB=tt0211181\n")
        out.append((k.upper(), v.strip()))
    return tuple(out)


def service(what, argv):
    """--selftest | --update (gibt es eine neuere Version?) | --bug-report DATEI.zip [FILM.dubsplice.json …] (ohne Benutzername und Schlüssel)"""
    if what == "--selftest":
        from . import selftest
        ok, lines = selftest.run(print)
        print("\n".join(lines) + ("\nBestanden." if ok else "\nNicht bestanden."))
        return 0 if ok else 1
    if what == "--update":
        from . import update as UP
        try:
            u = UP.check()
        except Exception as e:      # noqa: BLE001
            print(f"Die Projektseite ist nicht erreichbar: {e}")
            return 1
        print("\n".join(["Es gibt eine neue Fassung: https://github.com/Mrhexan/DubSplice/releases", *(f"- {t}" for x in u["news"] for t in x["de"])]) if u["new"] else "Du hast die neueste Fassung.")
        return 0
    if not argv:
        print("Aufruf: --bug-report DATEI.zip [FILM.dubsplice.json …]")
        return 2
    from . import branding as B, bugreport as BR, learn
    files, names = [], set()
    for x in argv[1:]:
        names |= BR.film_names([PF.stem(x)])
        try:
            with open(x, encoding="utf-8") as f:
                j = json.load(f)["job"]
            names |= BR.film_names([j.get("en_path"), j.get("de_path"), j.get("video_path")], [j.get("out_name") or ""])
        except (OSError, ValueError, KeyError, TypeError):
            pass                            # kein Projekt, dann gelten nur die Namen aus dem Aufruf
        stem = PF.stem(x) if PF.is_project(x) else os.path.splitext(x)[0]
        files += [PF.find(stem, "_Debug.log"), PF.find(stem, "_Bericht.html"), PF.beside(stem)]
    print("Gespeichert: " + BR.make_zip(argv[0], "", None, files + learn.recent(5) + B.crash_logs(), names))
    return 0


def film_facts(argv):
    """dubsplice --film-facts REFERENZ ANDERE [--offline] – Originalsprache, offizielle Laufzeit und was daraus für diese beiden Dateien folgt"""
    from . import filmfacts as FF, translate as TR
    ps = [x for x in argv if x != "--offline"]
    if len(ps) != 2 or not all(map(os.path.isfile, ps)):
        print(film_facts.__doc__)
        return 2
    en, de = map(ff.probe, ps)
    x = FF.about(*ps, en["duration"], os.environ.get("TMDB_KEY", ""), "--offline" not in argv)
    if not x:
        print("Der Film ließ sich nicht sicher bestimmen.")
        return 1
    print(f"{x['title']} ({x['year']}), Original: {TR.lang_name(x['lang']) if x['lang'] else 'unbekannt'}, Laufzeit: {round(x['mins']) if x['mins'] else '?'} min, Quelle: {x['source']}")
    print(*(n["text"] for n in FF.notes(x, en, de, 0, TR.lang_from_tag(en["audio"][0]["lang"]) or "en")), sep="\n")
    from . import poster as PO, webapp
    r = PO.pages(dict(output=ps[0], dur=en["duration"]), os.environ.get("TMDB_KEY", ""), "--offline" not in argv, "--offline" not in argv, webapp._own_links())
    print(*([n + ": " + r[k] for n, k in PO.SITES if r.get(k)] + [f"{n}: {u}" for n, u in r.get("own", [])]), sep="\n")
    return 0


def plan_history(what, argv):
    """dubsplice --plans FILM.mkv – frühere Schnittpläne dieses Films mit Note und Unterschieden | --plan-take FILM.mkv KENNUNG – Film damit neu schreiben, als eigene Datei"""
    from . import plans as PN, refill as RF
    if len(argv) != (1 if what == "--plans" else 2):
        print(plan_history.__doc__)
        return 2
    got = RF.project_of(argv[0])
    if not got:
        print("Zu diesem Film gibt es keine Projektdatei mehr.")
        return 1
    try:
        if what == "--plans":
            for x in PN.listing(got[0]):
                print(f"{x['id'] or '-':24} {PN.words(x)}")
        else:
            print("Fertig: " + run_job(PN.job(argv[0], got[0], argv[1]), print, lambda d: None)["output"])
        return 0
    except (ValueError, RuntimeError) as e:
        print(e)
        return 1


def sound_lab(what, argv):
    """dubsplice --sound-lab FILM.mkv ZEIT ORDNER – Klangvarianten einer Stelle als WAV, gleich laut | --sound-take FILM.mkv raw|light|clean|bright|strong|air – Film so neu schreiben"""
    from . import clip as CL, refill as RF, soundlab as SL
    try:
        if what == "--sound-lab" and len(argv) == 3:
            for x in SL.make(argv[0], CL.parse(argv[1]) or 0, argv[2]):
                print(f"{x['key']:7} {x['name']}: {x['path']}")
            return 0
        if what == "--sound-take" and len(argv) == 2:
            print("Fertig: " + run_job(RF.job(argv[0], [], SL.changes(argv[1])), print, lambda d: None)["output"])
            return 0
    except (ValueError, RuntimeError) as e:
        print(e)
        return 1
    print(sound_lab.__doc__)
    return 2


def tidy_name(what, argv):
    """dubsplice --tidy-name DATEI … [--partner DATEI] [--lang de] [--plain] [--spaces] [--do] – Originaldateien sauber benennen, ohne --do nur zeigen | --untidy-name DATEI (zurücknehmen) |
    --tidy-folder ORDNER [--plain] [--spaces] [--template VORLAGE] [--parts LISTE] [--listen] [--offline] [--seasons] [--do] (alle Filme und Serienfolgen eines Ordners samt Unterordnern)"""
    from . import tidyname as TN, titles as TT
    try:
        if what == "--untidy-name" and len(argv) == 1:
            print("Heißt wieder: " + TN.undo(argv[0]))
            return 0
        if what == "--tidy-folder":
            ap = argparse.ArgumentParser(prog="dubsplice --tidy-folder")
            ap.add_argument("folder")
            ap.add_argument("--plain", action="store_true", help="ohne Auflösung, Ton und Codec")
            ap.add_argument("--spaces", action="store_true", help="„Titel (Jahr) Angaben“ statt „Titel.Jahr.Angaben“")
            ap.add_argument("--template", default="", help="eigener Aufbau, z. B. \"{title} ({year}) {edition} [{resolution} {audio}]\"")
            ap.add_argument("--parts", metavar="LISTE", help="nur diese Angaben im Namen, mit Komma: edition, language, resolution, source, audio, codec, group (der Gruppenname vom Ende des alten Namens)")
            ap.add_argument("--listen", action="store_true", help="in jede Datei hineinhören, ob die genannte Sprache stimmt")
            ap.add_argument("--seasons", action="store_true", help="Folgen in „Serie (Jahr)/Season 01“ legen, wie es Plex, Jellyfin und Kodi erwarten")
            ap.add_argument("--offline", action="store_true", help="nur die Filmliste auf diesem Rechner fragen")
            ap.add_argument("--tmdb-key", default=os.environ.get("TMDB_KEY", ""))
            ap.add_argument("--do", action="store_true", help="alle eindeutigen wirklich umbenennen")
            a = ap.parse_args(argv)
            xs = TN.scan(a.folder, a.tmdb_key, tech=not a.plain, dots=not a.spaces, online=not a.offline, template=a.template, listen=a.listen, parts=a.parts, seasons=a.seasons)
            for x in xs:
                print(f"{x['old']}\n   " + (f"→ {os.path.join(x['where'], x['new']) if x.get('where') else x['new']}  ({x['why'] or x['source']})" + (f"\n     {x['note']}" if x["note"] else "") if x["new"] else x["why"]))
            if a.do:
                r = TN.rename_all([(x["path"], x["new"], x["film"], x.get("to")) for x in xs if x["new"] and not x["why"]])
                print(f"{len(r['done'])} Datei(en) umbenannt.", *(f"{n}: {why}" for n, why in r["failed"]), sep="\n")
            return 0
        ap = argparse.ArgumentParser(prog="dubsplice --tidy-name")
        ap.add_argument("files", nargs="+")
        ap.add_argument("--partner", default="", help="andere Fassung desselben Films, falls deren Name mehr verrät")
        ap.add_argument("--lang", default="", help="Sprache des Tons, kommt in den Namen: de, en, fr …")
        ap.add_argument("--tmdb-key", default=os.environ.get("TMDB_KEY", ""))
        ap.add_argument("--plain", action="store_true", help="ohne Auflösung, Ton und Codec")
        ap.add_argument("--spaces", action="store_true", help="„Titel (Jahr) Angaben“ statt „Titel.Jahr.Angaben“")
        ap.add_argument("--template", default="", help="eigener Aufbau, z. B. \"{title} ({year}) {edition} [{resolution} {audio}]\"")
        ap.add_argument("--parts", metavar="LISTE", help="nur diese Angaben im Namen, mit Komma: edition, language, resolution, source, audio, codec, group (der Gruppenname vom Ende des alten Namens)")
        ap.add_argument("--do", action="store_true", help="wirklich umbenennen")
        a, bad = ap.parse_args(argv), 0
        for f in a.files:
            c = TT.best(f, a.partner, ff.probe(f)["duration"], a.tmdb_key) if TN.can(f) else None
            if c is None:
                print(f"{f}\n   " + ("kein eindeutiger Film gefunden" if TN.can(f) else "keine einzelne Filmdatei"))
                bad += 1
                continue
            new = TN.proposal(f, c.title, c.year, a.lang, not a.plain, dots=not a.spaces, template=TN.check_template(a.template), original=c.extra.get("orig") or "", parts=TN.check_parts(a.parts))
            print(f"{f}\n   → {new}  ({c.source})")
            if a.do:
                TN.rename(f, new, film=dict(id=c.ids["IMDB"], title=c.title, year=c.year) if c.ids.get("IMDB") else None)
        if not a.do and bad < len(a.files):
            print("Mit --do wird umbenannt, --untidy-name nimmt es zurück.")
        return 1 if bad else 0
    except (ValueError, RuntimeError) as e:
        print(e)
        return 1


def find_name(argv):
    """dubsplice --find-name TITEL ODER DATEI – Titel und Jahr suchen und die passenden Dateinamen zeigen"""
    from . import titles as TT
    ap = argparse.ArgumentParser(prog="dubsplice --find-name")
    ap.add_argument("text", help="Titel oder Dateiname")
    ap.add_argument("--year", type=int, default=None)
    ap.add_argument("--series", action="store_true", help="Serie statt Film")
    ap.add_argument("--tmdb-key", default=os.environ.get("TMDB_KEY", ""), help="auch als Umgebungsvariable TMDB_KEY")
    a = ap.parse_args(argv)
    p = TT.guess(a.text)
    tv = a.series or bool(p["code"])
    hits, notes = TT.search(p["title"] or a.text, a.year or p["year"], "tv" if tv else "movie", a.tmdb_key)
    for n, c in enumerate(hits[:12]):
        print(f"{c.source:13} {c.label()}")
        ep = None
        if tv and p["code"] and n == 0:
            try:
                eps, best = TT.episodes(c, p, a.tmdb_key)
                ep = eps[best] if best is not None else None
            except Exception as e:      # noqa: BLE001
                notes.append(f"Folgen nicht ladbar: {e}")
        if n == 0:
            print("              " + TT.name(c.title, c.year, ep)[0])
    print("\n".join(notes if hits else ["Nichts gefunden.", *notes]))
    return 0 if hits else 1


def info(argv):
    """dubsplice --info REFERENZ ANDERE – technische Daten beider Dateien vergleichen."""
    from . import techinfo as TI
    ap = argparse.ArgumentParser(prog="dubsplice --info")
    ap.add_argument("a")
    ap.add_argument("b")
    a = ap.parse_args(argv)
    print("\n".join(TI.lines(TI.compare(TI.read(a.a), TI.read(a.b)), "Referenz", "Anzupassen")))
    return 0


def _version(text):
    """„film.avi#1“ -> (Pfad, Spur ab 0)"""
    path, sep, n = text.rpartition("#")
    return (path, int(n)) if sep and n.isdigit() and not os.path.exists(text) else (text, 0)


def doctor(argv):
    """dubsplice --doctor FILM – fertigen Film prüfen."""
    from . import doctor as DO
    ap = argparse.ArgumentParser(prog="dubsplice --doctor")
    ap.add_argument("path")
    ap.add_argument("--dub", type=int, help="Nummer der synchronisierten Tonspur, ab 0")
    ap.add_argument("--orig", type=int, help="Nummer der Originalspur, ab 0")
    ap.add_argument("--own", action="store_true", help="dein eigener Dub: Stellen zeigen, ohne Note")
    ap.add_argument("--english", action="store_true", help="Bericht auf Englisch, zum Beispiel für ein Forum")
    ap.add_argument("--report", action="store_true", help="Bericht (HTML) neben den Film legen")
    ap.add_argument("--markers", choices=("audacity", "edl", "csv", "llc"), help="Befunde als Marker-Datei neben den Film legen")
    ap.add_argument("--source", metavar="DATEI", help="Quelle der Synchronfassung: Was dort schon im Original läuft, etwa Lieder, kostet dann keine Punkte")
    ap.add_argument("--tolerance", metavar="FRÜH,SPÄT", help="ab so vielen ms zählt ein Versatz, sonst gilt die Einstellung (üblich 45,125)")
    ap.add_argument("--against", metavar="FILM2", help="zweite Fassung desselben Films prüfen und die Noten nebeneinander zeigen")
    ap.add_argument("--picture", action="store_true", help="auch jedes Bild prüfen: Standbild, Schwarzbild, durchlaufendes Bild (dauert länger)")
    a = ap.parse_args(argv)
    if a.tolerance:
        try:
            x = tuple(int(v) for v in a.tolerance.split(","))
            assert len(x) == 2 and all(10 <= v <= 500 for v in x)
        except (ValueError, AssertionError):
            ap.error("--tolerance braucht zwei Zahlen zwischen 10 und 500, zum Beispiel 45,125")
        DO.OWN[0] = x
    n = len(ff.probe(a.path)["audio"])
    if any(x is not None and not 0 <= x < n for x in (a.dub, a.orig)) or a.dub is not None and a.dub == a.orig:
        ap.exit(2, f"Diese Tonspur gibt es nicht (vorhanden: 0 bis {n - 1}, beide verschieden).\n")
    try:
        r = dict(DO.check(a.path, a.dub, a.orig, picture=a.picture, source=a.source), own=a.own)
        two = DO.check(a.against, picture=a.picture, source=a.source) if a.against else None
    except DO.DoctorError as e:
        ap.exit(2, f"{e}\n")
    if a.english:
        from . import english as EN
        print("\n".join(EN.lines(r)))
        return 0
    print("\n".join(DO.lines(r)))
    if two:
        show = lambda x: "–" if x is None else f"{x:.0f}"
        print(f"\nIm Vergleich mit {two['name']}:\n  {'Gesamt':16s} {r['total']:>4} {two['total']:>4}")
        for x, y in zip(r["parts"], two["parts"]):
            print(f"  {x['name']:16s} {show(x['points']):>4} {show(y['points']):>4}  {y['text']}")
    from . import issues as IS
    ch = IS.changes(a.path, r["items"], r["total"])
    if ch:
        print(f"Seit der letzten Prüfung ({ch['was']} Punkte): " + ("; ".join([f"neu: {t}" for t in ch["new"]] + [f"behoben: {t}" for t in ch["gone"]]) or "nichts Neues"))
    if a.report:
        print("Bericht: " + DO.write_report(r))
    if a.markers:
        from . import markers as MK
        print("Marker: " + MK.save(a.path, MK.points(r["items"]), a.markers))
    return 0


def doctor_folder(argv):
    """dubsplice --doctor-folder ORDNER – alle Filme eines Ordners prüfen, Ausreißer und Veränderungen nennen."""
    from . import doctor as DO
    if not argv or not os.path.isdir(argv[0]):
        print("Aufruf: --doctor-folder ORDNER")
        return 2
    print("\n".join(DO.many(argv[0], lambda n, k, name: print(f"[{n}/{k}] {name}", flush=True))))
    return 0


def _films(places):
    from . import library as LI
    return [f for p in places for f in ([p] if os.path.isfile(p) else [os.path.join(d, x) for d, _, xs in os.walk(p) for x in sorted(xs) if os.path.splitext(x)[1].lower() in LI.VIDEO_EXT and "_tmp" not in d])]


def listen(what, argv):
    """Mitschrift und Suche: --transcript FILM | --find-text "SATZ" ORT … | --find-sound TON ORT … | --same-dub FILM1 FILM2 (ORT = Film oder Ordner)"""
    from . import dna, transcript as TS
    name = os.path.basename
    try:
        if what == "--transcript" and len(argv) == 1:
            r = TS.report(argv[0], progress=lambda f, t="": print(f"[{f * 100:3.0f}%] {t}", flush=True))
            print(f"Mitschrift: {r['report']}")
            if r["subs"] and r["subs"][0] is not None:
                print(f"Untertitel und gesprochener Text stimmen zu {r['subs'][0] * 100:.0f} % überein.")
        elif what == "--find-text" and len(argv) >= 2:
            hits = TS.search(_films(argv[1:]), argv[0])
            print("\n".join(f"{q * 100:3.0f} %  {ff.fmt_time(t, ms=False)}  {name(p)}, Tonspur {k + 1}: {line}" for q, p, k, t, line in hits) or "Nichts gefunden.")
        elif what == "--find-sound" and len(argv) >= 2:
            hits = dna.search(argv[0], _films(argv[1:]))
            print("\n".join(f"{q * 100:3.0f} %  {ff.fmt_time(t, ms=False)}  {name(p)}, Tonspur {k + 1}" for q, p, k, t in hits) or "Nichts gefunden.")
        elif what == "--same-dub" and len(argv) == 2:
            for a in ff.probe(argv[1])["audio"]:
                share, n = dna.same_dub(argv[0], 0, argv[1], a["rel"])
                print(f"{name(argv[1])}, Tonspur {a['rel'] + 1}: " + ("dieselbe Sprachaufnahme" if share >= 0.5 else "eine andere Sprachaufnahme" if n >= 6 else "zu wenig Sprache für ein Urteil") + f" ({share * 100:.0f} % von {n} Stellen wiedergefunden)")
        else:
            print(listen.__doc__)
            return 2
    except RuntimeError as e:
        print(str(e).splitlines()[0])
        return 1
    return 0


def repair(argv):
    """dubsplice --repair FILM – Synchronspur eines fertigen Films neu am Originalton ausrichten. Das Ergebnis liegt daneben."""
    from . import doctor as DO, repair as RP
    if len(argv) != 1 or not os.path.isfile(argv[0]):
        print("Aufruf: --repair FILM")
        return 2
    try:
        r = DO.check(argv[0])
        todo = RP.fixable(r["items"])
        print("\n".join(["Das lässt sich vielleicht beheben:"] + [f"  {t}" for t in todo] if todo else ["Nichts gefunden, was sich durch Neuausrichten beheben lässt."]))
        if not todo:
            return 0
        out = run_job(RP.job(argv[0], r["items"], r["dub"], r["orig"], review=False), print, lambda d: None)
        print(f"Vorher {r['total']}, nachher {DO.check(out['output'])['total']} von 100: {out['output']}")
    except RuntimeError as e:
        print(str(e).splitlines()[0])
        return 1
    return 0


def flow(argv):
    """dubsplice --flows (gespeicherte Abläufe) | --flow NAME DATEI_ODER_ORDNER … (Ablauf ausführen). Angelegt werden sie im Browser unter „Werkzeuge“, „Abläufe“"""
    from . import flows as FW, tracksort as TSO
    got = FW.listed()
    if not argv:
        print("\n".join(f"{x['name']}: " + ", ".join(FW._tool(s["tool"])["name"] for s in x["steps"]) for x in got) or "Noch kein Ablauf gespeichert.")
        return 0
    x = next((x for x in got if x["name"].lower() == argv[0].lower()), None)
    if len(argv) < 2 or not x:
        print(flow.__doc__ if len(argv) < 2 else "Diesen Ablauf gibt es nicht.")
        return 2 if len(argv) < 2 else 1
    try:
        files = [q for p in argv[1:] for q in TSO.find(p)]
        r = FW.run_many(x["id"], files, lambda f, t="": None)
    except (ValueError, OSError) as e:
        print(e)
        return 1
    print("\n".join([*r["lines"], r["text"], *r["outs"]]))
    return 0


def file_tool(argv):
    """dubsplice --tools (Liste aller kleinen Werkzeuge mit ihren Angaben) | --tool NAME DATEI_ODER_ORDNER [angabe=wert …], zum Beispiel --tool convert film.mkv track=1 format=AC3"""
    from . import filetools as FT
    if not argv:
        for t in FT.spec():
            print(f"{t['id']}: {t['name']}. {t['text']}")
            for f in t["fields"]:
                print(f"    {f['key']}= {f['name']}" + (f" ({', '.join(str(o[0]) for o in f['options'])})" if f.get("options") else " (1 = ja)" if f["kind"] == "flag" else "") + (f", zum Beispiel {f['hint']}" if f.get("hint") else ""))
        return 0
    if len(argv) < 2 or any("=" not in x for x in argv[2:]):
        print(file_tool.__doc__)
        return 2
    q, last = dict(x.split("=", 1) for x in argv[2:]), [""]
    flags = {f["key"] for t in FT.spec() if t["id"] == argv[0] for f in t["fields"] if f["kind"] == "flag"}
    q = {k: v.lower() in ("1", "ja", "yes", "true") if k in flags else v.replace("\\n", "\n") for k, v in q.items()}

    def say(f, t=""):
        if t and t != last[0]:
            last[0] = t
            print(f"[{f * 100:3.0f}%] {t}", flush=True)
    try:
        r = FT.run(argv[0], argv[1], q, say)
    except (ValueError, RuntimeError, OSError, KeyError) as e:
        print(str(e).splitlines()[0])
        return 1
    print("\n".join([r["text"], *r.get("lines", []), *(["  ".join(str(c) for c in x[:3]) for x in r["table"]["rows"]] if r.get("table") else []), *filter(None, r.get("outs") or [r.get("out")])]))
    return 0


def sort_tracks(argv):
    """dubsplice --sort-tracks ORDNER_ODER_DATEI [--audio de,en] [--subs de] [--subs-mode all|forced|none] [--first de] [--unknown de] [--video en] [--no-names] [--no-comments]
    [--keep-doubles] [--clean] [--no-default] [--do] [--replace] – Spuren vieler Filme ordnen: Sprachen weglassen, Namen und Kennzeichen einheitlich setzen, --first stellt eine Sprache nach vorn, --unknown
    gilt für Spuren ohne Angabe, --clean leert Werbetexte, --no-default markiert keine Spur als Standard. Ohne --do nur zeigen. Geschrieben werden neue Dateien daneben, mit --replace kommt das Original in den Papierkorb."""
    from . import tracksort as TSO
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("folder")
    for k in ("audio", "subs", "first", "unknown", "video"):
        ap.add_argument("--" + k, default="")
    ap.add_argument("--subs-mode", default="all", choices=["all", "forced", "none"])
    for k in ("no-names", "no-comments", "keep-doubles", "clean", "no-default", "do", "replace"):
        ap.add_argument("--" + k, action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        print(sort_tracks.__doc__)
        return 2
    try:
        o = TSO.options(dict(audio=a.audio, subs=a.subs, subs_mode=a.subs_mode, first=a.first, unknown=a.unknown, video=a.video, names=not a.no_names, comments=not a.no_comments, doubles=not a.keep_doubles, clean=a.clean, nodefault=a.no_default))
        plans = TSO.scan(a.folder, o)
        for p in plans:
            print("\n".join(TSO.told(p)))
        if not a.do:
            return 0
        r = TSO.run(plans, a.replace)
    except (TSO.SortError, OSError, RuntimeError) as e:
        print(str(e).splitlines()[0])
        return 1
    print("\n".join([f"{len(r['done'])} geschrieben" + (f", davon {r['direct']} direkt geändert" if r["direct"] else ""), *r["done"], *r["bad"]]))
    return 1 if r["bad"] else 0


def refresh(argv):
    """dubsplice --refresh-sound FILM_ODER_TONDATEI [--track N] [--only hum,whistle,clicks,clip] [--noise light|strong] [--tones 9000,440] [--spans 0:10:00-0:12:30,…] [--sample ZEIT ORDNER] –
    eine Tonspur verbessern, ganz ohne Anpassen: Netzbrummen, Pfeiftöne, Knackser, übersteuerte Spitzen, auf Wunsch auch Rauschen und eigene Störtöne, im ganzen Film oder nur in
    Abschnitten. Schreibt eine Kopie daneben, die bisherige Spur bleibt darin. N zählt ab 1. --sample schreibt nur eine Hörprobe: vorher.wav, nachher.wav und entfernt.wav."""
    from . import refresh as RE
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("film")
    ap.add_argument("--track", type=int, default=1)
    ap.add_argument("--only", default=",".join(RE.KINDS))
    ap.add_argument("--noise", default="", choices=["", "light", "strong"])
    ap.add_argument("--tones", default="")
    ap.add_argument("--spans", default="")
    ap.add_argument("--sample", nargs=2, default=None)
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        a = None
    if a is None or not os.path.isfile(a.film) or set(a.only.split(",")) - set(RE.KINDS):
        print(refresh.__doc__)
        return 2
    last = [""]

    def say(f, t=""):
        if t and t != last[0]:
            last[0] = t
            print(f"[{f * 100:3.0f}%] {t}", flush=True)
    try:
        tones, spans = RE.tones(a.tones), RE.spans(a.spans)
        if a.sample:
            from . import clip as CL
            os.makedirs(a.sample[1], exist_ok=True)
            print(", ".join(RE.sample(a.film, a.track - 1, set(a.only.split(",")), a.noise, CL.parse(a.sample[0]) or 0.0, a.sample[1], tones, spans=spans, say=say)["told"]) + "\n" + a.sample[1])
            return 0
        r = RE.build(a.film, a.track - 1, set(a.only.split(",")), a.noise, say=say, tones=tones, spans=spans)
    except (RuntimeError, ValueError, OSError) as e:
        print(str(e).splitlines()[0])
        return 1
    print(RE.text(r) + "\n" + r["out"])
    return 0


def surround(argv):
    """dubsplice --surround FILM.mkv [de] [--voices DB] – aus der 5.1-Spur des Originals und der angepassten Stereo-Spur eine 5.1-Spur in der neuen Sprache bauen.
    Der Film muss beide Spuren schon enthalten. Schreibt eine Kopie daneben, das Bild bleibt unverändert."""
    from . import surround as SU
    louder = 0.0
    if "--voices" in argv[:-1]:                 # Stimmen lauter als im Original, die Musik bleibt
        k = argv.index("--voices")
        try:
            louder = min(10.0, max(-6.0, float(argv[k + 1].replace(",", "."))))
        except ValueError:
            print(surround.__doc__)
            return 2
        argv = argv[:k] + argv[k + 2:]
    if len(argv) not in (1, 2) or not os.path.isfile(argv[0]):
        print(surround.__doc__)
        return 2
    last = [""]

    def say(f, t=""):
        if t and t != last[0]:
            last[0] = t
            print(f"[{f * 100:3.0f}%] {t}", flush=True)
    try:
        r = SU.build(argv[0], argv[1] if len(argv) > 1 else "de", say=say, voices=louder)
    except (RuntimeError, ValueError, OSError) as e:
        print(str(e).splitlines()[0])
        return 1
    print(SU.told(r) + "\n" + r["out"])
    return 0


def finished(what, argv):
    """dubsplice --steady FILM.mkv [de] (leiernden Ton glätten: Kopie daneben, der Film muss auch den Originalton enthalten) |
    --inside DATEI (Datenrate über den Film, Bilddauer, Anteil der Verpackung)"""
    if not argv or not os.path.isfile(argv[0]) or len(argv) > (2 if what == "--steady" else 1):
        print(finished.__doc__)
        return 2
    last = [""]

    def say(f, t=""):
        if t and t != last[0]:
            last[0] = t
            print(f"[{f * 100:3.0f}%] {t}", flush=True)
    try:
        if what == "--steady":
            from . import flutter as FL
            r = FL.steady(argv[0], argv[1] if len(argv) > 1 else "de", say=say)
            print(FL.told(r))
            if r["out"]:
                print(r["out"])
        else:
            from . import packets as PK
            print("\n".join(PK.told(PK.read(argv[0]))))
    except (RuntimeError, ValueError, OSError) as e:
        print(str(e).splitlines()[0])
        return 1
    return 0


def from_project(what, argv):
    """dubsplice --sign-subs PROJEKT.dubsplice.json (übersetzte Schilder, die nur die Synchronfassung zeigt, als Forced-Untertitel ablesen) |
    --new-ref PROJEKT.dubsplice.json REFERENZ (denselben Film mit einer anderen Referenz neu aufbauen, eigene Änderungen wandern mit)"""
    if len(argv) != (1 if what == "--sign-subs" else 2) or not all(os.path.isfile(p) for p in argv) or not PF.is_project(argv[0]):
        print(from_project.__doc__)
        return 2
    last = [""]

    def say(f, t=""):
        if t and t != last[0]:
            last[0] = t
            print(f"[{f * 100:3.0f}%] {t}", flush=True)
    try:
        if what == "--sign-subs":
            from . import signs as SG
            r = SG.build(argv[0], say=say)
            print(SG.told(r) + (chr(10) + r["out"] if r["out"] else ""))
        else:
            import dataclasses
            from . import refill as RF
            from .pipeline import run_job
            print(run_job(dataclasses.replace(RF.with_ref(argv[0], argv[1]), review=False), print, lambda d: None)["output"])
    except (RuntimeError, ValueError, OSError) as e:
        print(str(e).splitlines()[0])
        return 1
    return 0


def clean(what, argv):
    """dubsplice --unneeded ORDNER [--trash DATEI …] (Quellen, die kein fertiger Film mehr braucht, und ausgelesene DVD-Ordner; --trash legt genannte in den Papierkorb) |
    --sort-folder ORDNER [--do] (lose Filme in Ordner je Titel legen, ohne --do nur zeigen) |
    --group-folder ORDNER (Projekt, Bericht und Hörproben fertiger Filme je in einen Unterordner „DubSplice“ räumen) |
    --offload ORDNER ZIEL [DATEI …] (Quellen fertiger Filme auf eine andere Platte verschieben, ohne Dateien alle; Projekte finden sie dort) |
    --wishlist [de] (Suchliste als CSV: welche Tonquelle fehlt noch?)"""
    from . import advice as AD, cleanup as CU
    size = lambda n: f"{n / 1e9:.1f} GB"
    try:
        if what == "--wishlist" and len(argv) <= 1:
            print(AD.wishlist(argv[0] if argv else "de").lstrip("\ufeff"), end="")
        elif what == "--unneeded" and argv and (len(argv) == 1 or argv[1] == "--trash" and len(argv) > 2):
            found = CU.scan(argv[0])
            if len(argv) == 1:
                for k, t in (("old", "Überholte Fassungen"), ("dvd", "Ausgelesene DVD-Ordner"), ("free", "Von keinem fertigen Film gebraucht"), ("used", "Noch gebraucht")):
                    xs = [x for x in found if x["kind"] == k]
                    if xs:
                        print(f"{t} ({size(sum(x['size'] for x in xs))}):")
                        print("\n".join(f"  {size(x['size']):>8}  {x['path']}\n            {x['why']}" for x in xs))
                s = CU.space(argv[0], found)
                names = dict(done="Fertige Filme", used="Noch gebraucht", remake="Tonstudio-Pakete und Hörproben", old="Überholte Fassungen", dvd="Ausgelesene DVD-Ordner", free="Von keinem fertigen Film gebraucht", rest="Übriges")
                print(f"Platz ({size(s['total'])}, frei {size(s['free'])}): " + ", ".join(f"{names[x['kind']]} {size(x['size'])}" for x in s["parts"]) + f". Außerdem Zwischenstände {size(s['cache'])} und Modelle {size(s['models'])}")
                return 0
            n, got, bad = CU.drop([os.path.abspath(os.path.expanduser(p)) for p in argv[2:]], found)
            print("\n".join([f"{n} im Papierkorb, {size(got)}", *bad]))
            return 1 if bad else 0
        elif what == "--group-folder" and len(argv) == 1:
            r = CU.group(argv[0])
            print(f"{r['n']} verschoben, {r['films']} Filme" if r["n"] else "Hier ist schon alles gruppiert.")
        elif what == "--offload" and len(argv) > 1:
            from . import offload as OFF
            found, last = CU.scan(argv[0]), [""]

            def say(f, t=""):
                name = t.split(", noch etwa")[0]
                if name != last[0]:
                    last[0] = name
                    print(f"[{f * 100:3.0f}%] {name}", flush=True)
            want = [os.path.abspath(os.path.expanduser(p)) for p in argv[2:]] or [x["path"] for x in found if x.get("move")]
            r = OFF.run(argv[0], argv[1], want, found, say=say)
            print("\n".join([f"{r['n']} ausgelagert, {size(r['bytes'])} frei geworden", *r["bad"]]))
            return 1 if r["bad"] else 0
        elif what == "--sort-folder" and argv and argv[1:] in ([], ["--do"]):
            rows = CU.sort_plan(argv[0])
            if len(argv) == 1:
                print("\n".join(f"{x['name']}  ->  {x['to']}/" for x in rows) or "Hier liegen keine losen Filme.")
                return 0
            n, bad = CU.sort_do(argv[0], rows)
            print("\n".join([f"{n} einsortiert", *bad]))
            return 1 if bad else 0
        else:
            print(clean.__doc__)
            return 2
    except ValueError as e:
        print(e)
        return 1
    return 0


def discs(argv):
    """dubsplice --discs ORDNER|ISO … [--take auto|all|1,3] [--audio de,en] [--subs de|none] [--small] [--out ZIEL]
    Alle Titel vieler DVDs und Blu-rays mit Laufzeit, Größe und Spuren zeigen. --take liest sie als MKV aus: auto nimmt den Film oder alle Folgen,
    all alles über fünf Minuten, sonst Nummern, sie gelten für jede Scheibe. Ohne --out landen sie neben der DVD"""
    from . import discread as DR, translate as TR
    ap = argparse.ArgumentParser(prog="dubsplice --discs", description=discs.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("places", nargs="+", metavar="ORDNER")
    ap.add_argument("--take", default="")
    ap.add_argument("--audio", help="nur Tonspuren in diesen Sprachen, als Kürzel mit Komma")
    ap.add_argument("--subs", help="nur Untertitel in diesen Sprachen, none: keine")
    ap.add_argument("--small", action="store_true", help="gebraucht wird nur der Ton: Das Bild wird klein. Beim Auslesen braucht es vorübergehend den vollen Platz, danach einen Bruchteil")
    ap.add_argument("--out", default="", metavar="ZIEL")
    a, last = ap.parse_args(argv), [-1]
    nos = {int(x) for x in a.take.split(",") if x.strip().isdigit()}
    if a.take and a.take not in ("auto", "all") and not nos:
        ap.error("--take braucht auto, all oder Nummern")

    def say(f, t=""):
        if int(f * 20) != last[0]:
            last[0] = int(f * 20)
            print(f"[{f * 100:3.0f}%] {t}", flush=True)
    try:
        xs, notes = DR.scan(a.places)
        want = lambda t: t["take"] if a.take == "auto" else not t["short"] and not t["whole"] if a.take == "all" else t["no"] in nos
        for x in xs:
            print(f"{x['name']} ({x['kind']}{', kopiergeschützt' if x['locked'] else ''})")
            for t in x["titles"]:
                print(f"  {'*' if t['take'] else ' '} {t['no']:3}  {ff.fmt_time(t['duration'], ms=False)}  {t['size'] / 1e9:6.2f} GB  {t['chapters']:3} Kapitel  Ton: {', '.join(t['audio']) or 'keiner'}" + (f"  Untertitel: {', '.join(t['subs'])}" if t["subs"] else "") + ("  (enthält andere Titel am Stück)" if t["whole"] else ""))
        print(*notes, sep="\n", end="\n" if notes else "")
        if not a.take:
            return 0

        def langs(k):
            if getattr(a, k) is None:
                return None
            names = {TR.lang_name(c.strip()) for c in getattr(a, k).split(",")}
            return [y for x in xs for t in x["titles"] for y in map(DR.label, t[k]) if y.split(",")[0] in names]
        r = DR.read([(x["path"], t["no"]) for x in xs if not x["locked"] for t in x["titles"] if want(t)], xs, a.out, print, say, dict(audio=langs("audio"), subs=langs("subs")), a.small)
        print(*r["files"], *r["bad"], sep="\n")
        return 1 if r["bad"] else 0
    except (ValueError, OSError) as x:
        print(x)
        return 1


def season(argv):
    """dubsplice --season ORDNER REFERENZ [REFERENZ2 …] [--do ZIEL] [--only S01E02,S01E03] [--langs de,en] [--names]
    Eine ganze Staffel anpassen: ORDNER enthält DVDs, Blu-rays oder Folgen mit dem Ton, REFERENZ die Folgen mit Nummern im Namen. Zugeordnet wird am Ton.
    Ohne --do nur zeigen. --langs: Sprache des Tons und der Referenz.
    --names: „Serie - S01E03 - Folgentitel“ in „Serie (Jahr)/Season 01“, die Titel kommen aus dem Internet"""
    from . import season as SE, series as SER, stock as ST
    ap = argparse.ArgumentParser(prog="dubsplice --season", description=season.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", metavar="ORDNER")
    ap.add_argument("refs", nargs="+", metavar="REFERENZ")
    ap.add_argument("--do", metavar="ZIEL")
    ap.add_argument("--only", default="")
    ap.add_argument("--langs", default="de,en")
    ap.add_argument("--names", action="store_true")
    ap.add_argument("--tmdb-key", default=os.environ.get("TMDB_KEY", ""))
    a, last = ap.parse_args(argv), [-1]
    lang, orig = (a.langs.split(",") + ["en"])[:2]

    def say(f, t=""):
        if int(f * 20) != last[0]:
            last[0] = int(f * 20)
            print(f"[{f * 100:3.0f}%] {t}", flush=True)
    try:
        r = SER.plan(a.folder, a.refs, orig, lang, say)
        if a.names:
            r["notes"] += SER.named(r["rows"], a.tmdb_key)
        print("\n".join(f"{x['code']}  {x['name']}  ->  {x.get('name_new') or os.path.basename(x['ref'])}" + (f"  ({x['warn']})" if x["warn"] else "") for x in r["rows"]) or "Keine Folge passt zu einer anderen.")
        print(*[f"Ohne Gegenstück: {x}" for x in r["left"] + r["missing"]], *r["notes"], sep="\n", end="\n" if r["left"] or r["missing"] or r["notes"] else "")
        if not a.do:
            return 0
        only = {SER.code(k) for x in a.only.split(",") if (k := SE.episode_key(x.strip()))}
        rows = [x for x in r["rows"] if (x["code"] in only if a.only else x["sure"])]
        os.makedirs(a.do, exist_ok=True)
        got = SER.read(r["folder"], rows, a.do, print, say)
        print(*got["bad"], sep="\n", end="\n" if got["bad"] else "")

        def work(p, out):
            x = main(["--en", p["ref"], "--de", p["adj"], "--out", SER.home(p["row"], out) if p["row"].get("show") else out, "--ref-lang", orig, "--adj-lang", lang, "--out-name", p["row"].get("name_new") or default_name(p["ref"], lang), "--de-track", str(_track(p["adj"], lang)), "--en-track", str(_track(p["ref"], orig))])
            if not isinstance(x, dict):
                raise RuntimeError("Die Folge ließ sich nicht rechnen.")
            return dict(output=x["output"], grade=x.get("grade"), why=(x.get("ampel") or ("", ""))[1])
        if got["pairs"]:
            print("Übersicht: " + ST.night([dict(p, name=os.path.splitext(os.path.basename(p["ref"]))[0], sure=True, done="", here=True) for p in got["pairs"]], a.do, work, len(got["pairs"])))
    except (ValueError, OSError) as x:
        print(x)
        return 1
    return 1 if got["bad"] else 0


def _track(path, lang):
    """Erste Tonspur in dieser Sprache, sonst die erste"""
    from . import translate as TR
    return next((t["rel"] for t in ff.probe(path)["audio"] if TR.lang_from_tag(t["lang"]) == lang), 0)


def setup(argv):
    """dubsplice --setup – Einrichtung in fünf Schritten, Enter lässt alles, wie es ist
    dubsplice --setup --show – zeigt nur, was eingestellt ist
    Ohne Fragen: --dub-lang de, --out ORDNER, --lookup, --posters und --imdb-list je mit on oder off"""
    from . import firstsetup as FS, translate as TR
    ap = argparse.ArgumentParser(prog="dubsplice --setup", description=setup.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--dub-lang", choices=sorted(TR.BY_CODE), metavar="KÜRZEL")
    ap.add_argument("--out", metavar="ORDNER", help='"" löscht den festen Zielordner')
    for n in ("--lookup", "--posters", "--imdb-list"):
        ap.add_argument(n, choices=("on", "off"))
    a = ap.parse_args(argv)
    given = {k: v for k, v in dict(lang=a.dub_lang, out=a.out, **{k: v and v == "on" for k, v in (("auto", a.lookup), ("poster", a.posters), ("imdb", a.imdb_list))}).items() if v is not None}

    def ask(text, check=lambda v: v):
        while True:
            v = input(text + " ").strip()
            if not v:
                return None
            try:
                return check(v)
            except ValueError as e:
                print(f"  {e}")

    def yes(v):
        if v.lower() not in ("j", "ja", "y", "yes", "n", "nein", "no"):
            raise ValueError("Bitte ja oder nein.")
        return v.lower()[0] in "jy"

    def code(v):
        if v.lower() not in TR.BY_CODE:
            raise ValueError("Möglich sind: " + ", ".join(sorted(TR.BY_CODE)))
        return v.lower()
    word = lambda x: "ja" if x else "nein"
    try:
        n = FS.now()
        if not given and not a.show:
            if not sys.stdin.isatty():
                print("Hier kann DubSplice nichts fragen. Gib die Antworten mit, siehe dubsplice --setup --help.")
                return 2
            print("Enter lässt alles, wie es ist.\n\n1/5 Programmteile")
            if n["ffmpeg"] and ask(f"  ffmpeg fehlt. Jetzt laden, rund {n['ffmpeg']['mb']} MB von {n['ffmpeg']['source']}? (ja/nein)", yes):
                main(["--get-ffmpeg"])
            elif not n["ffmpeg"]:
                print("  " + (n["problem"] or "Alles da."))
            print("2/5 Sprache")
            given["lang"] = ask(f"  In welcher Sprache willst du Filme hören? ({n['lang'] or 'de'})", code) or n["lang"] or "de"
            print("3/5 Ordner")
            given["out"] = ask(f"  Wohin mit fertigen Filmen? ({n['out'] or 'neben den Film mit dem guten Bild'})", FS.folder)
            read = ask("  Ordner deiner Sammlung, um passende Fassungen zu finden (leer: überspringen):", FS.folder)
            print("4/5 Filmdaten")
            given["auto"] = ask(f"  Titel im Internet nachschlagen? Übertragen wird nur der Titel. ({word(n['auto'])})", yes)
            if "tmdb" in n["keys"]:
                given["poster"] = ask(f"  Filmplakate von TMDB zeigen? ({word(n['poster'])})", yes)
            else:
                print("  Filmplakate brauchen einen kostenlosen TMDB-Schlüssel. Eintragen kannst du ihn im Browser unter „Einstellungen“.")
            n = FS.save({**{k: v for k, v in given.items() if v is not None}, "seen": True})
            if read:
                stock("--stock-read", [read])
                n = FS.now()
            print("5/5 Fertig\n")
        elif given:
            n = FS.save(dict(given, seen=True))
    except (EOFError, KeyboardInterrupt):
        print("\nAbgebrochen.")
        return 1
    except ValueError as e:
        print(e)
        return 1
    for k, v in (("Programmteile", n["problem"] or "vollständig"), ("Sprache", TR.lang_name(n["lang"] or "de")), ("Zielordner", (n["out"] + ("" if n["there"] else " (nicht erreichbar)")) if n["out"] else "neben dem Film mit dem guten Bild"),
                 ("Sammlung", ", ".join(n["places"]) or "noch nicht eingelesen"), ("Titel nachschlagen", word(n["auto"])), ("Filmplakate", word(n["poster"])),
                 ("Filmliste von IMDb", "geladen" if n["imdb_ready"] else "noch nicht geladen, das macht dubsplice --imdb-get" if n["imdb"] else "nein")):
        print(f"{k + ':':20} {v}")
    return 0


def profiles():
    """dubsplice --profiles – alle Profile und Vorlagen nebeneinander, eine Zeile je Einstellung"""
    from . import store as ST
    ps = ST.offers()

    def show(p, k):
        v = p.get(k)
        return "·" if k not in p else "Release-Regeln" if isinstance(v, dict) else "ja" if v is True else "nein" if v is False else str(v) or "–"
    for i, n in enumerate(ps, 1):
        print(f"{i}: {n}")
    keys = [k for k in dict.fromkeys(k for p in ps.values() for k in p) if len({show(p, k) for p in ps.values()}) > 1]
    rows = [["Einstellung", *(str(i) for i in range(1, len(ps) + 1))]] + [[k, *(show(p, k)[:18] for p in ps.values())] for k in keys]
    wide = [max(len(r[c]) for r in rows) for c in range(len(rows[0]))]
    print()
    for r in rows:
        print("  ".join(x.ljust(w) for x, w in zip(r, wide)).rstrip())
    print("\n· heißt: lässt die Einstellung, wie sie ist")
    return 0


def shelf(what, argv):
    """dubsplice --history [SUCHWORTE] (fertige Filme mit Nummer, Datum und Note) |
    --move-film NUMMER ORDNER (Film samt Bericht, Projekt und Hörproben verschieben) |
    --find-moved ORDNER (verschobene Filme und Quellen wiederfinden) |
    --missing-sources (welche Quellen fertiger Filme fehlen, und welches Laufwerk dafür angeschlossen werden müsste) |
    --needed-by DATEI (welche fertigen Filme entstanden aus dieser Quelle?) |
    --note NUMMER [TEXT] (Notiz lesen oder setzen, "" löscht sie) |
    --forget NUMMER … (fertige Filme aus der Liste nehmen, alle Dateien bleiben; „alle“ leert sie)"""
    import time
    from . import issues as IS, shelf as SH, store as ST, tidyname as TN
    line = lambda e: f"{e['id']}  {time.strftime('%d.%m.%Y', time.localtime(e['time']))}  {(e.get('grade') or {}).get('total', '–'):>3}  {'' if e['there'] else '(fehlt) '}{os.path.basename(e['output'])}"
    try:
        if what == "--history":
            words = " ".join(argv).lower().split()
            print("\n".join(line(e) for e in ST.history() if all(w in f"{e['output']} {e.get('ref')} {e.get('adj')} {IS.memo(e['output']) if e['there'] else ''}".lower() for w in words)) or "Nichts gefunden.")
        elif what == "--move-film" and len(argv) == 2:
            print("\n".join(SH.move(argv[0], argv[1])))
        elif what == "--find-moved" and len(argv) == 1 and os.path.isdir(argv[0]):
            print("\n".join([*(f"{n}: {d}" for n, d in SH.relocate(argv[0])), *(f"Quelle {n}: {p}" for n, p in SH.refind(argv[0]))]) or "Dort liegt nichts von dem, was vermisst wird.")
        elif what == "--missing-sources" and not argv:
            print("\n".join(TN.gone(r["path"]) + " Gebraucht für: " + ", ".join(r["films"]) for r in SH.missing()) or "Alle Quellen sind da.")
        elif what == "--needed-by" and len(argv) == 1:
            print("\n".join(line(e) for e in SH.needed_by(argv[0])) or "Kein fertiger Film im Verlauf entstand aus dieser Datei.")
        elif what == "--forget" and argv:
            gone = ST.drop_history([e["id"] for e in ST.history()] if argv == ["alle"] else argv)
            print("\n".join("Entfernt: " + os.path.basename(e["output"]) for e in gone) or "Nichts gefunden.")
            return 0 if gone else 1
        elif what == "--note" and len(argv) in (1, 2):
            e = next((x for x in ST.history() if x["id"] == argv[0] and x["there"]), None)
            if e is None:
                print("Diesen Film gibt es nicht mehr.")
                return 1
            print(IS.memo(e["output"], argv[1] if len(argv) == 2 else None) or "Keine Notiz.")
        else:
            print(shelf.__doc__)
            return 2
    except (ValueError, OSError) as e:
        print(str(e).splitlines()[0])
        return 1
    return 0


def fill(argv):
    """dubsplice --fill FILM VON-BIS … – im fertigen Film an diesen Stellen (wie 0:06:48-0:07:06) den Originalton nehmen und ihn daneben neu schreiben, ohne neu zu analysieren.
    Braucht die Projektdatei, die DubSplice neben den Film legt, und beide Quellen."""
    from . import refill as RF
    from .pipeline import run_job
    try:
        secs = lambda t: sum(float(x.replace(",", ".")) * 60 ** k for k, x in enumerate(reversed(t.split(":"))))
        places = [tuple(secs(t) for t in x.split("-")) for x in argv[1:]]
        ok = places and os.path.isfile(argv[0]) and all(len(x) == 2 and x[0] < x[1] for x in places)
    except ValueError:
        ok = False
    if not ok:
        print(fill.__doc__)
        return 2
    try:
        r = run_job(RF.job(argv[0], places), print, lambda d: None)
    except (RuntimeError, ValueError, OSError) as e:
        print(str(e).splitlines()[0])
        return 1
    print(r["output"])
    return 0


def read_subs(argv):
    """dubsplice --read-subs FILM [SPUR] [--lang de] – Bild-Untertitel von DVD oder Blu-ray (auch .idx, .sup) in Text umwandeln, als .srt daneben.
    SPUR zählt ab 0 unter den Untertiteln, ohne Angabe nimmt DubSplice die erste mit Bildern. Nutzt die Texterkennung von macOS, sonst tesseract."""
    from . import ocr as OC
    lang = None
    if "--lang" in argv[:-1]:
        k = argv.index("--lang")
        lang, argv = argv[k + 1], argv[:k] + argv[k + 2:]
    if len(argv) not in (1, 2) or not os.path.isfile(argv[0]) or len(argv) == 2 and not argv[1].isdigit():
        print(read_subs.__doc__)
        return 2
    try:
        r = OC.convert(argv[0], int(argv[1]) if len(argv) == 2 else None, lang)
    except (RuntimeError, ValueError, OSError) as e:
        print(str(e).splitlines()[0])
        return 1
    print(OC.told(r) + "\n" + r["out"])
    return 0


def straighten(argv):
    """dubsplice --straighten REFERENZ AUFNAHME [ZIEL.mkv] – eine Aufnahme begradigen, deren Tempo unterwegs schwankt.
    Verwendet wird jeweils die erste Tonspur. Schreibt eine neue Datei neben die Aufnahme, die sich danach normal anpassen lässt. Das Bild wird nicht neu kodiert."""
    from . import warp as W
    if len(argv) not in (2, 3) or not all(os.path.isfile(p) for p in argv[:2]) or len(argv) == 3 and os.path.exists(argv[2]):
        print(straighten.__doc__)
        return 2
    last = [""]

    def say(f, t=""):
        if t and t != last[0]:
            last[0] = t
            print(f"[{f * 100:3.0f}%] {t}", flush=True)
    try:
        r = W.straighten(argv[0], 0, argv[1], 0, argv[2] if len(argv) == 3 else None, say)
    except (RuntimeError, ValueError, OSError) as e:
        print(str(e).splitlines()[0])
        return 1
    print(W.told(r) + ("\n" + r["out"] if r["out"] else ""))
    return 0


def match_level(argv):
    """dubsplice --match-level PROJEKT.dubsplice.json – die neue Tonspur so laut wie den Originalton machen. Schreibt den Film neu daneben, ohne neue Analyse."""
    from . import moretools as MT
    if len(argv) != 1 or not os.path.isfile(argv[0]):
        print(match_level.__doc__)
        return 2
    last = [""]

    def say(f, t=""):
        if t and t != last[0]:
            last[0] = t
            print(f"[{f * 100:3.0f}%] {t}", flush=True)
    try:
        r = MT.level(argv[0], say)
    except (RuntimeError, ValueError, KeyError, OSError) as e:
        print(str(e).splitlines()[0])
        return 1
    print(MT.told_level(r) + "\n" + r["out"])
    return 0


def gap_subs(argv):
    """dubsplice --gap-subs PROJEKT.dubsplice.json | FILM.mkv [de] – Untertitel für die Stellen, die im fertigen Film im Original laufen, als eigene Datei daneben.
    Ein Film genügt, wenn Synchronspur und Originalton darin liegen, auch wenn er nicht mit DubSplice entstand.
    Mit der Umgebungsvariable DEEPSEEK_KEY übersetzt DeepSeek, mit DEEPL_KEY DeepL, sonst der eigene Rechner."""
    from . import gapsubs as GS
    if len(argv) not in (1, 2) or not os.path.isfile(argv[0]):
        print(gap_subs.__doc__)
        return 2
    last = [""]

    def say(f, t=""):
        if t and t != last[0]:
            last[0] = t
            print(f"[{f * 100:3.0f}%] {t}", flush=True)
    try:
        r = (GS.build if argv[0].endswith(".json") else GS.from_film)(argv[0], argv[1] if len(argv) > 1 else None, "deepseek:" + os.environ["DEEPSEEK_KEY"] if os.environ.get("DEEPSEEK_KEY") else os.environ.get("DEEPL_KEY", ""), say, print)
    except (RuntimeError, ValueError, KeyError, OSError, LookupError) as e:
        print(str(e).splitlines()[0])
        return 1
    print(GS.told(r) + "\n" + r["out"])
    return 0


def _numbers(t):
    """1,3-5 -> [1, 3, 4, 5]"""
    return [k for x in t.split(",") for u, _, v in [x.partition("-")] for k in range(int(u), int(v or u) + 1)]


def _shifts(xs):
    """["3:2,-1"] -> {3: [2, -1]}: von Hand nachgestellte Übergänge in Bildern"""
    out = {}
    for x in xs:
        k, _, by = x.partition(":")
        out[int(k)] = [int(n) for n in by.split(",")]
    return out


def other_cut(what, argv):
    """dubsplice --short-cut PROJEKT.dubsplice.json [--list | --pick 1,3-5] (Kurzfassung: Film ohne die Stellen, die im Original laufen. --list nennt sie mit Nummer, --pick lässt nur diese weg, --shift 2:3,-1 stellt Stelle 2 nach: Film 3 Bilder länger, weiter 1 Bild früher) |
    --mend-picture PROJEKT.dubsplice.json [VON-BIS …] (gestörtes Bild durch das der anderen Fassung ersetzen, Zeiten wie 0:32:24-0:32:36, ohne Angabe sucht DubSplice) |
    --titles PROJEKT.dubsplice.json [VON-BIS …] (Titel und Einblendungen der Synchronfassung: ohne Zeiten auflisten, mit Zeiten übernehmen) |
    --cut-ads PROJEKT.dubsplice.json [VON-BIS …] (Werbeblöcke im Bild der Referenz: ohne Zeiten nur nennen, mit Zeiten herausschneiden, mit --exact genau dort statt am nächsten Kameraschnitt).
    Geschrieben wird eine neue Datei neben dem Film. Bei --short-cut und --cut-ads bleibt das Bild unverändert, neu kodiert werden nur wenige Bilder an den Schnitten. --full kodiert alles neu."""
    from . import longcut as LC
    names, pick, moved, exact = what == "--short-cut" and "--list" in argv, None, {}, what == "--cut-ads" and "--exact" in argv
    full = "--full" in argv

    def secs(t):
        v = 0.0
        for x in t.split(":"):
            v = v * 60 + float(x.replace(",", "."))
        return v
    try:
        if what == "--short-cut":
            argv = [x for x in argv if x != "--list"]
            while "--shift" in argv:
                k = argv.index("--shift")
                moved.update(_shifts(argv[k + 1:k + 2]))
                argv = argv[:k] + argv[k + 2:]
            if "--pick" in argv:
                k = argv.index("--pick")
                pick, argv = _numbers(argv[k + 1]) if k + 1 < len(argv) else [], argv[:k] + argv[k + 2:]
                if not pick:
                    raise ValueError(what)
        argv = [x for x in argv if x != "--full" and not (exact and x == "--exact")]
        spans = [tuple(secs(t) for t in x.split("-")) for x in argv[1:]]
        ok = argv and os.path.isfile(argv[0]) and all(len(x) == 2 for x in spans) and (not spans or what != "--short-cut")
    except ValueError:
        ok = False
    if not ok:
        print(other_cut.__doc__)
        return 2
    last = [""]

    def say(f, t=""):
        if t and t != last[0]:
            last[0] = t
            print(f"[{f * 100:3.0f}%] {t}", flush=True)
    try:
        if what == "--short-cut":
            xs = LC.short_list(argv[0])
            if names:
                print("\n".join(f"{x['id']:3d}  bei {ff.fmt_time(x['at'], ms=False)}, {x['secs']:.0f} s" for x in xs) or "Der Film läuft schon überall in der neuen Sprache, es gibt nichts zu kürzen.")
                return 0
            wrong = [k for k in pick or [] if k not in {x["id"] for x in xs}]
            if wrong:
                print(f"Diese Nummern gibt es nicht: {', '.join(map(str, wrong))}. --list nennt alle.")
                return 1
        if what == "--cut-ads" and not spans:
            got = LC.ads(argv[0], say)
            t = lambda x: ff.fmt_time(x, ms=False)
            print("\n".join(f"{t(x['a'])}-{t(x['b'])}  {x['b'] - x['a']:.0f} s, {x['cuts']:.1f}-mal so viele Schnitte wie sonst" + (", Schwarzbild am Rand" if x["dark"] else "") for x in got) or "Keine Werbung gefunden.")
            if got:
                print("Sieh dir die Stellen an. Herausschneiden: dieselbe Zeile mit den Zeiten dahinter.")
            return 0
        if what == "--titles" and not spans:
            got = LC.title_list(argv[0], say)
            print("\n".join(f"{ff.fmt_time(x['raw'][0])}-{ff.fmt_time(x['raw'][1])}  {x['secs']:.1f} s  {x['text'].replace(chr(10), ' ')[:60]}".rstrip() for x in got) or "Keine andere Schrift gefunden.")
            if got:
                print("Übernehmen: dieselbe Zeile mit den Zeiten dahinter.")
            return 0
        r = LC.titles(argv[0], sorted(spans), say) if what == "--titles" else LC.shorten(argv[0], say=say, spans=sorted(spans) or None, pick=pick, trim=moved, exact=exact, whole=full) if what != "--mend-picture" else LC.mend(argv[0], spans or None, say=say)
    except (RuntimeError, ValueError, KeyError, OSError) as e:
        print(str(e).splitlines()[0])
        return 1
    print(LC.told(r) + "\n" + r["out"])
    return 0


def recut(argv):
    """dubsplice --recut PROJEKT.dubsplice.json [--check] [--keep VON-BIS …] [--out DATEI.mkv] – Bild nach dem Schnitt der Synchronfassung neu zusammensetzen:
    Ihr Ton läuft unverändert durch, das Bild kommt aus der Referenz, wo sie dieselbe Aufnahme zeigt, sonst aus der Synchronfassung.
    --check: nur sagen, wie viel aus der Referenz käme. --keep: hier das eigene Bild behalten, etwa im Vorspann (0:00-1:52, Zeiten der Synchronfassung)."""
    from . import recut as RC
    ap = argparse.ArgumentParser(prog="dubsplice --recut", description=recut.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", metavar="PROJEKT")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--keep", nargs="+", default=[], metavar="VON-BIS")
    ap.add_argument("--out", metavar="DATEI")
    a, last = ap.parse_args(argv), [""]

    def say(f, t=""):
        if t and t != last[0]:
            last[0] = t
            print(f"[{f * 100:3.0f}%] {t}", flush=True)
    try:
        keep = RC.spans(a.keep)
        r = RC.plan(a.project, keep, say) if a.check else RC.build(a.project, a.out, keep, say)
    except (RuntimeError, ValueError, KeyError, OSError) as e:
        print(str(e).splitlines()[0])
        return 1
    print(RC.told(r) + ("" if a.check else "\n" + r["out"]))
    return 0


def long_cut(argv):
    """dubsplice --long-cut PROJEKT.dubsplice.json [--sure] [--least S] [--scenes-only [--around S]] – Szenen, die es nur in der anderen Fassung gibt, samt Bild und Ton in den fertigen Film einsetzen.
    --list: Szenen nur auflisten, mit Nummer. --pick 1,3-5: genau diese einsetzen.
    --shift 3:2,-1,0: Szene 3 von Hand nachstellen, Anfang 2 Bilder später, Ende 1 früher, Einsatzstelle gleich. Auch mehrmals.
    --sure: nur bildgenau verortete, --least: nur Szenen ab so vielen Sekunden.
    --fit auto|whole|fill: Bild der Szenen wie im Film (üblich), ganz mit Balken oder die Fläche füllend.
    --project: nichts fertig schneiden, sondern ein Projekt für DaVinci Resolve, Premiere Pro und Shotcut anlegen, mit beiden Filmen und den Szenen an ihrem Platz.
    --full: das ganze Bild neu kodieren. Üblich ist das nur bei den Szenen und an den Schnitten, der übrige Film bleibt unverändert.
    --scenes-only: nur die zusätzlichen Szenen als eigene Datei, mit --around Sekunden Film davor und danach. Schreibt eine neue Datei daneben."""
    from . import longcut as LC
    p = argparse.ArgumentParser(prog="dubsplice --long-cut")
    p.add_argument("project")
    p.add_argument("--sure", action="store_true")
    p.add_argument("--least", type=float, default=LC.LEAST)
    p.add_argument("--scenes-only", action="store_true")
    p.add_argument("--fit", default="auto", choices=LC.FITS)
    p.add_argument("--around", type=float, default=2.0)
    p.add_argument("--list", action="store_true")
    p.add_argument("--pick", default="")
    p.add_argument("--project", action="store_true", dest="nle")
    p.add_argument("--full", action="store_true")
    p.add_argument("--shift", action="append", default=[], metavar="NR:ANFANG,ENDE[,STELLE]")
    a = p.parse_args(argv)
    last = [""]

    def say(f, t=""):
        if t and t != last[0] or int(f * 20) != last[-1]:
            last[:] = [t or last[0], int(f * 20)]
            print(f"[{f * 100:3.0f}%] {last[0]}", flush=True)
    try:
        if a.list:
            print(LC.list_text(LC.listed(a.project, say, max(0.5, a.least))))
            return 0
        pick = _numbers(a.pick) if a.pick else None
        if a.nle:
            from . import longproject as LP
            r = LP.build(a.project, pick, _shifts(a.shift), None, say)
            print(r["text"] + "\n" + r["folder"])
            return 0
        r = LC.build(a.project, pick=pick, least=max(0.5, a.least), sure=a.sure, say=say, trim=_shifts(a.shift), around=min(30.0, max(0.0, a.around)) if a.scenes_only else None, fit=a.fit, whole=a.full)
    except (RuntimeError, ValueError, KeyError, OSError) as e:
        print(str(e).splitlines()[0])
        return 1
    print(LC.told(r) + "\n" + r["out"])
    return 0


def wish(argv):
    """dubsplice --wish TITEL [BESCHREIBUNG] [NAME] – Wunsch für das Programm an den Entwickler schicken. Für Testende: Der Zugangscode steht in der Umgebungsvariablen DUBSPLICE_REPORT"""
    from . import reportsend as RS
    if not 1 <= len(argv) <= 3 or argv[0].startswith("-"):
        print(wish.__doc__)
        return 2
    try:
        r = RS.wish(os.environ.get("DUBSPLICE_REPORT", ""), *argv)
    except RS.SendError as e:
        print(e)
        return 1
    print(f"Angekommen, danke. Nummer {r['number']}.")
    return 0


def send_report(argv):
    """dubsplice --send-report DATEI "Was ist passiert?" [NAME] – gespeicherten Fehlerbericht (.zip) oder eine Stelle (.json aus --report-spot) an den Entwickler schicken.
    Für Testende: Der Zugangscode steht in der Umgebungsvariablen DUBSPLICE_REPORT"""
    import io
    import zipfile
    from . import reportsend as RS
    if not 2 <= len(argv) <= 3 or not os.path.isfile(argv[0]) or not argv[0].lower().endswith((".zip", ".json")):
        print(send_report.__doc__)
        return 2
    with open(argv[0], "rb") as f:
        data = f.read()
    if argv[0].lower().endswith(".json"):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("stelle.json", data)
        data = b.getvalue()
    try:
        r = RS.send(os.environ.get("DUBSPLICE_REPORT", ""), data, argv[1], argv[2] if len(argv) == 3 else "")
    except (RS.SendError, zipfile.BadZipFile) as e:
        print(e)
        return 1
    print(f"Angekommen, danke. Nummer {r['number']}.")
    return 0


def fix_aspect(argv):
    """dubsplice --fix-aspect FILM 4:3 – Seitenverhältnis eines fertigen Films berichtigen, ohne das Bild neu zu kodieren. Schreibt eine Datei daneben"""
    from . import aspect as AP
    if len(argv) != 2 or not os.path.isfile(argv[0]):
        print(fix_aspect.__doc__)
        return 2
    try:
        print(AP.fix(argv[0], argv[1]))
    except (ValueError, RuntimeError, OSError) as x:
        print(x)
        return 1
    return 0


def studio(argv):
    """dubsplice --studio FILM_ODER_PROJEKT [ZIELORDNER] – Paket fürs Tonstudio: Bild, Originalton und Synchronfassung als gleich lange Dateien, dazu ein Projekt für Resolve, Premiere, Shotcut, Nuendo, Cubase, Reaper und Samplitude"""
    from . import issues as IS, refill as RF, studio as SD, store as ST
    if not 1 <= len(argv) <= 2 or not os.path.isfile(argv[0]) or len(argv) == 2 and not os.path.isdir(argv[1]):
        print(studio.__doc__)
        return 2
    film = "" if PF.is_project(argv[0]) else argv[0]
    got = (argv[0], 0.0) if not film else RF.project_of(film)
    if not got:
        print("Zu diesem Film gibt es keine Projektdatei.")
        return 1
    e = next((x for x in ST.history() if film and os.path.abspath(x["output"]) == os.path.abspath(film)), {})
    try:
        r = SD.build(got[0], film, argv[1] if len(argv) == 2 else None, e.get("diag") or [], IS.pins(film) if film else [], got[1])
    except (ValueError, RuntimeError, OSError) as x:
        print(x)
        return 1
    print(f"{r['text']}\n{r['folder']}")
    return 0


def read_title(argv):
    """dubsplice --read-title FILM – Titel aus Vor- und Abspann lesen. Nachgeschlagen wird bei TMDB, wenn TMDB_KEY gesetzt ist"""
    from . import credits as CR
    if len(argv) != 1 or argv[0].startswith("-"):
        print(read_title.__doc__)
        return 2
    try:
        r = CR.identify(argv[0], os.environ.get("TMDB_KEY", ""), lambda f, t="": None)
    except (ValueError, RuntimeError, OSError) as e:
        print(str(e).splitlines()[0])
        return 2
    for c, n in r["hits"]:
        print(f"{c.label()}, {c.url}, gefunden über {', '.join(x.title() for x in n[:5])}")
    if not r["hits"]:
        print("Kein Film gefunden. Gelesen: " + (", ".join(r["people"]) or "keine Namen"))
    return 0 if r["hits"] else 1


def context_menu(argv):
    """dubsplice --context-menu on|off – „Mit DubSplice prüfen“ im Rechtsklick-Menü von Finder oder Explorer"""
    from . import rightclick as RC
    if argv not in (["on"], ["off"]):
        print(context_menu.__doc__)
        return 2
    try:
        RC.set_to(argv == ["on"])
    except OSError as e:
        print(e)
        return 1
    print("Eingetragen." if RC.state() else "Entfernt.")
    return 0


def overview(argv):
    """dubsplice --overview [ZIEL.html] – alle fertigen Filme auf einer Seite: Note, offene Punkte, Anteil Originalton"""
    from . import overview as OV
    if len(argv) > 1 or argv and argv[0].startswith("-"):
        print(overview.__doc__)
        return 2
    try:
        r = OV.write(os.path.abspath(argv[0] if argv else "Meine Filme.html"))
    except (ValueError, OSError) as e:
        print(e)
        return 1
    print(f"{r['films']} Filme, bei {r['open']} wartet noch etwas: {r['report']}")
    return 0


def english_report(argv):
    """dubsplice --english-report BERICHT.html … – Bericht oder Schnittbericht zusätzlich auf Englisch speichern"""
    from . import wording as WO
    if not argv or not all(os.path.isfile(p) and p.lower().endswith(".html") for p in argv):
        print(english_report.__doc__)
        return 2
    for p in argv:
        print("Gespeichert: " + WO.report(p))
    return 0


def cut_report(argv):
    """dubsplice --cut-report PROJEKT.dubsplice.json [--texts] – Was fehlt, was ist zusätzlich? Mit Standbildern. --texts sucht auch abweichende Schrift im Bild."""
    from . import cutreport as CR
    ps = [x for x in argv if x != "--texts"]
    if len(ps) != 1 or not os.path.isfile(ps[0]):
        print("Aufruf: --cut-report PROJEKT.dubsplice.json [--texts]")
        return 2
    try:
        r = CR.build(ps[0], find_texts="--texts" in argv)
    except (RuntimeError, ValueError, KeyError) as e:
        print(str(e).splitlines()[0])
        return 1
    print(f"{len(r['missing'])} Szenen fehlen, {len(r['extra'])} sind zusätzlich" + (f", {len(r['texts'])} Stellen mit anderer Schrift" if "--texts" in argv else "") + f": {r['report']}")
    with open(ps[0], encoding="utf-8") as f:
        u = CR.used(json.load(f))
    if u:
        print(f"Synchronton zu {u['share'] * 100:.0f} % verwendet, {u['scenes']} Szenen übrig ({ff.fmt_time(u['secs'], ms=False)})")
    return 0


def join(argv):
    """dubsplice --join TEIL1 [TEIL2 …] – mehrteilige Aufnahme verbinden, ohne neu zu kodieren. Mit einem Teil sucht DubSplice die übrigen selbst."""
    from . import parts as PA
    ps = PA.siblings(argv[0]) if len(argv) == 1 else argv
    if len(ps) < 2:
        print("Aufruf: --join TEIL1 [TEIL2 …]" if not argv else "Zu dieser Datei wurde kein zweiter Teil gefunden.")
        return 2
    try:
        print(PA.join(ps, print))
    except RuntimeError as e:
        print(str(e).splitlines()[0])
        return 1
    return 0


def proof_set(argv):
    """dubsplice --proof-set [--add FILM | --drop FILM | --run] – Prüfsatz: Filme, die nach Änderungen am Programm nachgerechnet werden. FILM = Kennung oder Teil des Namens, bei --add auch eine Projektdatei."""
    from . import proofset as PS, store as ST
    if argv[:1] == ["--add"] and len(argv) == 2 and PF.is_project(argv[1]):
        try:
            PS.add_project(argv[1])
        except ValueError as e:
            print(e)
            return 1
    elif argv[:1] in (["--add"], ["--drop"]) and len(argv) == 2:
        es = [(e["id"], os.path.basename(e["output"])) for e in ST.history() if e["has_project"] and not e["clip"]] if argv[0] == "--add" else [(x["id"], x["name"]) for x in PS.members()]
        hit = [i for i, n in es if i == argv[1]] or [i for i, n in es if argv[1].lower() in n.lower()]
        if len(hit) != 1:
            print("Dazu passt kein Film." if not hit else "Mehrere Filme passen:\n" + "\n".join(f"{i}  {n}" for i, n in es if i in hit))
            return 1
        try:
            (PS.add if argv[0] == "--add" else PS.drop)(hit[0])
        except ValueError as e:
            print(e)
            return 1
    elif argv and argv != ["--run"]:
        print(proof_set.__doc__)
        return 2
    got = PS.members()
    if argv == ["--run"]:
        got = []
        for x in PS.members():
            print(f"{x['name']} …", flush=True)
            got.append(PS.check(x))
    print("\n".join(PS.tell(x) for x in got) or "Im Prüfsatz ist noch kein Film.")
    return 1 if any(PS.bad(x) for x in got) else 0


def _clock(x):
    """„1:02:33“ oder „0:40,5“ in Sekunden"""
    try:
        return sum(float(v.replace(",", ".")) * 60 ** k for k, v in enumerate(reversed(x.strip().split(":"))))
    except ValueError:
        raise ValueError("Zeit bitte wie 0:19:33 angeben.") from None


def result_list(what, argv):
    """dubsplice --missing FILM_ODER_PROJEKT (wo die Synchronfassung fehlt, mit Zeit, Länge und Dialog) |
    --compare-results ALT NEU (zwei Ergebnisse desselben Films: nur die Unterschiede) |
    --evidence FILM_ODER_PROJEKT (wo Geräusche oder Bild die Lage der Synchronfassung bestätigen, und welche Stellen zum Anhören bleiben) |
    --spot FILM_ODER_PROJEKT ZEIT [--far] (Stelle klingt falsch: rund um diese Zeit neu messen und zeigen, wo der Ton hingehört)"""
    from . import resultlist as RL
    try:
        if what == "--spot" and len(argv) in (2, 3) and argv[2:] in ([], ["--far"]):
            from . import spot as SPOT
            t = _clock(argv[1])
            print(SPOT.told(SPOT.of_project(RL.project_of(argv[0]), t, far=len(argv) == 3), t))
            return 0
        if what == "--evidence" and len(argv) == 1:
            from . import evidence as EV, ff
            r = EV.of_project(RL.project_of(argv[0]))
            print("\n".join([EV.told(r), *(f"{ff.fmt_time(a, ms=False)} bis {ff.fmt_time(b, ms=False)}" for a, b in r["open"])]))
            return 0
        if what == "--missing" and len(argv) == 1:
            print(RL.missing_text(RL.missing(RL.project_of(argv[0]))), end="")
            return 0
        if what == "--compare-results" and len(argv) == 2:
            print(RL.compare_text(RL.compare(*map(RL.project_of, argv))), end="")
            return 0
    except (RL.ResultError, FileNotFoundError, ValueError) as e:
        print(str(e))
        return 1
    print(result_list.__doc__)
    return 2


def times(what, argv):
    """dubsplice --share-times PROJEKT_ODER_FILM ZIEL.json (Zuordnung weitergeben: nur die Zeiten, ohne Namen und Ton) |
    --share-project PROJEKT_ODER_FILM ZIEL.json (ganzes Projekt zum Einschicken: mit Prüfpunkten und Antworten, ohne Ordner, Namen und Sätze aus dem Film) |
    --tester-report PROJEKT_ODER_FILM ZIEL.zip (Sammelbericht: Befunde, Notizen und Projekt, ohne Namen, Ton und Bild) |
    --use-times ZUORDNUNG.json --en REFERENZ --de FASSUNG [--en-track N] [--de-track N] [--out ORDNER] [--plan-only] (fremde Zuordnung auf die eigenen Dateien anwenden) |
    --take-over FILM (ergänzte Fassung ersetzt die bisherige, diese kommt in den Papierkorb) |
    --report-spot PROJEKT_ODER_FILM 1:02:03 ZIEL.json ["Was stimmt dort nicht?"] (eine Stelle für einen Fehlerbericht speichern: nur Zahlen, ohne Namen und Ton) |
    --sample-spot PROJEKT_ODER_FILM 1:02:03 ORDNER (kurzer Ausschnitt aus beiden Dateien samt Schnittplan, zum Nachstellen eines Fehlers)"""
    from . import refill as RF, sharing as SC, shelf as SH, store as ST
    try:
        if what in ("--share-times", "--share-project") and len(argv) == 2:
            p = argv[0] if PF.is_project(argv[0]) else (RF.project_of(argv[0]) or (None,))[0]
            if not p:
                print("Zu diesem Film gibt es keine Projektdatei.")
                return 1
            print("Gespeichert: " + SC.write(p, argv[1], what == "--share-project"))
            return 0
        if what == "--tester-report" and len(argv) == 2:
            from . import issues as IS
            p = argv[0] if PF.is_project(argv[0]) else (RF.project_of(argv[0]) or (None,))[0]
            if not p:
                print("Zu diesem Film gibt es keine Projektdatei.")
                return 1
            e = next((x for x in ST.history() if x["there"] and (SH._same(x["output"], argv[0]) or x.get("project") and SH._same(x["project"], p))), None)
            print("Gespeichert: " + SC.bundle(p, argv[1], *((e["output"], e.get("diag") or [], IS.memo(e["output"])) if e else ())))
            return 0
        if what == "--report-spot" and len(argv) in (3, 4):
            from . import clip as CL
            got = (argv[0], 0.0) if PF.is_project(argv[0]) else RF.project_of(argv[0])
            if not got:
                print("Zu diesem Film gibt es keine Projektdatei.")
                return 1
            with open(argv[2], "w", encoding="utf-8") as f:
                json.dump(SC.spot(got[0], (CL.parse(argv[1]) or 0) + got[1], argv[3] if len(argv) == 4 else ""), f, ensure_ascii=False, indent=1)
            print("Gespeichert: " + argv[2])
            return 0
        if what == "--sample-spot" and len(argv) == 3:
            from . import clip as CL, sample as SMP
            got = (argv[0], 0.0) if PF.is_project(argv[0]) else RF.project_of(argv[0])
            if not got:
                print("Zu diesem Film gibt es keine Projektdatei.")
                return 1
            os.makedirs(argv[2], exist_ok=True)
            print("\n".join("Gespeichert: " + x for x in SMP.cut(got[0], (CL.parse(argv[1]) or 0) + got[1], argv[2])))
            return 0
        if what == "--take-over" and len(argv) == 1:
            e = next((x for x in ST.history() if SH._same(x["output"], argv[0])), None)
            if not e:
                print("Dieser Film steht nicht im Verlauf.")
                return 1
            print("Ersetzt: " + SH.take_over(e["id"]))
            return 0
        if what == "--use-times" and argv:
            ap = argparse.ArgumentParser(prog="dubsplice --use-times")
            ap.add_argument("file")
            ap.add_argument("--en", required=True, help="Referenz: Bild und Länge")
            ap.add_argument("--de", required=True, help="Fassung mit dem gewünschten Ton")
            ap.add_argument("--en-track", type=int, default=0)
            ap.add_argument("--de-track", type=int, default=0)
            ap.add_argument("--out", default="", help="Zielordner, sonst neben der Referenz")
            ap.add_argument("--plan-only", action="store_true", help="nur die Projektdatei schreiben, noch nicht den Film")
            a = ap.parse_args(argv)
            with open(a.file, encoding="utf-8") as f:
                r = SC.use(f.read(), a.en, a.en_track, a.de, a.de_track, a.out or os.path.dirname(os.path.abspath(a.en)))
            print(r["text"] + "\nProjekt: " + r["project"])
            if not a.plan_only:
                with open(r["project"], encoding="utf-8") as f:
                    j = json.load(f)["job"]
                print("Fertig: " + run_job(ST.job_from(j, project_file=r["project"], review=False, out_name=PF.stem(os.path.basename(r["project"]))), print, lambda d: None)["output"])
            return 0
    except (ValueError, OSError, RuntimeError, IndexError) as e:
        print(e)
        return 1
    print(times.__doc__)
    return 2


def golden(argv):
    """dubsplice --golden ORDNER – fertige Filme anhand ihrer Projektdateien nachrechnen: Kommt noch dieselbe Schnittliste heraus?"""
    from . import golden as GO
    if len(argv) != 1 or not os.path.exists(argv[0]):
        print("Aufruf: --golden ORDNER_ODER_PROJEKTDATEI")
        return 2
    print("\n".join(GO.run(argv[0], lambda t: print(t, flush=True))))
    return 0


def stock(what, argv):
    """Filmbestand über mehrere Ordner und Festplatten: --stock-read [ORDNER …] (ohne Ordner: alle bekannten auffrischen) | --stock-list [SUCHWORTE] |
    --stock-pairs [de] [--eye] (passende Fassungen vorschlagen, --eye auch am Bild suchen) | --stock-forget ORDNER |
    --stock-versions (Fassungen desselben Films vergleichen) | --stock-news [de] (Ordner auffrischen, nur neue Paare nennen) |
    --stock-run ZIELORDNER [de] [ZAHL] (alle sicheren Vorschläge nacheinander rechnen, höchstens ZAHL, mit Übersicht am Schluss) |
    --stock-advice missing|series|sagas|second|again|recut|patterns [de] (Filme ohne diese Sprache, Lücken in Serien, fehlende Teile von Filmreihen, zweite Fassung für Filme mit Lücken, wo sich Neurechnen lohnt) |
    --stock-hide PFAD done|no|show (Film als erledigt oder unerwünscht ausblenden, wieder zeigen) | --spot-check [ZAHL] (fertige Filme stichprobenartig auf Dateischäden prüfen) |
    --imdb-get (IMDb-Filmliste laden und einlesen, rund 760 MB, nur für private Nutzung) |
    --imdb-load ORDNER (Titel aus title.basics.tsv.gz und title.akas.tsv.gz übernehmen, selbst zu laden von datasets.imdbws.com, nur für private Nutzung)"""
    from . import stock as ST
    last = []

    def say(f, t):                                  # jede Datei einmal nennen, wenn sie an der Reihe ist
        head, *busy = t.split("\n")
        for x in [x for x in busy if x not in last] or ([] if busy else [""]):
            print(f"[{f * 100:3.0f}%] {head}{': ' if x else ''}{x}", file=sys.stderr, flush=True)
        last[:] = busy
    try:
        if what == "--stock-read":
            r = ST.read(argv or [p["path"] for p in ST.places() if p["here"]], say)
            print(ST.told(r))
            print(*(f"  {n}: {w}" for n, w in r["bad"]), sep="\n")
        elif what == "--stock-list":
            xs = ST.search(" ".join(argv))
            print("\n".join(f"{x['text']}\n   {x['path']}" + ("" if x["here"] else "  (nicht angeschlossen)") for x in xs) or "Nichts gefunden.")
        elif what == "--stock-pairs" and len([x for x in argv if x != "--eye"]) <= 1:
            lang = next((x for x in argv if x != "--eye"), "de")
            print("\n\n".join(map(ST.tell, ST.pairs(lang, say, "--eye" in argv))) or "Keine passenden Fassungen gefunden.")
        elif what == "--imdb-get" and not argv:
            from . import imdb
            print(f"{imdb.update(say)} Filme übernommen.")
        elif what == "--imdb-load" and len(argv) == 1:
            from . import imdb
            print(f"{imdb.load(argv[0], say)} Filme übernommen. Die Listen in diesem Ordner werden nicht mehr gebraucht.")
        elif what == "--stock-advice" and len(argv) in (1, 2) and argv[0] in ("missing", "series", "sagas", "second", "again", "recut", "patterns"):
            from . import advice
            print("\n".join(x["text"] for x in advice.lines(argv[0], argv[1] if len(argv) == 2 else "de")))
        elif what == "--stock-hide" and len(argv) == 2:
            from . import advice
            advice.hide(os.path.abspath(argv[0]), argv[1])
        elif what == "--spot-check" and len(argv) <= 1 and all(x.isdigit() for x in argv):
            from . import advice
            got = advice.spot_check(int(argv[0]) if argv else 3, say)
            print("\n".join(f"{x['path']}: {x['bad'] or 'in Ordnung'}" for x in got) or "Es gibt noch keine fertigen Filme zu prüfen.")
            return 1 if any(x["bad"] for x in got) else 0
        elif what == "--stock-versions" and not argv:
            print("\n\n".join(map(ST.tell_versions, ST.versions(say))) or "Kein Film liegt in mehreren Fassungen vor.")
        elif what == "--stock-news" and len(argv) <= 1:
            print("\n\n".join(map(ST.tell, ST.news(argv[0] if argv else "de", say))) or "Nichts Neues.")
        elif what == "--stock-run" and argv and os.path.isdir(argv[0]) and all(x.isdigit() or len(x) == 2 for x in argv[1:]):
            lang = next((x for x in argv[1:] if not x.isdigit()), "de")

            def work(p, out):
                r = main(["--en", p["ref"], "--de", p["adj"], "--out", out, "--out-name", safe_name(p["name"]), "--ref-lang", next((x for x in p["langs"] if x != lang), "en"), "--adj-lang", lang])
                if not isinstance(r, dict):
                    raise RuntimeError("Der Film ließ sich nicht rechnen.")
                return dict(output=r["output"], grade=r.get("grade"), why=(r.get("ampel") or ("", ""))[1])
            print("Übersicht: " + ST.night(ST.pairs(lang, say), argv[0], work, next((int(x) for x in argv[1:] if x.isdigit()), 20)))
        elif what == "--stock-forget" and len(argv) == 1:
            print(f"{ST.forget(argv[0])} Filme aus dem Bestand genommen. Die Dateien sind unverändert.")
        else:
            print(stock.__doc__)
            return 2
    except (ValueError, OSError) as e:
        print(e)
        return 1
    return 0


def archive(what, argv):
    """--archive ORDNER [de,en] (diese Sprachen soll jeder Film haben) | --catalog ORDNER [SUCHWORTE] | --same-films ORDNER | --fit-matrix FILME TONQUELLEN (Ordner oder Dateien) |
    --check-tools | --backup DATEI.zip | --restore-backup DATEI.zip"""
    from . import archive as AR
    say = lambda t: print(t, flush=True)
    try:
        if what == "--archive" and len(argv) in (1, 2) and os.path.isdir(argv[0]):
            print("\n".join(AR.inspect(argv[0], say, tuple(x.strip() for x in argv[1].split(",") if x.strip()) if len(argv) > 1 else ())))
        elif what == "--catalog" and argv and os.path.exists(argv[0]):
            print("\n".join(AR.catalog(argv[0], " ".join(argv[1:]))))
        elif what == "--same-films" and len(argv) == 1 and os.path.isdir(argv[0]):
            from .pipeline import check_pair as cp
            print("\n".join(AR.duplicates(argv[0], lambda r, s: cp(r, 0, s, 0), say)))
        elif what == "--check-tools" and not argv:
            lines, good = AR.tools()
            print("\n".join(lines))
            return 0 if good else 1
        elif what == "--fit-matrix" and len(argv) == 2 and all(os.path.exists(x) for x in argv):
            from .pipeline import check_pair as cp
            a, b = ([x] if os.path.isfile(x) else AR.media(x) for x in argv)
            print("\n".join(AR.matrix(a, b, lambda r, s: cp(r, 0, s, 0), say)))
        elif what == "--backup" and len(argv) == 1:
            print("Gesichert: " + ", ".join(AR.backup(argv[0])))
        elif what == "--restore-backup" and len(argv) == 1 and os.path.isfile(argv[0]):
            print("Zurückgespielt: " + ", ".join(AR.restore(argv[0])))
        else:
            print(archive.__doc__)
            return 2
    except (ValueError, OSError, zipfile.BadZipFile) as e:
        print(e)
        return 1
    return 0


def meta_diff(argv):
    """dubsplice --meta-diff VORHER NACHHER – Was hat sich an Spuren, Kapiteln und Angaben geändert?"""
    from . import manifest as MF
    if len(argv) != 2 or not all(os.path.isfile(x) for x in argv):
        print("Aufruf: --meta-diff VORHER NACHHER")
        return 2
    print("\n".join(MF.diff(*(ff.probe(x) for x in argv))) or "Keine Unterschiede.")
    return 0


def mistakes():
    """dubsplice --mistakes – alle Befunde, die du als „kein Fehler“ markiert hast."""
    from . import issues as IS
    print("\n".join(f"{t}" + (f"  ({n})" if n else "") for t, n in IS.mistaken()) or "Nichts als „kein Fehler“ markiert.")
    return 0


def sync_subs(argv):
    """dubsplice --sync-subs FILM DATEI.srt … – Untertitel am Sprechrhythmus prüfen und berichtigt daneben speichern."""
    from . import subcheck as SK
    if len(argv) < 2:
        print("Aufruf: --sync-subs FILM DATEI.srt [weitere.srt …]")
        return 2
    try:
        rs = SK.fit_files(argv[0], argv[1:])
    except RuntimeError as e:
        print(str(e).splitlines()[0])
        return 2
    for r in rs:
        print(f"{r['name']}: {r['text']}" + (f" (Übereinstimmung {r['now']:.2f} → {r['score']:.2f})" if r["score"] is not None else ""))
        if r["out"]:
            print("  Berichtigt gespeichert: " + r["out"])
        for x in r["items"]:
            print(f"  {x['title']}. {x['cause']}")
    best = [r for r in rs if r["score"] is not None]
    if len(rs) > 1 and best:
        print("Am besten passt: " + max(best, key=lambda r: r["score"])["name"])
    return 0


def pair_folders(argv):
    """dubsplice --pair-folders REFERENZEN ANZUPASSENDE – welche Filme gehören zusammen?"""
    from . import library as LI
    from .pipeline import check_pair
    if len(argv) != 2 or not all(os.path.isdir(x) for x in argv):
        print("Aufruf: --pair-folders ORDNER_REFERENZ ORDNER_ANZUPASSEND")
        return 2
    pairs, a, b = LI.pair(LI.films(argv[0]), LI.films(argv[1]), lambda x, y: check_pair(x, 0, y, 0)["verdict"], progress=lambda f, t: print(f"[{f * 100:3.0f}%] {t}"))
    for p in pairs:
        print(f"{'✓' if p['sure'] else '?'} {os.path.basename(p['ref'])}  ⇐  {os.path.basename(p['adj'])}")
    for x in a + b:
        print(f"– {os.path.basename(x)}: kein Gegenstück gefunden")
    return 0


def rate(argv):
    """dubsplice --rate DATEI … – alle Tonspuren bewerten, die beste zuerst."""
    from . import quality as QL
    ap = argparse.ArgumentParser(prog="dubsplice --rate")
    ap.add_argument("path", nargs="+")
    a = ap.parse_args(argv)
    print("\n".join(QL.lines(QL.rate([(p, k) for p in a.path for k in range(len(ff.probe(p)["audio"]))]))))
    return 0


def compare_picture(argv):
    """dubsplice --compare-picture A B [ORDNER] – dieselben Bilder beider Fassungen vergleichen, auf Wunsch als Bilderpaare in einen Ordner legen"""
    from . import sharper as SHP
    if not 2 <= len(argv) <= 3 or not all(os.path.isfile(x) for x in argv[:2]) or len(argv) == 3 and not os.path.isdir(argv[2]):
        print(compare_picture.__doc__)
        return 2
    r = SHP.compare(*(ff.probe(x) for x in argv[:2]), names=("A", "B"))
    print("\n".join(r["notes"]))
    for k, (t, u) in enumerate(r["pairs"], 1):
        print(f"Bild {k}: A {ff.fmt_time(t)}, B {ff.fmt_time(u)}")
        for side, p, x in (("A", argv[0], t), ("B", argv[1], u)) if len(argv) == 3 else ():
            with open(os.path.join(argv[2], f"Bild{k}_{side}.jpg"), "wb") as f:
                f.write(SHP.picture(p, x, 960))
    return 0 if r["pairs"] else 1


def check_pair(argv):
    """dubsplice --check-pair A B – Schnelltest: derselbe Film?"""
    from .pipeline import check_pair as cp
    ap = argparse.ArgumentParser(prog="dubsplice --check-pair")
    ap.add_argument("a")
    ap.add_argument("b")
    a = ap.parse_args(argv)
    try:
        r = cp(dvd.resolve(a.a, print), 0, dvd.resolve(a.b, print), 0)
    except (RuntimeError, OSError) as e:
        print(str(e).splitlines()[0])
        return 2
    print(r["text"])
    return {"same": 0, "different": 1, "unsure": 2}[r["verdict"]]


def parse_tracks(text):
    out = []
    for part in text.split(","):
        m = re.fullmatch(r"(?:(neu)|([as])(\d+))(\*?)(!?)(?:=(.*))?", part.strip())
        if not m:
            raise ValueError(f"„{part.strip()}“ verstehe ich nicht (erlaubt: neu, a0, s0, mit *, ! und =Name).")
        out.append(dict(kind="new" if m[1] else "audio" if m[2] == "a" else "sub", rel=int(m[3] or 0), default=bool(m[4]), title=m[6], **({"flags": ["original"]} if m[5] else {})))
    return out


def list_tracks(argv):
    """dubsplice --list-tracks DATEI – Spuren für --tracks anzeigen."""
    ap = argparse.ArgumentParser(prog="dubsplice --list-tracks")
    ap.add_argument("path")
    a = ap.parse_args(argv)
    for t in O.track_list(ff.probe(a.path)):
        more = [t["lang"] or "Sprache unbekannt", f"„{t['title']}“" if t["title"] else "", *(O.FLAG_NAMES[f] for f in t["flags"]),
                "Standard" if t["default"] else ""]
        print(f"{'a' if t['kind'] == 'audio' else 's'}{t['rel']}  {t['text']}, {', '.join(x for x in more if x)}")
    return 0


def dvd_list(argv):
    """dubsplice --dvd-list ORDNER – Titel einer DVD anzeigen."""
    ap = argparse.ArgumentParser(prog="dubsplice --dvd-list")
    ap.add_argument("path")
    a = ap.parse_args(argv)
    if not dvd.is_dvd(a.path):
        ap.exit(2, "Hier ist keine DVD.\n")
    for t in dvd.describe(a.path):
        print(f"{t['no']:3d}  {ff.fmt_time(t['duration'], ms=False)}  {t['chapters']:2d} Kapitel  Ton: {', '.join(t['audio']) or '–'}" +
              (f"  Untertitel: {', '.join(t['subs'])}" if t["subs"] else "") + ("  (Hauptfilm)" if t["main"] else ""))
    return 0


def compare(argv):
    """dubsplice --compare A.mkv B.mkv [--own] – zwei fertige Fassungen vergleichen."""
    from . import compare as CP
    ap = argparse.ArgumentParser(prog="dubsplice --compare")
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--out", default=None, help="Ordner für Bericht und Hörproben")
    ap.add_argument("--own", action="store_true", help="A ist dein eigener Dub: nur zeigen, wo B abweicht, ohne Urteil")
    a = ap.parse_args(argv)
    try:
        CP.compare(a.a, a.b, print, out=a.out, own=a.own)
    except CP.CompareError as e:
        ap.exit(2, f"{e}\n")
    return 0


def check_file(argv):
    """dubsplice --check-file DATEI.mkv [--repair] – fertige Datei prüfen und bei Bedarf reparieren."""
    from . import filecheck
    ap = argparse.ArgumentParser(prog="dubsplice --check-file")
    ap.add_argument("path")
    ap.add_argument("--repair", action="store_true", help="bei Fehlern eine reparierte Kopie anlegen")
    a = ap.parse_args(argv)
    r = filecheck.check_file(a.path, print, ask_repair=lambda t: a.repair)
    print("OK" if r["ok"] else "PROBLEME")
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    rc = main()
    sys.exit(rc if isinstance(rc, int) else 0)
