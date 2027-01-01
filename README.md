<h1><picture><source media="(prefers-color-scheme: dark)" srcset="dubsplice/res/logo_dunkel.svg"><img src="dubsplice/res/logo_hell.svg" width="340" alt="DubSplice"></picture></h1>

**Setzt die Tonspur einer Filmfassung passend auf das Bild einer anderen.**

Du hast einen Film in guter Bildqualität, aber nur mit englischem Ton. Die deutsche Tonspur steckt in einer alten DVD, VHS- oder TV-Aufnahme mit anderem Schnitt. Einfach darüberlegen geht nicht: Nach der ersten fehlenden Szene ist alles asynchron.

DubSplice findet die Unterschiede selbst, schneidet die Tonspur zurecht, füllt echte Lücken mit dem Originalton und schreibt eine fertige MKV. Das geht mit Filmen, Serien, Anime und Dokus und in jeder Sprachrichtung. Gerechnet wird nur auf deinem Rechner.

**[Windows](#windows)** · **[Mac](#mac)** · **[Server und NAS](#server-und-nas)** · [Der erste Film](#der-erste-film) · [Alle Funktionen](FUNKTIONEN.md) · [Website](https://mrhexan.github.io/DubSplice/)

<picture><source media="(prefers-color-scheme: dark)" srcset="website/editor_dunkel.jpg"><img src="website/editor.jpg" width="820" alt="Der Editor von DubSplice: links das Bild, daneben das gewählte Stück mit einer offenen Frage und die Regler, darunter die Zeitleiste mit Synchronton in Blau und eingesetztem Originalton in Rot"></picture>

<sub>Bild: „Sintel“, © [Blender Foundation](https://studio.blender.org/films/), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/deed.de). Die alte Fassung mit der fehlenden Szene ist nachgestellt.</sub>

**English:** DubSplice puts the dubbed audio track of one version onto another cut of the same film. The whole browser interface is available in English: choose **EN** at the top right.

Begonnen hat DubSplice im Dezember 2026 auf der Grundlage von [DubSync 2.1 Beta von xXMoMoHXx](https://github.com/xXMoMoHXx/DubSync), der Großteil des Codes ist seither neu. Einstellungen und Projekte aus DubSync gelten weiter.

## Was DubSplice kann

| Du willst … | DubSplice … |
|---|---|
| **eine andere Schnittfassung synchronisieren** | findet fehlende, zusätzliche und umgestellte Szenen an Ton und Bild und gleicht PAL-Tempo aus |
| **eine alte Aufnahme retten** | füllt Aussetzer, mindert Rauschen, Brummen und Knackser, hellt dumpfe Bänder auf und glättet leiernden Ton. Vorher hörst du die Varianten im Vergleich |
| **selbst entscheiden** | öffnet den Editor mit Bild und allen Spuren. Nummerierte Fähnchen zeigen, wo etwas auffällt, eine Taste springt hin, eine Antwort genügt |
| **klein anfangen** | zeigt in der Ansicht „Einfach“ nur Film wählen, Ergebnis, Nacharbeit und Export, „Profi“ zeigt alles |
| **wissen, ob es gut geworden ist** | benotet jeden fertigen Film, auch aus anderen Programmen, spielt Problemstellen ab und behebt Versatz |
| **mehr aus zwei Fassungen machen** | setzt Szenen der langen Fassung ein, schneidet das bessere Bild nach der Synchronfassung oder baut 5.1 aus Stereo |
| **DVDs auslesen** | zeigt alle Titel vieler DVDs mit Bild und Laufzeit und macht aus den gewählten MKV-Dateien, ohne Kopierschutz |
| **eine ganze Serie anpassen** | liest alle Folgen einer Staffel von DVD aus und erkennt am Ton, welche Folge es ist |
| **viele Filme bearbeiten** | erkennt in deiner Sammlung, welche Dateien zusammengehören, und rechnet über Nacht |
| **im Schnittprogramm weiterarbeiten** | findet die Schnitte und legt auf Wunsch gleich ein Projekt für DaVinci Resolve, Premiere Pro, Shotcut, Nuendo, Cubase, Reaper oder Samplitude an, ohne Editor und ohne fertigen Film |
| **eine einzelne Datei verbessern** | schneidet mit Zeitleiste und Tonkurve, frischt den Ton auf, ordnet Spuren und Untertitel, wandelt Formate um, für eine Datei oder ganze Ordner |
| **Ordnung bei den Namen** | erkennt den Film auch hinter Kürzeln oder an Vor- und Abspann und benennt sauber |

Es liest Filmdateien, DVD-Ordner und -Abbilder, Blu-ray-Ordner und mehrteilige Aufnahmen. Die Originaldateien ändert DubSplice nur, wenn du es ausdrücklich verlangst, etwa beim Umbenennen.

**[Alle Funktionen im Einzelnen](FUNKTIONEN.md)** · [Ideenliste: was geht, was fehlt](https://mrhexan.github.io/DubSplice/movie-dub-feature-audit.html)

## Installation

Die fertigen Fassungen sind Vorabversionen und nicht signiert, deshalb fragt das System beim ersten Start nach. Neue Fassungen findet DubSplice später über „Nach neuer Version suchen“ in den Einstellungen.

### Windows

**[Für Windows 10 und 11 herunterladen](https://github.com/Mrhexan/DubSplice/releases/tag/v3.8.18-20270101-windows-1)** (`x64` für normale PCs, `arm64` für Windows auf ARM, zum Beispiel mit Snapdragon).

Oder mit [Scoop](https://scoop.sh): `scoop bucket add dubsplice https://github.com/Mrhexan/DubSplice`, dann `scoop install dubsplice`.

1. ZIP ganz entpacken und `DubSplice.bat` starten. Python liegt bei.
2. Fragt Windows nach dem unbekannten Herausgeber: „Weitere Informationen“, dann „Trotzdem ausführen“.
3. ffmpeg lädt DubSplice auf Knopfdruck.

Meldet sich dein Virenschutz, lass die Meldung bitte nicht zu und [schreib uns](https://github.com/Mrhexan/DubSplice/issues). Eine alte Fassung mit `DubSplice.exe` bitte löschen: Der Defender meldete sie als verdächtig, wahrscheinlich ein Fehlalarm.

<details><summary>Aus dem Quelltext</summary>

[ZIP herunterladen](https://github.com/Mrhexan/DubSplice/archive/refs/heads/macos.zip), entpacken und `DubSplice_starten.bat` starten. Es richtet Python, Spracherkennung und ffmpeg selbst ein.

</details>

### Mac

**[Für Apple-Prozessoren herunterladen](https://github.com/Mrhexan/DubSplice/releases/tag/v3.8.18-20270101-mac-1)** (Version 3.8.18, ab macOS 14).

Oder mit [Homebrew](https://brew.sh): `brew tap mrhexan/dubsplice https://github.com/Mrhexan/DubSplice`, dann `brew install --cask dubsplice`.

1. ZIP entpacken und DubSplice in „Programme“ ziehen.
2. Beim ersten Mal mit der rechten Maustaste anklicken und „Öffnen“ wählen. Blockiert macOS trotzdem: *Systemeinstellungen → Datenschutz & Sicherheit → „Dennoch öffnen“*.
3. ffmpeg lädt DubSplice auf Knopfdruck.

Für Intel gibt es eine [ältere Fassung](https://github.com/Mrhexan/DubSplice/releases/tag/v3.0-beta-20261226), sie braucht ffmpeg installiert (`brew install ffmpeg`).

<details><summary>Aus dem Quelltext, immer der neueste Stand</summary>

Nötig sind Python 3.11 bis 3.13 und ffmpeg. Mit [Homebrew](https://brew.sh) bietet die Startdatei an, beides zu installieren.

1. [ZIP herunterladen](https://github.com/Mrhexan/DubSplice/archive/refs/heads/macos.zip) und entpacken, oder `git clone https://github.com/Mrhexan/DubSplice.git`
2. `DubSplice_starten.command` doppelklicken. Beim ersten Mal wird alles eingerichtet, danach öffnet sich DubSplice im Browser.
3. Wer mag, baut mit `DubSplice_App_bauen.command` eine eigenständige `dist/DubSplice.app`.

</details>

### Server und NAS

Ohne Bildschirm, mit Docker. In `docker-compose.yml` den Namen deines Servers und den Filmordner eintragen, dann:

```bash
docker compose up -d
docker compose logs
```

Im Protokoll steht die Adresse mit dem Schlüssel. Die Verbindung ist nicht verschlüsselt, also nur im eigenen Netz verwenden. Ein fertiges Abbild gibt es noch nicht, Docker baut es beim ersten Mal selbst.

## Der erste Film

Beim ersten Start führt DubSplice in fünf kurzen Schritten durch die Einrichtung. Ein künstlicher Beispielfilm von einer Minute zeigt dir danach alles in etwa zwei Minuten.

1. **Film wählen:** die Datei mit dem guten Bild. Sie bestimmt Bild und Länge.
2. **Tonquelle wählen:** die Datei mit dem gewünschten Ton, zum Beispiel Deutsch.
3. **Wie fertigstellen?** „Fertiger Film“ schreibt eine MKV. „Für mein Schnittprogramm“ legt stattdessen ein Projekt an.
4. **Erst testen**, wenn du magst: eine Stelle wie `12:30` angeben. Nach etwa einer halben Minute siehst und hörst du 30 Sekunden mit dem neuen Ton.
5. **Film erstellen:** Ein ganzer Film dauert meist 3 bis 6 Minuten (gemessen auf einem Apple M4 Pro).
6. **Offene Stellen durchgehen:** Der Editor zeigt, was unsicher ist. `N` springt zur nächsten Stelle, dann anhören, eine Lösung wählen oder „Passt so“. Klingt etwas versetzt, dort `H` drücken: DubSplice misst neu und macht Vorschläge. `B` zeigt beide Fassungen nebeneinander. Oben rechts schreibt „Film erstellen“ den Film.
7. **Ergebnis ansehen:** Eine Note sagt, wie gut alles liegt, und nennt die Stellen zum Nachhören.

Du kommst nicht weiter? Die **Hilfe** oben rechts (Taste `?`) beantwortet „Wie mache ich …?“ und führt an die richtige Stelle. Ausführlich steht alles in der [LIESMICH.txt](LIESMICH.txt).

## Kommandozeile

Für Automatisierung gibt es fast alles auch ohne Browser:

```bash
# Film anpassen (--not-tv: die anzupassende Fassung ist keine TV-Aufnahme)
.venv/bin/python -m dubsplice --en film.mkv --de alt.avi --out Zielordner --not-tv

# erst 30 Sekunden zur Probe
.venv/bin/python -m dubsplice --en film.mkv --de alt.avi --out Zielordner --clip 12:30

# Ist das derselbe Film? Welche Tonspur ist die beste? Wie gut ist der fertige Film?
.venv/bin/python -m dubsplice --check-pair film.mkv alt.avi
.venv/bin/python -m dubsplice --rate alt.avi andere.mkv
.venv/bin/python -m dubsplice --doctor fertig.mkv
```

Alle Schalter zeigt `--help`, geordnet stehen sie bei den [Funktionen](FUNKTIONEN.md). Nur im Browser gibt es die Kontrolle vor dem Schreiben und das Überwachen von Ordnern. Für eigene Skripte: [API.md](API.md). KI-Programme können DubSplice über [MCP](FUNKTIONEN.md#ki-programme-befragen-lassen-mcp) befragen.

## Grenzen

- Kopiergeschützte DVDs und Blu-rays kann DubSplice nicht lesen, auch nicht als ISO
- In langen Dialogen ohne Musik und Geräusche haben zwei Sprachfassungen kaum etwas gemeinsam. Dort kann der Ton um Zehntelsekunden danebenliegen, vor allem ohne brauchbares Bild
- Fehlt in der Aufnahme Ton, lässt er sich nicht zurückholen. Ein Wort kann abgeschnitten sein
- Fehlende Sätze werden ab etwa einer Sekunde Länge gemeldet, einzelne kurze Wörter und Ausrufe nicht
- Der Dub Doctor braucht den Originalton in derselben Datei. Eine Note ersetzt das Anhören nicht
- Umgestellte Szenen unter etwa 10 Sekunden werden eventuell nicht erkannt
- Bei ganz anderem Bildausschnitt (4:3 gegen 16:9) hilft das Bild weniger, dann zählt vor allem der Ton
- Höhen, die auf einem Band fehlen, holt kein Filter zurück. In Dialogen bleibt so eine Aufnahme dumpfer als das Original
- TrueHD, DTS-HD MA und Atmos werden gelesen, aber nicht in diesen Formaten neu geschrieben

## Fehler melden

Bitte [hier melden](https://github.com/Mrhexan/DubSplice/issues):

1. Am fehlgeschlagenen Auftrag oder unter „Einstellungen“, „Programm“ den **Fehlerbericht speichern**. Benutzername, Ordner und Filmnamen entfernt DubSplice dabei selbst.
2. Die ZIP anhängen und dazuschreiben, um welche Formate und welche Stelle im Film es geht.

Entwickelt und im Alltag benutzt wird DubSplice auf dem Mac. Unter Windows laufen alle automatischen Tests, und das fertige Paket wird auf x64 und ARM64 gestartet und geprüft. Im Alltag ist es dort noch wenig erprobt, Rückmeldungen helfen also besonders. Was geprüft ist und was nicht, steht unter [Qualität](QUALITAET.md).

## Entwicklung

```bash
.venv/bin/python tests          # alle Tests, einige Minuten
.venv/bin/python tests sync     # nur eine Gruppe
.venv/bin/python tools/tempo.py # wie schnell ist dieser Rechner?
.venv/bin/python tools/genauigkeit.py   # misst, wie genau zugeordnet wird
.venv/bin/python tools/logo.py  # erzeugt alle Symbole und Bilder des Logos
```

Was geprüft ist und was nicht, steht unter [Qualität](QUALITAET.md), was als Nächstes kommt, im [Fahrplan](ROADMAP.md). Willst du etwas beitragen, lies [Mithelfen](CONTRIBUTING.md).

Wie hier gearbeitet wird, steht in [agent.md](agent.md), warum etwas so gebaut ist, in [decision.md](decision.md).

Wer selbst Commits macht, schaltet am besten die Git-Hooks ein. Sie erneuern die Ideenliste und halten Filme, Protokolle und persönliche Angaben aus dem Repository heraus:

```bash
git config core.hooksPath tools/hooks
```

## Lizenz

[GNU General Public License v3](LICENSE). Du darfst DubSplice frei nutzen, weitergeben und verändern. Veränderte Fassungen müssen ebenfalls unter der GPL v3 und mit Quelltext weitergegeben werden.

- Grundlage: DubSync by MoMoH, von xXMoMoHXx, [github.com/xXMoMoHXx/DubSync](https://github.com/xXMoMoHXx/DubSync)
- DubSplice: weiterentwickelt von MrHexan, seit Dezember 2026. Alle Änderungen stehen in der [Commit-Liste](https://github.com/Mrhexan/DubSplice/commits/macos)
- Fremdsoftware (ffmpeg, Whisper, whisper.cpp und weitere): siehe [DRITTANBIETER.txt](DRITTANBIETER.txt)

Bitte nur mit Filmen, Serien und Tonspuren verwenden, die du rechtmäßig besitzt.
