# DubSync

<img src="dubsync/res/icon_256.png" width="96" align="right" alt="DubSync-Logo">

**Tonspuren automatisch an andere Schnittfassungen von Filmen und Serien anpassen.**

Du hast einen Film oder eine Serienfolge in einer längeren Fassung (z. B. Extended Cut, Director's Cut, Uncut) mit englischem Ton – die deutsche Tonspur stammt aber von der kürzeren Kino-, TV- oder DVD-Fassung? Einfach drüberlegen geht nicht: Nach der ersten fehlenden Szene ist alles asynchron.

DubSync findet die Unterschiede selbst, schneidet die Tonspur passend zurecht, füllt Lücken mit dem Originalton und gibt eine Spur aus, die exakt so lang ist wie die Referenz und durchgehend synchron läuft. Funktioniert mit Filmen, Serien, Anime und Dokus, in beliebiger Sprachrichtung.

> ⚠️ **Testversion (Beta).** Rückmeldungen sind sehr willkommen – siehe [Fehler melden](#fehler-melden).

## Download

👉 **[Neueste Version herunterladen](https://github.com/xXMoMoHXx/DubSync/releases)** (ZIP unter „Assets“)

## Neu in 2.1

- **Name suchen:** Neben dem Dateinamen sucht ein Knopf passende Namen bei TMDB (eigener, kostenloser Schlüssel), Wikipedia (Deutsch und Englisch) und TVmaze; fernsehserien.de öffnet sich zum Nachschauen im Browser. Folgen werden über den Titel gefunden, auch wenn die Nummerierung abweicht (S2003E02 / S01E02 / P01E02)
- **Kennzeichen-Knöpfe** (Quelle, Video, Ton, Sprache, Edition, Streaming-Dienst) fügen an der Schreibmarke im frei bearbeitbaren Namen ein, zweiter Klick entfernt – vorbelegt aus Video, Zielformat und Sprachen; MKV-Titel und IMDb-/TMDB-/TVDB-ID wählbar; „Für alle Folgen der Staffel“
- **Das Bild entscheidet über Schnitte:** Liegt der Ton einer Datei gegen ihr eigenes Bild versetzt (z. B. AVI-Aufnahmen), wird das gemessen und ausgeglichen – keine Schein-Schnitte und kein unnötiger Originalton mehr bei Fassungen, die nur gedehnt sind. Kleine Ton-Aussetzer werden mit der eigenen Spur überbrückt
- **Kontrollfenster:** Feinziehen mit Strg (1 ms je Bildpunkt), Notknopf „Ganze Spur nur gedehnt verwenden“
- **Dunkler Modus** und **Schriftgröße** (Strg + / − / 0)
- **Behoben:** Absturz „unhandled win32 exception“ beim Start der EXE; falsche rote Ampel bei stummem Vorspann

## Neu in 2.0

- **Kontrollfenster mit Player und Timeline:** Vor dem Schreiben den ganzen Film anschauen und anhören – mit eigenem Player (kein zusätzliches Programm nötig, Grafikkarte, auch 4K/HDR). Die Timeline zeigt farbig, wo welche Fassung verwendet wird, dazu Vorschaubilder, Wellenformen und beide kompletten Spuren. Mausrad = zoomen
- **Selbst bearbeiten:** Übergänge mit der Maus verschieben (rastet an leisen Stellen ein), Ton innerhalb eines Stücks verschieben, Quelle per Rechtsklick wählen, Stücke teilen, Rückgängig/Wiederholen – Änderungen landen auch in der Projektdatei
- **„Alle Übergänge anhören“:** Schnelldurchlauf durch jeden Übergang (N = nächster, M = markieren)
- **Gründliche Übergangsprüfung:** Läuft eine Szene in der anzupassenden Fassung weiter, bleibt sie erhalten – der Wechsel kommt auf den Bildschnitt statt mitten in einen Satz
- **Empfindlichkeit** (Normal / Tolerant): wie schnell die Referenz statt der anzupassenden Fassung genommen wird
- **Lautstärke:** robustere Messung, Pegelsprünge an Übergängen werden automatisch ausgeglichen; im Kontrollfenster pro Stück einstellbar
- **Schneller:** große Dateien werden nur einmal gelesen, Tempo-Erkennung und Suche laufen parallel
- **Einrichtung ohne Vorwissen:** Python muss nicht installiert sein – die Startdatei lädt es bei Bedarf selbst (nur in den DubSync-Ordner), fragt nach GPU-Unterstützung und baut auf Wunsch eine eigenständige `DubSync.exe`
- **ffmpeg** wird über GitHub geladen (deutlich schneller), mit Ersatzquellen
- **Infobereich:** Beim Schließen wahlweise in Taskleiste oder Infobereich verkleinern; Windows-Meldung, wenn alle Aufträge fertig sind
- **Neues Logo und Ladefenster**

## Funktionen

- **Fehlende, zusätzliche und umgestellte Szenen** werden erkannt – auch Werbeblöcke in TV-Aufnahmen
- **Bildabgleich** *(neu in 1.8)*: Haben beide Dateien ein Video, vergleicht DubSync auch das Bild – Schnitte werden so auch in langen Dialogszenen ohne Musik gefunden und auf den Kameraschnitt gelegt. Andere Auflösung, schwarze Balken und Senderlogos stören nicht
- **NTSC und PAL** *(neu in 1.8)*: 3:2-Pulldown, Halbbilder und variable Bildraten werden berücksichtigt – eine PAL-Fassung lässt sich an eine NTSC-Quelle anpassen und umgekehrt
- **Versatz wird am Bild nachgeführt:** Fehlen in einer alten Kopie an Klebestellen einzelne Bilder samt Ton, gleicht DubSync das aus – auch wenn der Ton beider Fassungen zu verschieden zum Messen ist
- **Auf Bruchteile einer Millisekunde synchron**, PAL-Fassungen (4 % schneller) werden ausgeglichen
- **Empfangsfehler** in TV-Aufnahmen (fehlende Millisekunden, Aussetzer, Knackser): übernehmen, ersetzen oder glätten – DubSync fragt beim Start, ob es eine TV-Aufnahme ist *(neu in 1.9)*
- **Nie einfach Stille:** Fehlt etwas, wird erst nachgesucht, dann Referenz-Ton eingesetzt – Stille nur, wo die Referenz selbst still ist *(neu in 1.9)*
- **Prüfrunde** *(neu in 1.9)*: Vor dem Schreiben wird alles mit Ton und Bild gegengeprüft – fehlendes Studio-Logo, stummer Abspann, scheinbar fehlende Szenen an anderer Stelle, falsche weite Zuordnungen, doppelt verwendete Stücke und Pegelsprünge werden erkannt und als Prüfpunkte vorgelegt
- **Ampel** (grün/gelb/rot) und **Kontrolle der fertigen Datei** (Spuren, Länge, überall Ton, Synchronität, lückenlose Zeitstempel – werden bei Bedarf automatisch korrigiert) *(neu in 1.9)*
- **Spuren richtig verzahnt:** Die Kontrolle prüft, ob jede Tonspur in der Datei beim passenden Bild liegt, und repariert das automatisch; über *Datei → Fertige Datei prüfen und reparieren* auch für ältere Dateien *(neu in 1.9.2)*
- **Übergänge in Sprechpausen** dank Spracherkennung (Whisper) – kein Umschalten mitten im Wort
- **Lautstärke** der eingefügten Stellen wird angeglichen (EBU R128); auf Wunsch wird die ganze neue Spur lauter – fest um einige dB, so laut wie der Originalton, auf −23 LUFS oder so weit, wie es ohne Übersteuern geht. Der Bericht nennt die Lautheit beider Spuren in LUFS
- **Aufnahmen mit laufend fehlendem Ton** (typisch für VHS-Digitalisierungen): Verliert die Datei immer wieder ein paar Zehntelsekunden Ton, wird jede Stelle gefunden und ausgeglichen. AVI-Dateien verraten die Stellen meist selbst (leere Ton-Blöcke), sonst wird der Verlauf am Ton gemessen
- **Ohne Qualitätsverlust, wenn nichts zu schneiden ist:** Passt die Spur mit einem einzigen Versatz und bleibt das Format gleich (AC3, E-AC3, DTS), wird sie unverändert übernommen statt neu kodiert
- **Testclip:** 30 Sekunden zur Probe, bevor der ganze Film gerechnet wird, in etwa einer halben Minute und mit genau den gewählten Einstellungen
- **Der Ton hat das letzte Wort:** Liegt ein kurzes Stück anders als seine Nachbarn, prüft DubSync am Ton nach, ob das stimmt, und berichtigt es sonst
- **Profile:** Einstellungen unter einem Namen speichern und wieder anwenden, gemeinsam für App, Browser und Kommandozeile
- **DVD-Ordner** (`VIDEO_TS`) als Quelle: Der Hauptfilm wird samt Tonspuren und Kapiteln verlustfrei in eine MKV neben dem Ordner ausgelesen. Untertitel kommen mit den richtigen Farben mit, und bei mehreren Titeln (Serien, Doppelprogramme) ist wählbar, welcher. Nur ungeschützte DVDs
- **Dialog-Kontrolle:** Zum Schluss wird Stelle für Stelle verglichen, wann im Original und in der neuen Spur gesprochen wird. Dialoge, die ab etwa einer halben Sekunde daneben liegen, stehen mit Zeit und Hörprobe im Bericht
- **Eingefügte Stellen** werden noch einmal gezielt nachgesucht; zu jeder steht im Bericht, warum dort Referenz-Ton nötig war
- **Name nach Release-Regeln:** Bildet den Dateinamen nach den „DL / Multi Audio Release Rules“ (z. B. `Movie.Title.2026.1080p.BluRay.x264.DL.GERMAN.AI-ADAPT-GROUP`) und schreibt eine NFO und die Spurdaten als JSON. Der Aufbau ist frei änderbar, Unbekanntes wird nie erfunden
- **Technischer Vergleich** beider Quellen (Auflösung, Bildrate, HDR, Bitraten, Ton, Untertitel) mit Hinweisen, was das bedeutet, etwa wenn die anzupassende Fassung das bessere Bild hat. Steht auch im Bericht
- **Schnelltest „Ist das derselbe Film?“:** in etwa 20 Sekunden, vor der langen Analyse; beim Start prüft DubSync das auch selbst
- **Ganze Spur verschieben** um einen festen Wert in Millisekunden
- **Von Hand zuordnen:** Liegt ein Satz in einer stark umgeschnittenen Szene falsch, schlägt DubSync passende Stellen vor (nach Bild und Sprechrhythmus) und zeigt sie als kurze Filmvorschau mit dem neuen Ton (im Browser)
- **Spuren auswählen:** Originalton und Untertitel einzeln übernehmen, ordnen, umbenennen und kennzeichnen (Standard, Forced, Kommentar, Hörgeschädigte)
- **Beschädigte oder unvollständige Quellen** werden beim Einlesen gemeldet
- **Zweite anzupassende Fassung:** füllt Szenen, die in der ersten fehlen, mit passender Lautstärke
- **Alten Ton auffrischen:** mindert Rauschen, Brummen und Knackser in zwei Stufen, mit Hörprobe vorher/nachher und ohne den Ton zu verschieben
- **Zwei fertige Fassungen vergleichen:** zeigt, wo sie sich unterscheiden und welche dort besser ist (*Datei → Zwei fertige Fassungen vergleichen*)
- **Prüf-Fenster:** Prüfpunkte entscheiden, jeden Übergang anhören und verschieben – mit Standbildern beider Fassungen nebeneinander
- **Alle gängigen Formate** lesen (MKV, MP4, AVI, M2TS, TS …; AC3, E-AC3, DTS, DTS-HD, TrueHD, AAC, MP3, FLAC …)
- **Ausgabe** als FLAC, AC3, E-AC3, DTS, AAC, Opus, MP3 oder WAV – in Stereo, 5.1 oder 7.1 – oder als fertige **MKV**
- **Forced-Untertitel** für die eingefügten Stellen: aus vorhandenen Untertiteln oder automatisch erkannt und übersetzt (offline oder mit DeepL)
- **Untertitel der kurzen Fassung** auf die lange Fassung übertragen
- **Ganze Staffeln** automatisch zuordnen (S01E02, 1x02, „Folge 2“) und nacheinander abarbeiten
- **Warteschlange und Verlauf** bleiben nach dem Beenden erhalten: Unfertige Aufträge lassen sich beim nächsten Start fortsetzen, fertige Filme mit Schnittbild, Bericht und „Neu schreiben“ wiederfinden
- **Projekte:** Analyse speichern und für andere Ausgabeformate wiederverwenden
- **Grafikkarte:** NVIDIA (CUDA) oder AMD/Intel (Vulkan) für die Spracherkennung
- **Selbsttest** und **Fehlerbericht** per Klick (ohne persönliche Daten)
- **Update-Hinweis** mit Liste, was neu ist

## So funktioniert es

Musik und Geräusche sind in beiden Sprachfassungen fast immer identisch – nur die Stimmen unterscheiden sich. DubSync vergleicht die Spuren daran abschnittsweise, erkennt, wo Szenen fehlen, hinzukommen oder umgestellt sind, misst den Versatz auf Bruchteile einer Millisekunde und setzt die Spur sample-genau neu zusammen. Haben beide Dateien ein Video, kommen kleine Bild-Fingerabdrücke dazu: Sie helfen dort, wo der Ton allein nicht eindeutig ist (Dialoge ohne Musik), legen Schnitte auf den Kameraschnitt und prüfen zum Schluss jeden Abschnitt gegen. Eine Spracherkennung legt die Übergänge in Sprechpausen.

## Installation

Voraussetzung: **Windows 10/11 (64 Bit)**. Python muss nicht vorher installiert sein.

1. ZIP aus den [Releases](https://github.com/xXMoMoHXx/DubSync/releases) entpacken (z. B. nach `C:\Tools\`)
2. `DubSync_starten.bat` doppelklicken. Beim ersten Start wird automatisch eingerichtet:
   - Python 3.12, falls kein passendes vorhanden ist (nur in den DubSync-Ordner, mit Fortschrittsanzeige)
   - Spracherkennung und ffmpeg
   - auf Nachfrage: GPU-Unterstützung (nur NVIDIA) und eine eigenständige `DubSync.exe` – danach kann alles nicht mehr Benötigte gelöscht werden
3. Empfohlen: Menü **Hilfe → Selbsttest**

### Im Browser

`DubSync_Browser.command` (macOS) bzw. `DubSync_Browser.bat` (Windows, nach der Einrichtung) öffnet DubSync als Seite im Browser. Gerechnet wird auf dem eigenen Rechner, nichts wird hochgeladen, und aus dem Netzwerk ist die Seite nicht erreichbar.

Enthalten sind Dateiauswahl mit Suche in Unterordnern, die wichtigsten Einstellungen, Warteschlange, Fortschritt und die Kontrolle unsicherer Stellen mit Bild und Hörprobe, dort lassen sich auch die Schnitte verschieben. Timeline, Staffeln, „Name suchen“ und weitere Spuren gibt es nur in der Desktop-App.

### macOS

Voraussetzung: Python 3.11 bis 3.13 mit Tk (z. B. von [python.org](https://www.python.org/downloads/macos/)) und ffmpeg (`brew install ffmpeg`). Mit [Homebrew](https://brew.sh) bietet die Startdatei an, beides zu installieren.

1. `DubSync_starten.command` doppelklicken – richtet alles ein und startet DubSync. Blockiert macOS die Datei: Systemeinstellungen → Datenschutz & Sicherheit → „Dennoch öffnen“
2. Optional: `DubSync_App_bauen.command` baut eine eigenständige `dist/DubSync.app` (ffmpeg muss installiert bleiben)

Unterschiede zu Windows: Cmd statt Strg, Option statt Alt, Ctrl+Klick = Rechtsklick; Mitteilungen und Dock statt Infobereich; die Spracherkennung rechnet auf dem Prozessor.

Ausführliche Anleitung: [LIESMICH.txt](LIESMICH.txt)

## Fehler melden

1. Haken **Debug-Modus** setzen und den Auftrag wiederholen
2. Menü **Hilfe → Fehlerbericht erstellen** (Benutzername und persönliche Ordner werden automatisch entfernt)
3. Ein **[Issue eröffnen](https://github.com/xXMoMoHXx/DubSync/issues)** und die ZIP anhängen – mit Angabe der Formate und der Stelle im Film

Besonders gesucht: Tester mit **AMD-Radeon-Karte** (Vulkan-Spracherkennung).

## Bekannte Grenzen

- Ohne Video: bei langen Dialogen ohne Hintergrundgeräusche kann ein Übergang ungenauer werden (wird markiert) – mit Bildabgleich gelöst
- Fassungen mit völlig anderem Bildausschnitt (4:3 „Open Matte“ gegen 16:9) werden nur über den Ton verglichen
- Sehr kurze umgestellte Szenen (unter ca. 10 s) werden eventuell nicht erkannt
- TrueHD, DTS-HD MA und Atmos werden gelesen, aber nicht in diesen Formaten ausgegeben

## Tests

`python tests` führt alle automatischen Tests aus (etwa eine Minute, nur ffmpeg nötig), `python tests sync` nur eine Gruppe. Wie genau die Zuordnung arbeitet, misst `python tools/genauigkeit.py`.

## Lizenz

[GNU General Public License v3](LICENSE) – frei nutzen, weitergeben und verändern; veränderte Versionen müssen ebenfalls unter der GPL v3 mit Quelltext weitergegeben werden.

Verwendete Fremdsoftware (ffmpeg, Whisper, whisper.cpp …): siehe [DRITTANBIETER.txt](DRITTANBIETER.txt).

Bitte nur mit Filmen, Serien und Tonspuren verwenden, die du rechtmäßig besitzt.

---

**Ideenliste und Stand:** Was DubSync schon kann, was teilweise geht und was noch fehlt, steht in [movie-dub-feature-audit.md](movie-dub-feature-audit.md), als Seite mit Suche und Filter in [movie-dub-feature-audit.html](movie-dub-feature-audit.html) (herunterladen und im Browser öffnen).
