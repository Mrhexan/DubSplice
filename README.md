<h1><picture><source media="(prefers-color-scheme: dark)" srcset="dubsplice/res/logo_dunkel.svg"><img src="dubsplice/res/logo_hell.svg" width="340" alt="DubSplice"></picture></h1>

**Setzt die Tonspur einer Filmfassung passend auf das Bild einer anderen.**

Du hast einen Film in guter Bildqualität, aber nur mit englischem Ton. Die deutsche Tonspur steckt in einer alten DVD, VHS- oder TV-Aufnahme mit anderem Schnitt. Einfach darüberlegen geht nicht: Nach der ersten fehlenden Szene ist alles asynchron.

DubSplice findet die Unterschiede selbst, schneidet die Tonspur zurecht, füllt echte Lücken mit dem Originalton und schreibt eine fertige MKV. Das geht mit Filmen, Serien, Anime und Dokus und in jeder Sprachrichtung.

> **DubSplice ist ein eigenständiges Programm für Mac und Windows.** Begonnen hat es im Dezember 2026 auf der Grundlage von [DubSync 2.1 Beta von xXMoMoHXx](https://github.com/xXMoMoHXx/DubSync), der Großteil des Codes ist seither neu. Einstellungen und Projekte aus DubSync gelten weiter. Fertige Fassungen für beide Systeme stehen unter [Releases](https://github.com/Mrhexan/DubSplice/releases). Entwickelt und im Alltag benutzt wird es auf dem Mac. Unter Windows wird jede fertige Fassung auf x64 und ARM64 automatisch geprüft, ganze Filme wurden dort aber noch kaum gerechnet. Unter Linux laufen die [automatischen Tests](https://github.com/Mrhexan/DubSplice/actions/workflows/tests.yml), eine fertige Fassung gibt es dafür nicht.

**Inhalt:** [Was es kann](#was-dubsplice-kann) · [Installation](#installation) · [Der erste Film](#der-erste-film) · [Browser, Kommandozeile](#browser-oder-kommandozeile) · [Alle Funktionen](#alle-funktionen) · [Grenzen](#grenzen) · [Fehler melden](#fehler-melden) · [Entwicklung](#entwicklung) · [Lizenz](#lizenz)

<picture><source media="(prefers-color-scheme: dark)" srcset="website/karte_dunkel.jpg"><img src="website/karte.jpg" width="820" alt="Ein fertiger Film in DubSplice: Cover, Note 100, Zeitleiste mit einer gelb markierten Stelle und den Befunden darunter"></picture>

<sub>Bild: „Tears of Steel“, © [Blender Foundation](https://studio.blender.org/films/), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/deed.de). Die alte Fassung mit der fehlenden Szene ist nachgestellt. Eine kurze Aufnahme zeigt die [Website](https://mrhexan.github.io/DubSplice/).</sub>

## Was DubSplice kann

| Bereich | Das Wichtigste |
|---|---|
| **Verschiedene Schnitte** | Findet fehlende, zusätzliche und umgestellte Szenen, notfalls Einstellung für Einstellung. Widersprechen sich Bild und Ton, entscheidet der Ton. Wurde der Film für jede Sprache eigens gedreht, setzt DubSplice Satz für Satz nach der Bedeutung |
| **Alte Aufnahmen** | Gleicht laufend fehlenden Ton aus, mindert Rauschen, Brummen und Knackser und hellt dumpfe Kassetten auf. Mehrere Klangvarianten lassen sich gleich laut anhören, eine davon übernimmst du |
| **Quellen** | Filmdateien, DVD-Ordner und -Abbilder, Blu-ray-Ordner, mehrteilige Aufnahmen und beliebig viele weitere Fassungen für fehlende Szenen |
| **Kontrolle** | Testclip von 30 Sekunden, Zeitleiste zum Hineinzoomen, Sätze von Hand zuordnen. Die Diagnose nennt Ursache und Empfehlung statt einer Liste von Warnungen |
| **Dub Doctor** | Benotet jeden fertigen Film, auch aus anderen Programmen: Synchronität, Vollständigkeit, Klang, Übergänge und Lautstärke. Problemstellen spielt er direkt ab, **Beheben** richtet die Synchronspur neu aus |
| **Ausgabe** | MKV oder MP4, Bild unverändert, Ton ohne Neukodieren, wenn nichts zu schneiden ist. Spuren auswählen und benennen, Untertitel mitnehmen oder erstellen |
| **Namen** | Erkennt Kürzel im Dateinamen, schlägt den Film nach und benennt sauber, auf Wunsch auch Originaldateien und ganze Ordner |
| **Viele Filme** | Merkt sich Filme aus vielen Ordnern und Festplatten und schlägt vor, welche zwei zusammengehören. Rechnet auf Wunsch über Nacht, gibt Jellyfin, Emby und Plex Bescheid |
| **Bedienung** | Seite im Browser auf Deutsch oder Englisch, dazu eine Kommandozeile. Gerechnet wird nur auf dem eigenen Rechner |

**English:** DubSplice puts the dubbed audio track of one version onto another cut of the same film. The whole browser interface is available in English: choose **EN** at the top right.

Eine kurze Vorstellung zum Ausprobieren steht auf der **[Website](https://mrhexan.github.io/DubSplice/)**. Was es schon gibt, was teilweise geht und was noch fehlt, zeigt die **[Ideenliste mit Suche und Filter](https://mrhexan.github.io/DubSplice/movie-dub-feature-audit.html)**.

## Installation

Diese Seite beschreibt den neuesten Stand im Quelltext. Die fertigen Fassungen können ein paar Tage zurückliegen, der Knopf „Nach neuer Version suchen“ in den Einstellungen sagt, wenn es eine gibt.

### Mac

**Fertige App:** [Vorabversion herunterladen](https://github.com/Mrhexan/DubSplice/releases/tag/v3.0-beta-20261226-mac-2), für Apple-Prozessoren. ffmpeg lädt DubSplice auf Knopfdruck. Für Intel gibt es eine [ältere Fassung](https://github.com/Mrhexan/DubSplice/releases/tag/v3.0-beta-20261226), sie braucht ffmpeg installiert (`brew install ffmpeg`). Sie ist nicht von Apple beglaubigt: Beim ersten Start mit der rechten Maustaste anklicken und „Öffnen“ wählen.

**Oder aus dem Quelltext**, immer der neueste Stand. Nötig sind Python 3.11 bis 3.13 und ffmpeg. Mit [Homebrew](https://brew.sh) bietet die Startdatei an, beides zu installieren.

1. [ZIP herunterladen](https://github.com/Mrhexan/DubSplice/archive/refs/heads/macos.zip) und entpacken, oder:
   ```bash
   git clone https://github.com/Mrhexan/DubSplice.git
   ```
2. `DubSplice_starten.command` doppelklicken. Beim ersten Mal wird alles eingerichtet, danach öffnet sich DubSplice im Browser. Gerechnet wird nur auf dem eigenen Rechner.
3. Wer mag, baut mit `DubSplice_App_bauen.command` eine eigenständige `dist/DubSplice.app`. Sie öffnet ebenfalls den Browser. Fehlt ffmpeg, lädt sie es auf Knopfdruck.

Blockiert macOS die Datei: *Systemeinstellungen → Datenschutz & Sicherheit → „Dennoch öffnen“*.

### Windows

**Fertiges Programm:** [Vorabversion herunterladen](https://github.com/Mrhexan/DubSplice/releases/tag/v3.1-20261227-windows-1), `x64` für normale PCs, `arm64` für Windows auf ARM. ZIP ganz entpacken und `DubSplice.bat` starten. Python liegt bei, signiert von der Python Software Foundation, und ffmpeg lädt DubSplice auf Knopfdruck. Fragt Windows nach dem unbekannten Herausgeber: „Weitere Informationen“, dann „Trotzdem ausführen“.

Eine ältere Fassung mit `DubSplice.exe` bitte löschen: Der Windows Defender meldete sie als verdächtig, wahrscheinlich ein Fehlalarm. Diese Datei gibt es nicht mehr.

**Oder aus dem Quelltext:** `DubSplice_starten.bat` richtet Python, Spracherkennung und ffmpeg selbst ein und öffnet DubSplice im Browser.

### Server und NAS

Ohne Bildschirm, mit Docker. In `docker-compose.yml` den Namen deines Servers und den Filmordner eintragen, dann:

```bash
docker compose up -d
docker compose logs
```

Im Protokoll steht die Adresse mit dem Schlüssel. Die Verbindung ist nicht verschlüsselt, also nur im eigenen Netz verwenden. Einzelne Aufträge gehen auch ohne Oberfläche: `docker run --rm -v /filme:/filme dubsplice /filme/referenz.mkv /filme/deutsch.avi`. Ein fertiges Abbild gibt es noch nicht, Docker baut es beim ersten Mal selbst.

Unter Windows bestehen beide die automatischen Prüfungen, sind dort aber noch nicht im Alltag erprobt.

## Der erste Film

Beim ersten Start führt DubSplice in fünf kurzen Schritten durch die Einrichtung: Darstellung, fehlende Programmteile, Sprache und Ordner, Filmdaten, Beispiel. Geladen wird nur, was du auswählst. Später findest du sie unter „Einstellungen“. Die Hilfe oben rechts (Taste `?`) beantwortet „Wie mache ich …?“ und führt an die richtige Stelle, in der Kommandozeile mit `--setup`. Ein künstlicher Beispielfilm von einer Minute führt in etwa zwei Minuten durch alle Schritte und lässt sich danach wieder löschen.

1. **Referenz wählen:** der Film mit dem guten Bild. Er bestimmt Bild und Länge.
2. **Anzupassende Fassung wählen:** die Datei mit dem gewünschten Ton, zum Beispiel Deutsch.
3. **Testclip rechnen:** Eine Stelle wie `12:30` angeben. Nach etwa einer halben Minute gibt es 30 Sekunden mit Bild und neuem Ton. Er lässt sich gleich im Browser oder im eigenen Player ansehen, auf Deutsch und im Original. Klang und Lautstärke passen? Dann weiter.
4. **Tonspur anpassen:** Ein ganzer Film dauert meist 5 bis 10 Minuten (gemessen auf einem Apple M4 Pro).
5. **Ergebnis ansehen:** Eine Ampel sagt, wie sicher alles zugeordnet ist, und nennt die Stellen zum Nachhören.

Die Originaldateien werden nie verändert. Der **Selbsttest** unter „Einstellungen“ zeigt, ob alles richtig eingerichtet ist.

## Browser oder Kommandozeile

Der Browser ist die Oberfläche für alle, die Kommandozeile für Automatisierung. Beide kennen dieselben Einstellungen, ein Test wacht darüber.

| | Browser | Kommandozeile |
|---|---|---|
| Film anpassen, Testclip, Profile | ja | ja |
| Warteschlange, Pause, Schritte zum Mitverfolgen | ja | Ausgabe in Prozent |
| Unsichere Stellen vor dem Schreiben entscheiden, Zeitleiste, Sätze von Hand zuordnen | ja | nein |
| Tonspuren bewerten, Dub Doctor | ja, mit Abspielen | ja |
| Ganze Filmordner zuordnen | ja | nur anzeigen |
| Ordner überwachen | ja | nein |
| Von einem KI-Programm befragen lassen | nein | `--mcp` |
| Filmtitel suchen, Dateien umbenennen | ja, einzeln und ordnerweise | `--find-name`, `--tidy-name`, `--tidy-folder`, `--untidy-name` |
| Klangvarianten anhören und übernehmen | ja, bei jedem fertigen Film | `--sound-lab`, `--sound-take` |
| Einrichtung, fester Zielordner | beim ersten Start und unter „Einstellungen“ | `--setup`, auch ohne Fragen: `--setup --dub-lang de --out ORDNER` |
| Selbsttest, Fehlerbericht | unter „Einstellungen“ | `--selftest`, `--bug-report` |
| Neue Version | suchen und mit einem Klick einspielen | `--update` sucht nur |

Beispiele für die Kommandozeile:

```bash
# Film anpassen, Tonspuren „Deutsch“ und „Englisch“ nennen
.venv/bin/python -m dubsplice --en film.mkv --de alt.avi --out Zielordner --not-tv --track-names german

# erst 30 Sekunden zur Probe
.venv/bin/python -m dubsplice --en film.mkv --de alt.avi --out Zielordner --clip 12:30

# fertigen Film prüfen
.venv/bin/python -m dubsplice --doctor fertig.mkv

# Welche Tonspur ist die beste?
.venv/bin/python -m dubsplice --rate alt.avi andere.mkv

# Ist das derselbe Film?
.venv/bin/python -m dubsplice --check-pair film.mkv alt.avi
```

`--not-tv` heißt: Die anzupassende Fassung ist keine TV-Aufnahme. Alle Schalter zeigt `--help`.

### Mit einem KI-Programm fragen (MCP)

Programme, die das Model Context Protocol sprechen, können DubSplice befragen: „Welche fertigen Filme sind am schwächsten und warum?“, „Zu welchen Filmen fehlt mir deutscher Ton?“, „Was ist bei 0:18:20 los?“ Den Eintrag für die Einstellungen des KI-Programms gibt DubSplice aus:

```bash
.venv/bin/python DubSplice.pyw --mcp --config
```

- **Nur lesen:** Bestand, Verlauf, Befunde, einzelne Stellen und der Dub Doctor. Anpassen, löschen oder verschieben kann die KI nicht.
- **Vorschläge entscheidest du:** Die KI kann vorschlagen, an einer Stelle den Originalton zu nehmen oder eine Einstellung zu ändern. Der Vorschlag wartet unter „Aufträge“, „Fertig“, bis du ihn annimmst oder ablehnst. Der neue Film entsteht neben dem bisherigen.
- **Nur bekannte Filme:** Geprüft wird, was im Filmbestand oder im Verlauf steht.
- **Datenschutz:** DubSplice schickt selbst nichts ins Netz. Was das KI-Programm abfragt, etwa Filmtitel, Pfade, Befunde, deine Notizen, Mitschriften und auf Wunsch Standbilder, geht aber an dessen Anbieter, wenn das Modell nicht auf deinem Rechner läuft. Dein Benutzerordner erscheint nur als `~`.

## Alle Funktionen

<details><summary><strong>Zuordnen und synchronisieren</strong></summary>

- Erkennt fehlende, zusätzliche und umgestellte Szenen, auch Werbeblöcke. Läuft danach ein Stück Film noch einmal, wird es übersprungen
- Vergleicht Ton und Bild. Andere Auflösung, schwarze Balken und Senderlogos stören nicht
- Gleicht PAL-Fassungen (4 % schneller), NTSC mit 3:2-Pulldown und variable Bildraten aus. Gibt der Ton keine Antwort, wird das Tempo am Bild erkannt
- Lernt bei verschieden beschnittenen Fassungen, wie die Bilder zusammengehören, und findet so auch verschobene Szenen ohne gemeinsamen Ton
- Lässt sich von ruckelndem Bild nicht täuschen: Der Ton wird dann über mehrere Minuten gemeinsam ausgewertet
- Misst den Versatz auf Bruchteile einer Millisekunde und führt ihn über den ganzen Film nach
- Setzt verlorenen Ton an seinen Platz: AVI-Dateien verraten die Stellen meist selbst (leere Ton-Blöcke), sonst wird der Verlauf am Ton gemessen
- Prüft kurze Stücke, die anders liegen als ihre Nachbarn, am Ton nach, und setzt Schnittgrenzen dorthin, wo der Versatz am Ton wirklich wechselt
- Nennt, wenn beide Quellen verschieden synchron sind, und welche vermutlich neben ihrem eigenen Bild liegt
- Ordnet Sätze auf Wunsch nach ihrer Bedeutung zu: Beide Fassungen werden mitgeschrieben und ins Englische übersetzt, alles auf dem eigenen Rechner
- Verschiebt auf Wunsch die ganze Spur um einen festen Wert

</details>
<details><summary><strong>Lücken und Übergänge</strong></summary>

- Sucht fehlende Stellen erst gezielt nach, dann in einer zweiten Fassung, und nimmt erst zuletzt den Originalton
- Setzt nie einfach Stille ein, außer die Referenz ist dort selbst still
- Legt Übergänge in Sprechpausen (Spracherkennung mit Whisper) und meldet Schnitte, an denen ein Wort zerteilt bleibt
- Füllt kurze Aussetzer der Aufnahme
- Blendet länger über, wenn der Hintergrund am Schnitt springt
- Behandelt Empfangsfehler in TV-Aufnahmen: übernehmen, ersetzen oder glätten
- Erstellt Forced-Untertitel für eingefügte Stellen, auf Wunsch übersetzt (offline oder mit DeepL)
- Nimmt Untertitel der anzupassenden Fassung mit, als Text oder Bild (Blu-ray, DVD), und ihre Kapitel, falls die Referenz keine hat
- Richtet fremde SRT-Dateien am Sprechrhythmus aus, erkennt, welche zum Film passt, und prüft Zeichensatz, Sprache und Lücken. Gehören sie zu einem anderen Schnitt, richtet DubSplice sie abschnittsweise aus (Browser, `--sync-subs`)

</details>
<details><summary><strong>Ton und Ausgabe</strong></summary>

- Schreibt FLAC, AC3, E-AC3, DTS, AAC, Opus, MP3 oder WAV in Stereo, 5.1 oder 7.1, oder eine fertige MKV
- Übernimmt AC3, E-AC3 und DTS unverändert, wenn nichts geschnitten werden muss
- Gleicht eingefügte Stellen in Lautstärke und Klangfarbe an ihre Umgebung an, bei stark rauschenden Aufnahmen auch im Rauschen. Der übrige Ton bleibt unberührt. Sehr kurze Einsätze werden durch ruhigen Ton der eigenen Aufnahme ersetzt, statt ständig die Sprache zu wechseln
- Hebt auf Wunsch die ganze Spur an: so laut wie das Original, auf −23 LUFS oder so weit es ohne Übersteuern geht. Seltene Spitzen fängt ein Limiter ab
- Hebt auf Wunsch leise Dialoge an, für den Abend auch mit zurückgenommenen lauten Stellen
- Übernimmt bei AC3 die Lautstärke-Angabe des Originals, damit der Verstärker beide Spuren gleich behandelt
- Schreibt auf Wunsch Untertitel aus der Synchronspur mit
- Wählt, ordnet, benennt und kennzeichnet Tonspuren und Untertitel, sortiert Kanäle um (links und rechts, Kino-Reihenfolge)
- Schreibt auf Wunsch ein Manifest: Quellen, Einstellungen, Werkzeuge und zu jedem Stück der Spur, warum es dort liegt
- Überträgt Untertitel der anzupassenden Fassung auf die neue Länge
- Bildet Namen nach den „DL / Multi Audio Release Rules“ und schreibt NFO und Spurdaten

</details>
<details><summary><strong>Klang alter Aufnahmen</strong></summary>

- Erkennt, wenn eine Fassung dumpfer klingt als das Original, und schlägt das Aufhellen vor (`--clearer`)
- **Klang auswählen:** rechnet 20 Sekunden eines fertigen Films in mehreren Bearbeitungen, alle gleich laut. Beim Hören lässt sich umschalten, die gewählte wird übernommen, der Schnitt bleibt (`--sound-lab`, `--sound-take`)
- **Höhen vom Original leihen:** Ist auf dem Band oben nur noch Rauschen, kommen die Höhen von Musik und Geräuschen an Stellen ohne Sprache vom Original (`--air`)
- Rekonstruiert auf Wunsch übersteuerte, abgeschnittene Spitzen
- Nimmt auf Wunsch Stellen aus einer weiteren Fassung, an denen diese deutlich besser klingt. Mit Kontrolle fragt DubSplice vorher
- Frischt alten Ton in zwei Stufen auf, mit Hörprobe vorher und nachher
- Prüft an gemeinsamer Musik, ob die Tonhöhe stimmt: Manche PAL-Fassungen klingen zu hoch, andere sind schon berichtigt. Meldet auch leiernde Bänder
- Gleicht auf Wunsch einen schiefen Tonkopf aus (links und rechts um Bruchteile einer Millisekunde versetzt)
- **Leiernden Ton glätten:** Schwankt ein altes Band, gleicht DubSplice das am Originalton aus, ohne reine Sprachstellen anzufassen (`--steady`)
- **Schwankendes Tempo begradigen:** Läuft eine Aufnahme mal zu schnell und mal zu langsam, misst DubSplice das am gemeinsamen Ton und schreibt sie gleichmäßig neu, ohne das Bild neu zu kodieren (`--straighten`, im Browser „Schwankt das Tempo?“)

</details>
<details><summary><strong>Prüfen und bearbeiten</strong></summary>

- Bewertet Tonspuren vor dem Anpassen, etwa 10 Sekunden je Spur, und warnt bei falsch eingestellter Sprache
- Schnelltest „Ist das derselbe Film?“ in etwa 20 Sekunden, mit Passung in Prozent. Hat das Original mehrere Tonspuren, nennt er die, die sich zum Vergleichen besser eignet
- Vergleicht am Schluss, wann im Original und in der neuen Spur gesprochen wird, und meldet Sätze, die in der neuen Spur fehlen
- Liest die fertige Datei noch einmal ein und prüft Spuren, Länge, Synchronität und Zeitstempel
- Fasst alles Auffällige zu einer Diagnose zusammen: was es ist, woran es liegt, was zu tun ist. Auch Fehlermeldungen von ffmpeg werden erklärt
- Zeitleiste im Browser: beide Fassungen übereinander, hineinzoomen, anhören. Je Bereich Quelle und Lautstärke ändern oder eine andere Stelle suchen, jede Änderung lässt sich zurücknehmen. Eigene Korrekturen nehmen auf Wunsch die ungemessenen Stücke daneben mit. Ein Streifen zeigt, was nicht gemessen, sondern nur übernommen ist, ein Knopf springt von einer solchen Stelle zur nächsten
- Nimmt kurze Einfügungen des Originals auf einmal zurück oder lässt sie von vornherein weg
- Betriebsart „Keine Schnitte“ für gleich geschnittene Fassungen: gleicht nur Tempo und Beginn an, etwa dreimal so schnell
- Merkt sich zu jedem Befund Stand und Notiz (offen, erledigt, später, kein Fehler) und zeigt beim nächsten Prüfen, was neu und was behoben ist
- Erkennt Lieder, die in beiden Fassungen gleich gesungen werden: Dort wird nicht gefragt, und der Dub Doctor zieht nichts ab
- „Genauer vergleichen“ in der Kontrolle: Original oder Synchronfassung allein, links und rechts getrennt, schneller oder in Schleife, beide Bilder nebeneinander, und was in beiden Fassungen gesagt wird
- Am Handy oder Tablet weitermachen: Ein QR-Code öffnet die Kontrolle im eigenen WLAN. Der Zugang ist aus, bis du ihn einschaltest, hat jedes Mal einen neuen Schlüssel und erlaubt weder Ordner noch Einstellungen. Ohne Oberfläche: `--phone` beim Start
- Lautstärke eingesetzter Originalstellen als Linie in der Zeitleiste ziehen. Fertige Filme als Liste oder Plakatwand
- Titel aus Vor- und Abspann lesen, wenn der Dateiname nichts verrät: Gesucht wird der Film, in dem mehrere der gelesenen Namen zusammen vorkommen
- Quelle am Bild vermuten (VHS, DVD, Fernsehen), auch mit `--guess-source`. Neue Filme der Sammlung auf Wunsch von selbst anhören und schwache Tonspuren melden
- Rechtsklick auf einen Film im Finder oder Explorer: „Mit DubSplice prüfen“, einzuschalten unter „Einstellungen“, „Allgemein“ oder mit `--context-menu on`
- Zwei Wege in der Kontrolle: Schritt für Schritt durch die unsicheren Stellen oder frei auf der Zeitleiste. Beide Bilder laufen nebeneinander mit dem neuen Ton
- Erkennt spiegelverkehrte Einstellungen einer Fernsehfassung
- Zeitleiste fertiger Filme zum Anklicken: Beim Darüberfahren erscheinen Bild, Zeit und Ton, ein Klick spielt ab dort weiter. Ein Knopf spielt nur die Stellen im Originalton nacheinander
- Weiterschauen, wo man aufgehört hat, und eigene Lesezeichen mit Notiz, auch im Bericht
- Übersicht aller fertigen Filme auf einer Seite: Note, offene Punkte, Anteil Originalton (`--overview`)
- Testende mit Zugangscode schicken Berichte und Wünsche direkt aus dem Programm, vorher sehen sie genau, was verschickt wird (`--send-report`, `--wish`)
- Eine Stelle melden, nur mit Zahlen und eigenem Text, ohne Namen und Ton (`--report-spot`)
- Kontrolle mit der Tastatur, Wichtiges zuerst, gleichartige Stellen auf einmal, jede eigene Änderung einzeln zurücknehmbar, Lesezeichen
- Zeigt in der Kontrolle zu jeder Stelle deine Antwort, behält sie im Projekt, merkt sich deine Gewohnheiten und übernimmt sie für Vor- und Abspann in den nächsten Folgen
- Stellt die Noten zweier Fassungen desselben Films nebeneinander (`--doctor FILM --against FILM2`)
- Benotet jeden fertigen Film mit dem Dub Doctor. Eine schlechte Note steht auch bei den Befunden
- Spielt vor dem Schreiben alle Übergänge nacheinander ab, Auffälliges lässt sich merken
- Hör-Rundgang im Browser: alle offenen Stellen nacheinander, je sechs Sekunden mit Bild, mit einer Taste beurteilt
- Repariert fertige Filme: Versatz und Aussetzer der Synchronspur werden am Originalton behoben, auch bei Filmen aus anderen Programmen (`--repair`)
- Packt Befunde, Marker und kurze Ausschnitte zum Weitergeben in eine ZIP, ohne Benutzername und Ordner
- Benotet jeden Übergang: Springt der Hintergrund oder die Klangfarbe, obwohl im Original nichts wechselt?
- Zeigt Befunde als Marken auf dem Filmstreifen, ein Klick spielt die Stelle in jeder Sprache (Browser)
- Spektrogramm, einzelne Kanäle und verschobener Ton zur Probe an jeder Stelle, vergleicht alle Sprachen einer Datei
- Schreibt Original und Synchronfassung nebeneinander mit und prüft, ob die Untertitel zum Gesprochenen passen (`--transcript`)
- Findet einen Satz oder ein Tonstück in der ganzen Sammlung (`--find-text`, `--find-sound`) und erkennt dieselbe Synchronfassung wieder (`--same-dub`)
- Prüfsatz: rechnet ausgewählte schwierige Filme nach jeder Änderung am Programm nachts nach und meldet, wenn einer schlechter wird (`--proof-set`)
- Gibt Befunde als Marker für Audacity, DaVinci Resolve, LosslessCut und als Tabelle aus
- Schnittbericht mit Standbildern: Was fehlt in der deutschen Fassung, was hat sie zusätzlich? Auf Wunsch auch abweichende Schrift im Bild, etwa deutsche Tafeln (`--cut-report`)
- Schreibt einen Bericht: Ergebnis und Note zuerst, dann was zu tun ist, mit Hörprobe direkt am Befund. Technik ist zugeklappt. Neu gerechnete Filme zeigen, was behoben und was neu ist. Auch auf Englisch (`--english-report`)
- Meldet beschädigte Quellen. Unlesbarer Ton wird durch Stille ersetzt, damit alles dahinter synchron bleibt
- Dub Doctor: prüft einen fertigen Film mit zwei Tonspuren in etwa einer Minute und findet Versatz, Aussetzer, fehlende Sätze, eingesetzten Originalton, fremde Sprachen, Lautstärkesprünge und Knackser
- Benennt Bildstörungen: durchlaufendes Bild alter Videobänder, Standbild, langes Schwarzbild, Klötzchen, wechselndes Seitenverhältnis, hochgerechnete Auflösung
- Bericht des Dub Doctors auf Englisch zum Kopieren (`--english`, im Browser die ganze Oberfläche), und die Datei von innen: Datenrate über den Film, Bilddauer, Verpackung (`--inside`)
- Vergleicht zwei fertige Fassungen, auf Wunsch blind, zeigt, wo welche besser ist, und erkennt, ob es dieselben Sprachaufnahmen sind

</details>
<details><summary><strong>Dateinamen</strong></summary>

- Erkennt Kürzel wie `Di89Wo.avi`, liest das Jahr daraus und nimmt den Titel der anderen Fassung
- Schlägt den Film auf Wunsch nach: zuerst in der Filmliste von IMDb auf dem eigenen Rechner, sonst bei Wikidata, Wikipedia und TMDB. Übernommen wird ein Titel nur, wenn auch Jahr oder Laufzeit passen
- Lädt die IMDb-Liste auf Wunsch selbst (rund 760 MB) und frischt sie monatlich auf. IMDb erlaubt sie nur für private, nicht kommerzielle Nutzung (`--imdb-get`)
- Benennt Originaldateien per Klick um, einzeln oder einen ganzen Ordner auf einmal, und macht es auf Knopfdruck rückgängig (`--tidy-name`, `--tidy-folder`). Mit eigener Vorlage (`--template`), auf Wunsch hört es hinein, ob die genannte Sprache stimmt (`--listen`), und weist auf auffällig kurze oder lange Fassungen hin
- Hängt Auflösung, Tonformat und Codec an, gemessen an der Datei: `Titel.Jahr.GERMAN.576p.DD2.0.H.264.avi`

</details>
<details><summary><strong>Arbeiten mit vielen Filmen</strong></summary>

- Prüft ganze Ordner und nennt Ausreißer: Welche Folge ist lauter, leiser oder schlechter als die übrigen? (`--doctor-folder`)
- Eigene Seite „Sammlung“ im Browser für die folgenden Werkzeuge
- Rechnet fertige Filme nach: Kommt mit dieser Programmfassung noch dieselbe Schnittliste heraus? (`--golden`)
- Zeigt, welche Tonquelle zu welchem Film passt (`--fit-matrix`)
- **Lange Fassung:** setzt Szenen, die es nur in der anderen Fassung gibt, samt Bild und Ton in den fertigen Film ein, bildgenau und mit angeglichenem Ausschnitt und Farben. Der ganze Film wird dafür neu kodiert (`--long-cut`). Die Szenen gibt es auch als eigene Datei, ein Kapitel je Szene (`--scenes-only`)
- **Bild nach dem Schnitt der Synchronfassung:** Wählen beide Fassungen verschiedene Szenen aus, bliebe sonst viel Originalton. Dann läuft der Synchronton unverändert durch, und das bessere Bild wird nach seinem Schnitt neu zusammengesetzt, auf das Bild genau. Was es nur in der Synchronfassung gibt, zeigt ihr eigenes Bild, in Ausschnitt und Farbe angeglichen. Vorher sagt DubSplice, wie viel davon das wäre (`--recut`, mit `--check` nur nachsehen)
- **Kurze Fassung** ohne alles, was im Original läuft (`--short-cut`), und **gestörtes Bild** durch das der anderen Fassung ersetzen (`--mend-picture`)
- **5.1 für die Synchronfassung:** Raumklang vom Original, Stimmen aus der deutschen Stereo-Spur, ohne KI (`--surround`). Die Stimmen lassen sich dabei anheben (`--voices 4`)
- **Einzelne Stellen nachbessern:** Fehlen im fertigen Film Stimmen, lässt sich dort ohne neue Analyse der Originalton einsetzen, aus dem Dub Doctor heraus oder mit `--fill`
- **Bild-Untertitel in Text:** Untertitel von DVD und Blu-ray werden zu einer SRT-Datei, gelesen von der Texterkennung in macOS oder einem installierten tesseract, ohne Internet (`--read-subs`). Auf Wunsch kommen übernommene Bild-Untertitel gleich als Textspur in den Film (`--subs-to-text`)
- Satzliste in der Kontrolle: jeder Satz mit Zustand und Text, verschieben per Knopf
- Setzt Kapitel an Szenenwechseln, wenn die Quelle keine hat
- Untertitel für Szenen, die im Original laufen, auch nachträglich (`--gap-subs`)
- Tonformat passend zum Gerät: Fernseher, Computer oder Handy (`--device`)
- **Filmbestand:** bringt Fassungen am Ton und über dieselbe IMDb-Nummer zusammen. Er merkt sich Filme aus beliebig vielen Ordnern und Festplatten und schlägt vor, welche zwei Dateien zusammen einen Film mit beiden Sprachen ergeben, auch bei völlig verschiedenen Namen (`--stock-read`, `--stock-pairs`, `--stock-list`). Vergleicht Fassungen desselben Films, warnt vor beschädigten Dateien und rechnet auf Wunsch alle sicheren Paare über Nacht (`--stock-versions`, `--stock-run`)
- **Filmbestand auswerten:** Filme ohne Ton in deiner Sprache, fehlende und schwache Folgen je Staffel, zweite Fassungen für Filme mit Lücken, wo sich Neurechnen lohnt (`--stock-advice`). Erledigtes lässt sich ausblenden (`--stock-hide`)
- Prüft fertige Filme stichprobenartig auf stille Dateischäden, auf Wunsch jeden Tag (`--spot-check`), und warnt vor dem Start, wenn im Bestand eine längere oder besser klingende Fassung liegt
- Misst nach dem Zuordnen den ganzen Film ein zweites Mal nach und legt Stellen genauer, wenn zwei unabhängige Messungen übereinstimmen
- Warnt, wenn beide Fassungen verschieden gedreht oder ganz anders geschnitten sind
- Vergleicht vor dem Start mit der offiziellen Laufzeit und der Originalsprache des Films: Ist eine Fassung gekürzt, hat die Referenz den Originalton? (`--film-facts`, im Browser nach dem Einschalten von „Filmdaten nachschlagen“)
- Sagt schon vor dem Rechnen, wie viel im Original bleiben wird und ob es sich lohnt (`--check-pair`)
- Behält Ordner im Blick: beschädigte, veränderte, verschwundene und doppelte Dateien, und Namen, die nicht stimmen (`--archive`). Der Bestand lässt sich danach auch ohne Laufwerk durchsuchen (`--catalog`)
- Findet denselben Film unter verschiedenen Namen (`--same-films`)
- Hält den Rechner wach, solange gerechnet wird, und beginnt Aufträge auf Wunsch nur nachts
- Meldet im Browser, wenn ein Film fertig ist oder eine Entscheidung wartet
- Merkt sich Messungen: Ein zweiter Lauf mit demselben Film muss die Bilder nicht neu lesen
- Ordnet die Filme zweier Ordner einander zu: Länge und Jahr grenzen ein, der Ton entscheidet
- Überwacht Ordner und passt neue Paare von selbst an (Browser)
- Hält den laufenden Auftrag an, ändert die Reihenfolge, wiederholt Aufträge nach kurzen Störungen des Netzlaufwerks
- Erkennt Trailer vor dem Film und schneidet sie auf Wunsch ab
- Legt auf Wunsch je Film einen Ordner „Titel (Jahr)“ an, schreibt Prüfsummen und lässt den Medienserver neu einlesen
- Ordnet Staffeln automatisch zu (S01E02, 1x02, „Folge 2“), arbeitet sie nacheinander ab und übernimmt das Tempo früherer Folgen
- **Filmkarte:** Bild, Note, ein Satz und ansehen, alles andere liegt in einem Menü. Das Bild ist das Cover aus der Datei oder ein Standbild, auf Wunsch das Originalplakat von TMDB (mit eigenem, kostenlosem Schlüssel), dazu Links zu TMDB, IMDb, OFDb, Synchronkartei, Schnittberichte, Blu-ray.com, DVDCompare und Videotapes sowie eigenen Seiten. Aufgeklappt steht es groß neben den Einzelheiten
- **Fassungen im Vergleich:** Liegt ein Film mehrfach in der Sammlung, zeigt eine Tabelle Länge, Bild, Ton und Größe jeder Datei und hebt das Beste hervor
- Verlauf mit Suche, Sortierung nach Note und eigenen Notizen. Verschiebt fertige Filme samt Bericht und Projekt, findet verschobene wieder und weiß, welche Quelle noch gebraucht wird (`--history`, `--move-film`, `--find-moved`, `--needed-by`, `--note`)
- Fragt vor dem Start nach, wenn etwas auffällt: schon einmal angepasst, Quelle verändert, unpassende Einstellung
- Warteschlange: Reihenfolge durch Ziehen, geschätzte Fertig-Uhrzeit, ein Profil für alle, Höchstdauer je Auftrag
- Merkt sich unfertige Aufträge und den Verlauf
- Speichert Analysen als Projekt, zum Beispiel für ein anderes Ausgabeformat
- **Paket fürs Tonstudio:** Bild, Originalton und jedes Stück der Synchronfassung einzeln und verschiebbar, mit fertigem Projekt für DaVinci Resolve, Premiere Pro, Shotcut, Nuendo und Cubase (ab 14) und Reaper, dazu eine Schnittliste für Samplitude. Für alle anderen, etwa Magix Video deluxe, sind die Dateien gleich lang und beginnen am selben Punkt (`--studio`)
- **Zuordnung weitergeben:** nur die Zeiten, ohne Namen und Ton. Wer dieselben zwei Fassungen hat, spart sich die Analyse (`--share-times`, `--use-times`)
- Eine ergänzte Fassung ersetzt auf Knopfdruck die bisherige, diese kommt in den Papierkorb (`--take-over`)
- **Aufräumen:** nennt Quellen, die kein fertiger Film mehr braucht, und vollständig ausgelesene DVD-Ordner, legt lose Filme in Ordner je Titel und speichert eine Suchliste fehlender Tonquellen (`--unneeded`, `--sort-folder`, `--wishlist`). Immer in den Papierkorb, nie endgültig
- **Tonfehler einzeln beheben:** Netzbrummen, Knackser und schiefe Balance, jeweils nur wenn messbar (`--fix-hum`, `--fix-clicks`, `--fix-balance`)
- **Filmkarte:** Regie, Darsteller, Genre, Freigabe und Inhalt von TMDB, Plakat zum Auswählen, Ordnen nach Genre oder Jahrzehnt. Im Filmbestand nennt DubSplice fehlende Teile von Filmreihen (`--stock-advice sagas`). Braucht deinen eigenen kostenlosen TMDB-Schlüssel
- **Beim Anhören korrigieren:** Ton einer Szene verschieben oder ein Stück Originalton wählen, vormerken und alles zusammen einbauen. Dazu Schleife, Zeitlupe, beide Fassungen nebeneinander oder mit Schieber übereinander
- Jeder fertige Film zeigt oben eine Empfehlung mit dem nächsten Schritt. Darunter steht getrennt, was auf dich wartet („Zu tun“), was freiwillig ist („Wenn du möchtest“) und alles rund um die Datei
- **Für Medienserver:** Auf Wunsch liegen NFO-Datei und Plakat für Kodi, Jellyfin, Emby und Plex neben dem Film (`--media-files`)
- **Nie schlechter:** Rechnest du einen Film neu, vergleicht der Dub Doctor beide Fassungen, und die bessere bleibt (abschaltbar, `--always-new`)
- **Frühere Schnittpläne:** Wird ein Film neu angepasst, bleibt der bisherige Schnittplan mit seiner Note erhalten. DubSplice zeigt die Unterschiede und schreibt den Film auf Wunsch wieder damit (`--plans`, `--plan-take`)
- **Mehrere Sprachen** nacheinander in denselben Film, und denselben Film mit einer besseren Referenz neu aufbauen, eigene Änderungen wandern mit (`--new-ref`)
- **Übersetzte Schilder** und Briefe aus dem Bild der Synchronfassung ablesen und als Forced-Untertitel dazulegen (`--sign-subs`)
- Meldet sich auf dem Handy (ntfy) oder an einer eigenen Adresse, wenn ein Film fertig ist oder auf dich wartet
- Eine offene Kontrolle lässt sich beiseitelegen, solange der nächste Film rechnet. Kapitel lassen sich dort benennen
- Speichert Einstellungen als Profil, gemeinsam für Browser und Kommandozeile, und zeigt alle Profile nebeneinander (`--profiles`)

</details>

Die ausführliche Anleitung steht in der [LIESMICH.txt](LIESMICH.txt), die Schnittstelle für eigene Skripte in [API.md](API.md).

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

Fehler bitte [hier melden](https://github.com/Mrhexan/DubSplice/issues):

1. **Debug-Modus** einschalten und den Auftrag wiederholen
2. Am fehlgeschlagenen Auftrag oder unter *Einstellungen* den *Fehlerbericht speichern*. Benutzername, Ordner und Filmnamen entfernt DubSplice dabei selbst
3. Die ZIP anhängen und dazuschreiben, um welche Formate und welche Stelle im Film es geht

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
