# Arbeitsanleitung für KI-Helfer

Diese Datei sagt, wie in diesem Projekt gearbeitet wird. Sie gilt für jeden Assistenten und hilft auch Menschen beim Einstieg. **Warum** etwas so ist, steht in [decision.md](decision.md), was schon geht und was fehlt, in der [Ideenliste](movie-dub-feature-audit.md).

## Worum es geht

DubSplice setzt die Tonspur einer Filmfassung (meist Deutsch) auf das Bild einer anderen. Es baut auf [DubSync 2.1 Beta von xXMoMoHXx](https://github.com/xXMoMoHXx/DubSync) auf und steht unter der GPL v3, entwickelt auf dem Mac, Arbeitsbranch `macos`. Sichtbar heißt das Programm DubSplice, das Python-Paket weiter `dubsplice` (decision.md, 44).

| Begriff | Bedeutung |
|---|---|
| **Referenz** (`en`) | Fassung mit dem guten Bild. Sie bestimmt Bild und Länge. Die Sprache ist frei, `en` ist nur der Name im Code |
| **Anzupassende Fassung** (`de`) | Datei mit dem gewünschten Ton |
| **Zweite Fassung** (`alt`, `de2`) | füllt Szenen, die der ersten fehlen |
| **Schnittliste** (`segs`) | Stücke der neuen Spur auf der Zeitachse der Referenz: `src` (`de`, `en`, `sil`), `a`, `b` in Sekunden, `gain` in dB |
| **Versatz** (`d`) | Zeit in der anzupassenden Fassung = Zeit in der Referenz + `d` |

## Regeln

1. **Sprache:** Oberfläche, Kommentare, Fehlermeldungen, Commits und Dokumente sind deutsch. Texte sind kurz, ohne Fachjargon, und sagen, was zu tun ist.
2. **Quelldateien nie verändern.** Alles entsteht in `_<Name>_tmp` neben dem Ziel und kommt erst nach der Schlusskontrolle an seinen Platz.
3. **Nichts behaupten, was nicht geprüft ist.** Grenzen und ungetestete Fälle nennen, auch wenn das Ergebnis schlecht aussieht.
4. **Erst messen, dann Schwellen setzen.** Jede Schwelle wird an künstlichen Filmen mit bekannter Wahrheit *und* an echten Filmen geeicht. Gute Filme müssen ohne Befund bleiben.
5. **Commits nur auf ausdrücklichen Wunsch.** Ein Commit ist hier sofort öffentlich (siehe [Commit](#commit)).
6. **Keine persönlichen Angaben** in Dateien, Beispielen, Commits oder Protokollen: keine echten Namen, Mailadressen, Benutzerordner. Auch keine Filme, Tondateien oder Berichte.
7. **Keinen Kopierschutz umgehen.** Verschlüsselte DVDs werden erkannt und abgelehnt.
8. **Neue Abhängigkeiten vermeiden.** Erlaubt sind Standardbibliothek, numpy, Pillow, ffmpeg und die vorhandene Spracherkennung. Kein scipy, kein Web-Framework, kein Build-Schritt für den Browser.

## Befehle

```bash
./DubSplice_starten.command --nur-einrichten      # .venv anlegen
.venv/bin/python tests                          # alle Tests, Dateien laufen gleichzeitig
.venv/bin/python tests sync doctor              # nur einzelne Gruppen
.venv/bin/python tools/tempo.py                # Messstand: wie schnell?
.venv/bin/python tools/genauigkeit.py           # Messstand: wie genau wird zugeordnet?
.venv/bin/python -m dubsplice --help              # Kommandozeile
.venv/bin/python -m dubsplice --doctor film.mkv   # fertigen Film prüfen
./DubSplice_App_bauen.command </dev/null          # dist/DubSplice.app bauen
node --check dubsplice/web/app.js                 # Syntax der Browser-Oberfläche
```

Eigene Browser-Sitzung zum Ausprobieren, getrennt von echten Einstellungen und Aufträgen:

```bash
APPDATA=/tmp/probe .venv/bin/python -c "from dubsplice import webapp; webapp.main(['--no-open'])"
```

## Aufbau

Alle Oberflächen rufen dieselbe Funktion auf: `pipeline.run_job(Job, log, progress, ask=…, review=…)`.

```
webapp.py + web/ ─┬─> pipeline.run_job ─> MKV, Bericht, Projektdatei
cli.py ───────────┘
```

`launcher.py` öffnet die Browser-Oberfläche, `cli.py` bedient Skripte. Ein Programmfenster gibt es nicht mehr, tkinter wird nirgends gebraucht.

**Ablauf eines Auftrags** in `pipeline._run_job`: Dateien prüfen und Sprache hören, Ton und Bild einlesen, grobe Zuordnung (`_analyze`), Feinabgleich (`_fine`), Nachführung und Gegenproben (`_follow_*`, `_confirm_by_sound`, `_ask_neighbours`), Schnittliste (`_segments_sec`), Prüfpunkte (`checks.py`), Übergänge in Sprechpausen, Kontrolle durch den Benutzer, Schreiben (`_assemble`), Zusammenfügen (`output.py`), Schlusskontrolle (`_verify_output`), Diagnose und Bericht.

`pipeline.py` ruft die Schritte nur auf. Sie stehen in eigenen Dateien und hängen in eine Richtung voneinander ab, Kreise sind nicht erlaubt:

| Schritt | Datei |
|---|---|
| Einstellungen, Namen, Fortschritt | `jobs.py` (hängt von nichts ab) |
| Grob und fein zuordnen | `align.py`, danach `refine.py` für Sprünge, wandernden Ton und Zweifelsfälle |
| Schnittliste, Übergänge, Kontrolle | `cutlist.py` |
| Neue Spur schreiben | `assemble.py` |
| Hörproben für die Kontrolle | `listening.py` |
| Schlusskontrolle | `verify.py` |
| Projektdatei | `project.py` |

| Bereich | Dateien |
|---|---|
| Zuordnen | `analysis.py` (Ton), `video.py` (Bild), `track.py` (wandernder Ton), `losses.py` (fehlender Ton), `anchor.py` (von Hand), `meaning.py` (Bedeutung) |
| Prüfen | `checks.py` (Prüfpunkte), `control.py` (Dialoge, Lücken), `avsync.py` (Quelle gegen ihr eigenes Bild), `diagnose.py` (Ursache und Empfehlung), `doctor.py` (fertige Filme), `quality.py` (Tonspuren bewerten), `scenes.py` (Klang je Stelle), `picture.py` (Bildstörungen), `dubs.py` (Synchronfassungen), `transitions.py` (Übergangsnoten), `spectrum.py` (Spektrogramm), `transcript.py` (Mitschrift), `dna.py` (Ton wiederfinden), `filecheck.py` (Zeitstempel), `markers.py` (Befunde für andere Programme), `trackrules.py` (Regeln für Spuren), `subcheck.py` (Untertitel), `issues.py` (Stand und Notiz je Befund), `golden.py` (fertige Filme nachrechnen), `archive.py` (Ordner prüfen), `manifest.py` (Herkunft), `handoff.py` (Paket zum Weitergeben), `repair.py` (fertigen Film reparieren), `pitch.py` (Tonhöhe), `azimuth.py` (Tonkopf), `texts.py` (Schrift im Bild), `cutreport.py` (Schnittbericht), `parts.py` und `bluray.py` (Quellen), `takes.py` (Sätze einzeln setzen bei anderen Aufnahmen), `titles.py` (Namenssuche ohne Fenster), `edits.py` (Schnittliste von Hand ändern, „Keine Schnitte“) |
| Ton | `loudness.py`, `match.py` (Klangfarbe), `dynamics.py` (leise Dialoge, Limiter), `air.py` (Höhen vom Original), `restore.py` (auffrischen, Übersteuerung), `speech.py` (Spracherkennung) |
| Lange Fassung | `longcut.py` (lange und kurze Fassung, Bild ausbessern, kodiert neu), `gapsubs.py` (Untertitel für Stellen im Original), `surround.py` (5.1 aus Original und Stereo), `shelf.py` (Verlauf pflegen), `refill.py` (einzelne Stellen eines fertigen Films neu schreiben, neue Referenz), `signs.py` (übersetzte Schilder ablesen), `flutter.py` (Leiern glätten), `english.py` (Bericht auf Englisch), `packets.py` (Datei von innen), `ocr.py` (Bild-Untertitel lesen), `warp.py` (schwankendes Tempo vor dem Anpassen begradigen) |
| Sammlung | `advice.py` (Bestand und Verlauf auswerten), `stock.py` (Filmbestand in SQLite, Paare vorschlagen, Fassungen vergleichen, Nachtlauf), `tidyname.py` (Originaldateien umbenennen), `imdb.py` (Titel aus selbst geladenen Listen), `archive.py` (Ordner prüfen), `library.py` (Paare zweier Ordner), `dna.py` (dieselbe Synchronfassung) |
| Neue Version | `update.py` (suchen, laden, austauschen), `web/news.json` (Was ist neu, deutsch und englisch), `version.json` → `builds` (neueste Fassung je System mit Prüfsumme, nach jedem Veröffentlichen eintragen), `tools/probe_update.py` |
| Prüfsatz | `golden.py` (Projekte nachrechnen), `proofset.py` (Auswahl, nachts, Meldung bei Verschlechterung) |
| Zugang für KI-Programme | `mcp.py` (MCP über Standard-Ein- und -Ausgabe, liest nur), `tips.py` (Vorschläge, die der Benutzer im Browser annimmt). Auf die Ausgabe darf nichts außer dem Protokoll. Ein neues Werkzeug braucht Schema, Test und die Zeile in API.md |
| Oberfläche auf Englisch | `web/lang.js` übersetzt beim Anzeigen, `web/en.json` enthält die Sätze (`{}` = veränderlicher Teil). Ein neuer Text der Oberfläche oder eine neue Meldung aus Python (Fehler, Ursache, Empfehlung, Schritt) braucht dort eine Zeile, sonst schlägt `tests/test_einstieg.py` an. Was fehlt, zeigt `tools/texte.py --offen` |
| Einrichten | `getff.py` (ffmpeg laden, feste Prüfsummen), `getgpu.py` (NVIDIA-Bibliotheken unter Windows), `selftest.py` (Selbsttest, Beispielfilm), `tools/windows_paket.py` (Ordner für Windows zusammenstellen), `tools/probe_app.py` (prüft die gebaute App samt ffmpeg-Knopf) |
| Ein- und Ausgabe | `ff.py` (ffmpeg), `dvd.py`, `output.py`, `techinfo.py`, `release.py`, `report.py`, `clip.py` (Testclip), `compare.py` |
| Oberflächen | `launcher.py`, `webapp.py`, `web/`, `cli.py`, `mac.py` |
| Weitere Fassungen | `versions.py` |
| Merken | `store.py` (Warteschlange, Verlauf, Profile, Medienserver), `cache.py` (Messungen) |
| Viele Filme | `season.py` (Serienfolgen), `library.py` (Filme zuordnen, überwachen, Zielordner, MP4, Prüfsumme, Medienserver) |
| Untertitel | `subsync.py` (Bild-Untertitel und Kapitel übertragen, SRT ausrichten), `translate.py` |

## So wird etwas Neues eingebaut

0. Gibt es das schon? In der [Ideenliste](movie-dub-feature-audit.md) nachsehen. Dort steht auch, was bewusst nicht gebaut wird und warum.

1. Verhalten zuerst an echten oder künstlichen Daten messen, dann bauen.
2. Neue Einstellung: Feld in `pipeline.Job` mit Vorgabe, dann `cli.py`, `webapp.py` (`SWITCHES` oder `CHOICES`), `web/index.html`, `web/app.js` (`BOXES` oder `SELECTS`) und `store.PROFILE`.
3. Neuer Hinweis an den Benutzer: `warns.append(…)` **und** ein Eintrag in `diagnose.findings` mit Ursache und Empfehlung. Was dort niemand einordnet, erscheint im Wortlaut.
4. Test schreiben. Er muss ohne die Änderung durchfallen, sonst prüft er nichts.
5. Oberfläche ansehen: hell, dunkel, 390 Pixel breit.
6. `README.md`, `LIESMICH.txt`, `movie-dub-feature-audit.md` und bei Grundsätzlichem `decision.md` nachführen.
7. Die Tests laufen nach jedem Hochladen auch bei GitHub unter Windows, Linux und Mac (`.github/workflows/tests.yml`). Schlägt dort etwas fehl, zuerst das beheben.
8. **Alle** Tests laufen lassen, nach der *letzten* Änderung. Dann App bauen.

## Stolperfallen

- **`ff.PCMStream.read`** hält nur einen Ringpuffer. Wer mehr als dessen Länge auf einmal liest, bekommt Nullen.
- **Zeitversatz durch Filter:** `afftdn` und Kodierer verschieben den Ton. Nach jedem neuen Filter den Versatz auf den Tonwert genau prüfen.
- **Tempofaktor:** `analysis.tempo_filters` rechnet über Zähler und Nenner als Abtastraten um. Ein genauerer Bruch mit großem Nenner führt über Hunderte kHz und dauert ein Vielfaches.
- **Künstliche Filme sind zu brav:** Nach größeren Änderungen immer einen echten Film ganz durchrechnen und die Zeit mit vorher vergleichen.
- **AC3 und MKV:** Der Kodierer-Vorlauf (256 Werte) steht im Container und geht beim Kopieren des Rohstroms verloren (`output._skipped`).
- **Bild-Untertitel als eigene Datei:** ffmpeg zieht beim Einlesen die Zeit des ersten Pakets ab. `output._mux` gleicht das aus.
- **Musik wiederholt sich.** Ein einzelner guter Treffer kann Zufall sein. Es braucht immer eine zweite, unabhängige Bestätigung.
- **Gegenphasige Kanäle** löschen sich beim Mischen auf Mono aus. Pegel je Kanal messen.
- **Browser:** Bei Auswahlfeldern kommt `input` vor `change`. Der Formular-Handler zeichnet bei `input` neu.
- **Gemerkte Warteschlange:** Abgebrochene Testläufe hinterlassen Aufträge. Immer ein eigenes `APPDATA` verwenden.
- **macOS:** `bash` ist Version 3.2. Zeilenenden nicht ändern, die `.bat`-Dateien brauchen CRLF.
- **Pause:** `ff.CANCEL.is_set()` wartet, solange pausiert ist. Wer eine Schleife ohne diese Abfrage schreibt, lässt sich weder abbrechen noch anhalten.
- **Abbruch:** Lange Schleifen fragen `ff.CANCEL` ab und werfen `ff.Cancelled`.
- **Protokolle** laufen durch `ff.anon`, bevor sie gespeichert oder angezeigt werden.

## Commit

Einmalig je Arbeitskopie:

```bash
git config core.hooksPath tools/hooks
```

- `pre-commit` erneuert `movie-dub-feature-audit.html` (nie von Hand ändern) und lässt `tools/pruefen.py` laufen. Die Sperre stoppt Filme, Protokolle, persönliche Angaben, Zugangsdaten und Dateien über 3 MB.
- `pre-push` prüft alles noch einmal. `post-commit` lädt den Branch hoch, wenn `dubsplice.autopush` gesetzt ist.
- Die Sperre nie mit `--no-verify` umgehen. Meldet sie etwas zu Unrecht, wird das Muster genauer gemacht.
- Nachricht: eine Zeile, was sich für den Benutzer ändert, darunter Stichpunkte. Keine Mitautor-Zeilen und keine Werbung für Werkzeuge.
- `upstream` ist das Original und nur zum Abholen da. Dorthin wird nichts hochgeladen.
