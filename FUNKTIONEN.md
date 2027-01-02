# Alle Funktionen

Geordnet wie die Rubriken im Programm. Das meiste geht im Browser und in der Kommandozeile, der Schalter steht in Klammern. Zurück zur [Übersicht](README.md).

**Inhalt:** [Neuer Film](#neuer-film) · [Editor](#editor) · [Fertige Filme](#fertige-filme) · [Prüfen](#prüfen) · [Werkzeuge](#werkzeuge) · [Sammlung](#sammlung) · [Aufträge und Automatik](#aufträge-und-automatik) · [Weitergeben](#weitergeben) · [KI-Programme](#ki-programme-befragen-lassen-mcp)

## Neuer Film

**Einfach oder Profi:** „Einfach“ zeigt nur Film wählen, Ergebnis, Nacharbeit und Export, „Profi“ alles. Umschalten geht jederzeit oben rechts.

### Mehrere auf einmal

- **Ganze Staffel:** liest alle Folgen von DVD oder Blu-ray aus, erkennt am Ton, welche Folge es ist, und reiht sie ein. Die Reihenfolge auf der DVD spielt keine Rolle. Auf Wunsch gleich als „Serie - S01E03 - Folgentitel“ im Staffelordner (`--season`, `--names`)
- **Ganzer Ordner:** ordnet Filme zweier Ordner am Ton zu und überwacht sie auf Wunsch (`--pair-folders`, Überwachen nur im Browser)
- **Mehrere Sprachen** nacheinander in denselben Film

### Vorher prüfen

- **Ist das derselbe Film?** Antwort in etwa 20 Sekunden: wie gut beide passen, wie viel im Original bleiben wird und ob sie gleich geschnitten sind (`--check-pair`). Warnt auch, wenn in einer Datei der Ton nicht zum eigenen Bild passt
- **Welches Bild ist besser?** Dieselben Bilder nebeneinander, mit gemessenen Unterschieden. Tauschen mit einem Klick (`--compare-picture`)
- **Laufzeit und Originalsprache:** Ist eine Fassung gekürzt, hat die Referenz den Originalton? (`--film-facts`)
- **Quelle am Bild vermuten:** VHS, DVD oder Fernsehen (`--guess-source`)
- **Testclip** von 30 Sekunden mit Bild und neuem Ton (`--clip`)
- Findet zu einer Tonquelle ohne Bild dieselbe Aufnahme mit Bild, wenn sie daneben liegt
- Sagt es, wenn eine andere Tonspur derselben Datei deutlich besser klingt

### Zuordnen

- Findet fehlende, zusätzliche, wiederholte und umgestellte Szenen und Werbeblöcke, an Ton und Bild. Andere Auflösung, schwarze Balken, Senderlogos und gespiegelte Bilder stören nicht
- Gleicht PAL (4 % schneller), NTSC mit 3:2-Pulldown, variable Bildraten und ungewöhnliche Tempi aus
- Misst den Versatz auf Bruchteile einer Millisekunde und führt ihn über den ganzen Film nach
- Setzt verlorenen Ton an seinen Platz, typisch für AVI-Dateien alter Aufnahmen
- Berichtigt versetzten Dialog, wenn Sprechrhythmus und Geräusche denselben Versatz zeigen
- Ordnet Sätze auf Wunsch nach ihrer Bedeutung zu: Beide Fassungen werden mitgeschrieben und übersetzt, alles auf dem eigenen Rechner
- **Keine Schnitte:** für gleich geschnittene Fassungen, etwa dreimal so schnell
- **Schwankendes Tempo begradigen:** bei leiernden Bändern am Ton gemessen, bei Filmen mit beschleunigten Szenen am Bild. Die Stimmen behalten dabei ihre Höhe. Fällt das wechselnde Tempo erst beim Anpassen auf, genügt dort ein Knopf (`--straighten`)

### Lücken und Übergänge

- Sucht fehlenden Ton erst gezielt nach, dann in weiteren Fassungen, und nimmt erst zuletzt das Original
- **Mehrere Synchronfassungen:** füllen gegenseitig ihre Lücken, auf Wunsch kommt für jede Szene die am besten klingende
- Legt Übergänge in Sprechpausen und gleicht eingesetzte Stellen in Lautstärke, Klangfarbe und Rauschen an
- Behandelt Empfangsfehler in TV-Aufnahmen: übernehmen, ersetzen oder glätten
- **Original ohne Stimme:** eingesetzte Stücke behalten Musik und Geräusche (`--calm-inserts`)

### Klang

- **Klang auswählen:** 20 Sekunden in mehreren Bearbeitungen, alle gleich laut (`--sound-lab`, `--sound-take`)
- **Alten Ton auffrischen** in zwei Stufen, dumpfe Kassetten aufhellen (`--clearer`), Höhen vom Original leihen, wo niemand spricht (`--air`)
- **Leiernden Ton glätten** am Originalton (`--steady`)
- **Einzelne Fehler beheben,** nur wenn messbar: Brummen und Pfeiftöne (`--fix-hum`), Knackser (`--fix-clicks`), schiefe Balance (`--fix-balance`)
- **5.1 für die Synchronfassung:** Raumklang vom Original, Stimmen aus der Stereo-Spur, ohne KI (`--surround`, `--voices`)
- Hebt leise Dialoge an und macht die Spur so laut wie das Original, auf −23 LUFS oder so weit, wie es ohne Übersteuern geht

### Untertitel

- **Eigene Untertitel** in beliebiger Zahl mit anpassen: SRT, ASS, VTT, SUP oder IDX mit SUB (`--adj-subs-file`, mehrfach)
- Untertitel und Kapitel der Tonquelle wandern mit. Gestaltete Untertitel (ASS) behalten Farben, Plätze und Schriften, auf Wunsch als einfacher Text (`--plain-subs`)
- **Für Stellen im Original:** schreibt mit und übersetzt auf Wunsch, offline oder mit DeepL oder DeepSeek und eigenem Schlüssel. Versteckte englische Untertitel (Closed Captions) gehen vor (`--gap-subs`, auch für fertige Filme)
- Liest Untertitel aus dem **Videotext** von TV-Aufnahmen
- Wandelt Bild-Untertitel von DVD und Blu-ray in Text um (`--read-subs`, `--subs-to-text`) und liest übersetzte Schilder aus dem Bild ab (`--sign-subs`)

### Titel

- Erkennt den Film auch hinter Kürzeln wie `Di89Wo.avi`: in der Filmliste von IMDb auf dem eigenen Rechner (`--imdb-get`, nur für private Nutzung), sonst bei Wikidata, Wikipedia und TMDB
- **Aus dem Film lesen:** liest Vor- und Abspann und sucht den Film über die Personen (`--read-title`, braucht einen kostenlosen TMDB-Schlüssel)
- Bildet Namen auf Wunsch nach den „DL / Multi Audio Release Rules“

### Ausgabe

- Fertige MKV oder MP4, oder nur der Ton als FLAC, AC3, E-AC3, DTS, AAC, Opus, MP3 oder WAV, in Stereo, 5.1 oder 7.1. Format passend zum Gerät: Fernseher, Computer oder Handy (`--device`)
- AC3, E-AC3, DTS und TrueHD bleiben unverändert, wenn nichts zu schneiden ist
- Tonspuren und Untertitel wählen, ordnen, benennen und kennzeichnen
- Berichtigt gestrecktes Bild, ohne neu zu kodieren (`--aspect 4:3`, `--fix-aspect`)
- Ordner „Titel (Jahr)“, NFO, Plakat und Prüfsummen für Medienserver (`--media-files`)
- Liest die fertige Datei noch einmal ein und prüft Spuren, Länge, Synchronität und Zeitstempel
- Einstellungen als Profil speichern und vergleichen (`--profiles`)

## Editor

Er öffnet sich vor dem Schreiben und später beim fertigen Film.

**Offene Stellen**

- Nummerierte Fähnchen zeigen, was unsicher ist, auf Wunsch das Wichtige zuerst. Eine Karte sagt, was los ist, und bietet oft die Lösung als Knopf
- **Hier stimmt’s nicht:** misst eine versetzte Stelle neu und schlägt bis zu drei Lagen vor (`--spot`)
- **Andere Stelle suchen:** nach Bild, Sprechrhythmus und Bedeutung, oder nach einem gesagten Wort in der ganzen Synchronfassung
- **Lücken schließen,** eine nach der anderen, mit Vorschlag, vorher und nachher
- **Nach dem Ton oder nach dem Bild:** wenn in einer Quelle der Ton neben dem eigenen Bild läuft (`--follow-picture` für alle)
- **Belege:** Grün bestätigen Geräusche oder Bild den Ton, gelb bleibt zum Anhören (`--evidence`)
- **Plötzlich lauter oder leiser:** starke Pegelsprünge stehen in der Liste, ein Klick gleicht an

**Schneiden**

- Je Stück Synchronton, Original, Original ohne Stimme oder Stille wählen
- Schere, Kleben, Verschieben, Dehnen, Wiederholen, Kopieren und Dazumischen, auch mehrere Blöcke zusammen
- Fades mit formbarem Verlauf, Lautstärke als Kurve, Grundrauschen unterlegen
- **Herausschneiden:** nimmt Bild und Ton ganz aus dem Film, etwa Intro oder Werbung, ohne Neukodieren (`--cut-out 0:00-0:45`)
- **Satzliste:** jeder Satz mit Zustand und Text, verschieben oder von Hand zuordnen
- **Untertitel schreiben und ändern,** mit Zeiten auf der Zeitleiste und Lesetempo

**Ansehen und anhören**

- Beide Fassungen nebeneinander (Splitscreen), auch im eigenen Fenster auf dem zweiten Bildschirm
- Vorher und nachher, halbes Tempo, alle Übergänge nacheinander, Pegelanzeige
- Alles mit Tasten, die du selbst festlegst

**Nichts geht verloren:** Jede Änderung liegt sofort auf der Platte und lässt sich einzeln zurücknehmen. Nach Schließen oder Absturz geht es genau dort weiter.

## Fertige Filme

- Liste oder Plakatwand mit Suche, Notizen und Filmkarte: Plakat, Note, Darsteller, Inhalt und Links zu Filmseiten
- **Staffeln als eine Karte:** alle Folgen mit Note und offenen Stellen auf einen Blick, „Nächste offene Folge“ führt durch
- **Player** mit Zeitleiste: springt zu offenen Stellen oder zu denen im Originalton. Schleife, Zeitlupe, einzelne Kanäle, Spektrogramm, Lesezeichen
- **Im Editor nacharbeiten,** ohne neue Analyse. Einzelne Stellen mit Originalton füllen (`--fill`), Lautstärke ans Original angleichen (`--match-level`)
- **Nie schlechter:** Rechnest du neu, bleibt die bessere Fassung (abschaltbar, `--always-new`). Frühere Schnittpläne lassen sich zurückholen (`--plans`, `--plan-take`)
- **Besseres Bild:** denselben Film mit einer anderen Referenz neu aufbauen (`--new-ref`)
- Verschieben, wiederfinden, notieren, aus der Liste nehmen (`--history`, `--move-film`, `--find-moved`, `--take-over`, `--note`, `--forget`)
- **Fehlende Quellen:** nennt das Laufwerk, das angeschlossen werden muss (`--missing-sources`)

### Bild und Schnitt umbauen

- **Langfassung (Composite):** Szenen aus der anderen Fassung samt Bild und Ton einsetzen, vorher jede ansehen und auswählen (`--long-cut`, `--list`, `--pick`, `--scenes-only`). Auch als Projekt fürs Schnittprogramm (`--project`)
- **Kurzfassung** ohne das, was im Original läuft (`--short-cut`), **Werbung** herausschneiden (`--cut-ads`)
- **Bild nach dem Schnitt der Synchronfassung:** Der Synchronton läuft unverändert durch, das bessere Bild folgt ihm (`--recut`, mit `--check` nur nachsehen)
- **Titel der Synchronfassung** ins Bild übernehmen (`--titles`), gestörtes Bild durch das der anderen Fassung ersetzen (`--mend-picture`)
- **Das übrige Bild bleibt, wie es ist:** Bei H.264, H.265 und MPEG-2 werden nur eingesetzte Szenen und wenige Bilder an den Schnitten neu kodiert (`--full` erzwingt alles). HDR und 10 Bit bleiben
- Übergänge bildweise nachstellen (`--shift`, bei Werbung `--exact`)

## Prüfen

- **Dub Doctor:** benotet jeden Film mit zwei Tonspuren, auch aus anderen Programmen: Synchronität, Vollständigkeit, Klang, Übergänge und Lautstärke. Zu jedem Befund nennt er Stelle, Ursache und Rat (`--doctor`)
  - Was du als „Kein Fehler“ abhakst, zählt nicht mehr. Die Grenze lässt sich einstellen (`--tolerance`)
  - **Eigener Dub:** nur die Stellen, keine Note (`--doctor FILM --own`)
  - **Beheben** richtet die Spur neu am Originalton aus (`--repair`)
  - Erkennt auch Bildstörungen, doppelte Silben und bis zu 30 Sekunden verschobenen Ton
  - **Rechtsklick im Finder oder Explorer:** „Mit DubSplice prüfen“ (`--context-menu on`)
- **Tonspuren vergleichen:** wo sich zwei unterscheiden, auf Wunsch blind (`--against`, `--compare`, `--compare --own`)
- **Tonspuren bewerten:** welche klingt am besten, stimmt die Sprache? Etwa 10 Sekunden je Spur (`--rate`)
- **Einzelne Datei:** zwei Dateien vergleichen, Gerätecheck, stille Stellen, Technik von innen (`--tool`, `--inside`)
- **Ganze Ordner:** Beschädigtes, Verändertes und Doppeltes melden (`--archive`, `--spot-check`), Ausreißer nennen (`--doctor-folder`), auf Brummen hören, Prüfsummen, Filme früherer Versionen nachprüfen (`--tool review`), Antworten auswerten (`--tool lessons`)
- **Berichte:** Ergebnis mit Hörproben, auch auf Englisch (`--english-report`), Schnittbericht mit Standbildern (`--cut-report`), Mitschrift beider Fassungen (`--transcript`), Übersicht aller Filme (`--overview`)
- **Prüfsatz:** rechnet schwierige Filme nach jeder Änderung am Programm nach (`--proof-set`, `--golden`)

## Werkzeuge

Sie ändern eine Datei. Das Original bleibt, das Ergebnis liegt daneben und steht unter „Zuletzt geschrieben“. Alle Werkzeuge nennt `--tools`, `--tool` startet eines.

- **DVDs auslesen:** alle Titel vieler DVDs, Blu-rays und ISO-Dateien mit Bild, Laufzeit, Größe und Spuren. Die gewählten werden verlustfrei eine MKV, je Titel mit den gewünschten Ton- und Untertitelspuren, ohne Kopierschutz (`--discs`). Ein Klick auf das Bild spielt vorher ein paar Sekunden ab. Wird nur der Ton gebraucht, wird das Bild klein und die Datei braucht viel weniger Platz (`--small`)
- **Ton anpassen:** verschieben, einpassen, umwandeln, Stimmen und Musik getrennt mischen, Folgen gleich laut machen, Pegelwechsel ausgleichen, Nachtmodus
- **Ton reparieren:** auffrischen ohne zweiten Film (`--refresh-sound`), Knackser einzeln, ein Störgeräusch lernen, S-Laute, Echo, Aussetzer, defekter Kanal, Raumton, Leiern, Tempo und Tonhöhe
- **Schneiden:** Anfang und Ende, teilen, verbinden, Clip, Fassung fürs Handy, Kapitel
- **Bild:** Seitenverhältnis, schwarze Balken, Halbbilder, HDR in SDR, Bildübersicht, Szene nach Standbild finden
- **Untertitel:** am Sprechrhythmus ausrichten (`--sync-subs`), aus einer anders geschnittenen Fassung anpassen (`--tool submove`, ganze Staffel: `--tool subseason`), säubern, umwandeln, Lesetempo, Schriften, zweisprachig, Forced, für Hörgeschädigte
- **Spuren und Titel:** hinzufügen, herausziehen, Kommentare erkennen, Plakat und Titel
- **Retten:** hängende MKV reparieren, Notfall-Kopie von beschädigten Platten
- **Abläufe:** mehrere Werkzeuge hintereinander, für eine Datei, einen Ordner oder jede neue Datei darin (`--flows`, `--flow`)

## Sammlung

- **Filmbestand:** merkt sich Filme aus vielen Ordnern und Festplatten, auch abgezogenen, und schlägt vor, welche zwei zusammengehören (`--stock-read`, `--stock-pairs`, `--stock-list`, `--stock-versions`)
- **Auswertungen:** Filme ohne Ton in deiner Sprache, fehlende Folgen und Teile von Filmreihen, wo sich Neurechnen lohnt (`--stock-advice`, `--stock-hide`), Suchliste (`--wishlist`)
- **Dateinamen:** Filme und Folgen sauber benennen, mit wählbaren Angaben oder eigener Vorlage, auf Wunsch in „Serie (Jahr)/Season 01“. Alles lässt sich zurücknehmen (`--tidy-name`, `--tidy-folder`, `--seasons`, `--parts`, `--template`, `--listen`, `--untidy-name`)
- **Spuren ordnen:** in vielen Filmen Sprachen weglassen, Spuren einheitlich benennen, die eigene Sprache nach vorn (`--sort-tracks`, `--no-default`)
- **Aufräumen:** zeigt, wofür der Platz draufgeht, was kein Film mehr braucht und was überholt ist (`--unneeded`, `--needed-by`). Gelöschtes kommt in den Papierkorb
  - **Auslagern:** gebrauchte Quellen auf eine andere Platte, geprüft kopiert. Projekte finden sie dort (`--offload`)
  - Filme in Ordner je Titel (`--sort-folder`), Projekte und Berichte je Film im Unterordner „DubSplice“ (`--group-folder`)
- **Suchen:** einen Satz oder ein Tonstück in allen Filmen (`--find-text`, `--find-sound`), dieselbe Synchronfassung, denselben Film (`--same-dub`, `--same-films`), die passende Tonquelle (`--fit-matrix`), ohne Laufwerk (`--catalog`)

## Aufträge und Automatik

- Warteschlange mit Fertig-Uhrzeit, Reihenfolge durch Ziehen, Pause und Höchstdauer
- Nur nachts, nur am Strom oder mit halber Kraft rechnen. Sichere Paare über Nacht (`--stock-run`)
- Merkt sich Messungen: Gespeicherte Filme öffnen in wenigen Sekunden
- Meldungen im Browser, auf dem Handy (ntfy) oder an eine eigene Adresse. Jellyfin, Emby und Plex lesen neu ein
- Hört auf Wunsch neue Filme der Sammlung von selbst an und meldet Schwaches
- **Grafikkarte testen:** Rechnet sie wirklich, wie schnell und richtig? (`--gpu-test`)
- Auf Server und NAS mit Docker, siehe [Installation](README.md#server-und-nas)

## Weitergeben

Beim fertigen Film unter „Export“.

- **Direkt ins Schnittprogramm,** ohne Editor und fertigen Film: „Für mein Schnittprogramm“ bei „Wie fertigstellen?“ (`--cutter shotcut`)
- **Paket fürs Tonstudio:** Bild, Originalton und jedes Stück der Synchronfassung einzeln, mit Projekt für DaVinci Resolve, Premiere Pro, Shotcut, Nuendo und Cubase (ab 14), Studio One, Bitwig, Reaper und Samplitude. Offene Stellen stehen nummeriert auf der Zeitleiste (`--studio`)
- **Marker** für Audacity, DaVinci Resolve und LosslessCut oder als Tabelle
- **Wo fehlt die Synchronfassung?** Alle Stellen mit Zeit und Länge (`--missing`)
- **Zwei Ergebnisse vergleichen:** nur die Unterschiede hören (`--compare-results`)
- **Zuordnung:** nur die Zeiten, ohne Namen und Ton. Wer dieselben Fassungen hat, spart sich die Analyse (`--share-times`, `--use-times`)
- **Fehler melden,** ohne Ordner und Benutzernamen: Problem aus dem Editor, auf Wunsch mit kurzem Ausschnitt (`--sample-spot`), einzelne Stelle (`--report-spot`), Projekt (`--share-project`), Sammelbericht für Tester (`--tester-report`), Befunde mit Ausschnitten als ZIP
- Testende mit Zugangscode schicken Berichte und Wünsche aus dem Programm und sehen vorher, was verschickt wird (`--send-report`, `--wish`)

## KI-Programme befragen lassen (MCP)

Programme, die das Model Context Protocol sprechen, können DubSplice befragen, zum Beispiel: „Welche fertigen Filme sind am schwächsten und warum?“ Den Eintrag für die Einstellungen des KI-Programms gibt DubSplice aus:

```bash
.venv/bin/python DubSplice.pyw --mcp --config
```

- **Nur lesen:** Bestand, Verlauf, Befunde, einzelne Stellen und der Dub Doctor. Anpassen, löschen oder verschieben kann die KI nicht
- **Vorschläge entscheidest du:** Sie warten unter „Aufträge“, „Fertig“. Nimmst du einen an, entsteht der neue Film neben dem bisherigen
- **Datenschutz:** DubSplice schickt selbst nichts ins Netz. Was das KI-Programm abfragt, etwa Filmtitel, Pfade, Befunde, Notizen, Mitschriften und auf Wunsch Standbilder, geht aber an dessen Anbieter, wenn das Modell nicht auf deinem Rechner läuft. Dein Benutzerordner erscheint nur als `~`
