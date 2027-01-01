# Alle Funktionen

Vollständige Liste, geordnet nach dem, was du vorhast. Die meisten Punkte gibt es im Browser und in der Kommandozeile, der Schalter steht in Klammern. Zurück zur [Übersicht](README.md).

**Inhalt:** [Vorher prüfen](#vorher-prüfen) · [Zuordnen](#zuordnen) · [Lücken und Übergänge](#lücken-und-übergänge) · [Klang](#klang) · [Kontrolle vor dem Schreiben](#kontrolle-vor-dem-schreiben) · [Ausgabe](#ausgabe) · [Fertige Filme](#fertige-filme) · [Dub Doctor](#dub-doctor-und-berichte) · [Bild und Schnitt umbauen](#bild-und-schnitt-umbauen) · [Untertitel](#untertitel) · [Titel und Dateinamen](#titel-und-dateinamen) · [Sammlung](#sammlung) · [Aufträge](#aufträge-und-automatik) · [Weitergeben](#weitergeben) · [KI-Programme](#ki-programme-befragen-lassen-mcp)

## Vorher prüfen

- **Ist das derselbe Film?** Antwort in etwa 20 Sekunden, mit Passung in Prozent. Sagt auch, wie viel im Original bleiben wird, welche Tonspur des Originals sich zum Vergleichen besser eignet und wann der Ton kaum trägt (`--check-pair`). Sind beide gleich geschnitten, steht das zuerst da, mit dem Versatz
- **Quelle in sich versetzt?** Vergleicht an bis zu 14 Stellen Ton und Bild und warnt, bevor du anfängst, wenn in einer der beiden Dateien der Ton nicht zum eigenen Bild passt (gehört zu `--check-pair`)
- **Tonquelle ohne Bild:** sucht daneben dieselbe Aufnahme mit Bild, verglichen am Ton, und bietet sie an
- **Tonspuren bewerten:** etwa 10 Sekunden je Spur, mit Warnung bei falsch angegebener Sprache (`--rate`). Erkennt auch 5.1, bei dem aus allen Boxen dasselbe kommt
- **Laufzeit und Originalsprache:** Ist eine Fassung gekürzt, hat die Referenz den Originalton? (`--film-facts`)
- **Quelle am Bild vermuten:** VHS, DVD oder Fernsehen, im Zweifel ohne Vermutung (`--guess-source`)
- **Testclip** von 30 Sekunden mit Bild und neuem Ton
- Sagt es, wenn eine andere Tonspur derselben Datei deutlich besser klingt, zum Beispiel Stereo statt eines blechernen 5.1
- Fragt nach, wenn etwas auffällt: schon einmal angepasst, Quelle verändert, unpassende Einstellung, bessere Fassung im Bestand

## Zuordnen

- Findet fehlende, zusätzliche und umgestellte Szenen, auch Werbeblöcke. Läuft danach ein Stück Film noch einmal, wird es übersprungen
- Vergleicht Ton und Bild. Andere Auflösung, schwarze Balken und Senderlogos stören nicht, spiegelverkehrte Einstellungen werden erkannt
- Gleicht PAL (4 % schneller), NTSC mit 3:2-Pulldown und variable Bildraten aus. Läuft eine Fassung in einem ungewöhnlichen Tempo, wird es am Bild gemessen
- Misst den Versatz auf Bruchteile einer Millisekunde, führt ihn über den ganzen Film nach und misst danach ein zweites Mal
- Setzt verlorenen Ton an seinen Platz. AVI-Dateien verraten die Stellen meist selbst, sonst wird der Verlauf gemessen
- Ordnet Sätze auf Wunsch nach ihrer Bedeutung zu: Beide Fassungen werden mitgeschrieben und übersetzt, alles auf dem eigenen Rechner
- Nennt, wenn beide Quellen verschieden synchron sind oder verschieden gedreht wurden
- Betriebsart „Keine Schnitte“ für gleich geschnittene Fassungen, etwa dreimal so schnell
- **Schwankendes Tempo begradigen:** Läuft eine Aufnahme mal zu schnell und mal zu langsam, schreibt DubSplice sie gleichmäßig neu (`--straighten`)
- Erkennt, wenn das Bild ohne Schnitt durchläuft und nur die Musik anders angelegt ist, und lässt den Ton dann an einem Stück
- Berichtigt versetzten Dialog von selbst, wenn Sprechrhythmus und Geräusche denselben Versatz zeigen
- Nutzt alle Originalsprachen der Datei als Zeugen: Sind die Geräusche in der gewählten Spur schwach, hilft eine andere beim Nachmessen
- Legt längere Strecken um, deren Bild klar an eine andere Stelle gehört, solange die Geräusche nicht dagegen sprechen
- Verschiebt auf Wunsch die ganze Spur um einen festen Wert

## Lücken und Übergänge

- Sucht fehlende Stellen erst gezielt nach, dann in weiteren Fassungen, und nimmt erst zuletzt den Originalton. Stille nur, wo die Referenz selbst still ist
- Schließt Lücken von selbst mit ungenutztem Synchronton, wenn Länge und Sprechrhythmus passen, auch wo Bild und Geräusche nichts verraten
- **Nur Ton, kein Bild:** Liegt der Ton vor und nach einer Lücke gleich, läuft die Synchronfassung durch, auch bei schlechten VHS-Aufnahmen. Passt der Sprechrhythmus woanders besser, bleibt das Original
- Füllt Aussetzer der Aufnahme, möglichst aus einer anderen Fassung. Sehr kurze schließt es, ohne dass ein Echo zu hören ist
- **Mehrere Synchronfassungen:** Auf Wunsch kommt für jede Szene die am besten klingende
- Legt Übergänge in Sprechpausen, sodass kein Wort doppelt oder halb zu hören ist, und meldet Schnitte, an denen ein Wort zerteilt bleibt
- Gleicht eingefügte Stellen in Lautstärke, Klangfarbe und Rauschen an ihre Umgebung an
- Erkennt Quellen, in denen Bild und Ton um Sekunden auseinanderlaufen, und richtet sich dort nach dem Ton
- **Erkennt den Film** an Dateiname, Ordner oder Titel in der Datei, auch mit Zusätzen und ohne IMDb-Nummer, und zeigt Cover, Laufzeit und Links
- **Welches Bild ist besser?** Zeigt dieselben Bilder beider Fassungen nebeneinander, nennt gemessene Unterschiede und tauscht die Dateien mit einem Klick (`--compare-picture`)
- Liest Aufnahmen vom Receiver (`.ts`, `.rec`, `.trp`), solange sie nicht verschlüsselt gespeichert sind
- Behandelt Empfangsfehler in TV-Aufnahmen: übernehmen, ersetzen oder glätten
- Nimmt sehr kurze Einsätze des Originals zurück oder lässt sie weg
- Erkennt Lieder, die in beiden Fassungen gleich gesungen werden

## Klang

- **Klang auswählen:** 20 Sekunden in mehreren Bearbeitungen, alle gleich laut, Umschalten beim Hören (`--sound-lab`, `--sound-take`)
- **Alten Ton auffrischen** in zwei Stufen, dumpfe Kassetten aufhellen (`--clearer`), übersteuerte Spitzen wiederherstellen
- **Höhen vom Original leihen**, wo auf dem Band oben nur noch Rauschen ist und niemand spricht (`--air`)
- **Kleine Werkzeuge für jede Datei:** Kapitel bearbeiten, Anfang und Ende abschneiden, teilen, verbinden, Clip, Bildübersicht, Ton verschieben, umwandeln und einpassen, Folgen gleich laut machen, Spuren herausziehen und einsetzen, Plakat und Titel, Bildformat, schwarze Balken, Halbbilder, Dateien vergleichen, Gerätecheck, Prüfsummen, Notfall-Kopie (`--tools`, `--tool`). Mit Suche und einer Liste zum Zurücknehmen
- **Finden:** eine Szene nach einem Standbild, stille Stellen, zu schnelle Untertitel; dazu eine kleine Fassung fürs Handy
- **Ton-Werkzeuge:** Aussetzer flicken, dauerhafte Pegelwechsel ausgleichen, defekten Kanal ersetzen, Knackser einzeln, S-Laute zähmen, ein Störgeräusch an einer Stelle lernen und überall mindern, Echo herausrechnen, Nachtmodus als eigene Spur, Tempo, Gleichlauf und Tonhöhe messen, ganze Ordner auf Brummen und Pfeifen hören
- **Mehrere Filme auf einmal:** fertige Filme früherer Versionen nachprüfen und bei Bedarf ohne neue Analyse neu schreiben, Kürzel im Dateinamen über Jahr, Laufzeit und Vorspann auflösen
- **Bild in eigenem Fenster,** etwa auf dem zweiten Bildschirm
- **Untertitel-Werkzeuge:** säubern (Hörgeschädigte, Werbung, Lesefehler), zweisprachig zusammenlegen, Forced herauslösen, umwandeln, Schriften prüfen und einbetten
- **HDR und Kommentare:** HDR10, HLG und Dolby Vision erkennen und als SDR schreiben, Audiokommentare und Hörfassungen am Ton erkennen und kennzeichnen
- **Abläufe:** mehrere Werkzeuge hintereinander, für eine Datei, einen Ordner oder von selbst für jede neue Datei (`--flows`, `--flow`)
- **Spuren ordnen, für ganze Ordner:** Sprachen weglassen, Tonspuren und Untertitel einheitlich benennen (auch Atmos, DTS:X, Forced, SDH), eigene Sprache nach vorn, doppelte Spuren und Werbetexte entfernen, mit Vorschau (`--sort-tracks`). Auf Wunsch ist keine Spur Standard, dann gilt die Einstellung des Players (`--no-default`). Ändern sich beim Ersetzen nur Namen, Sprachen und Kennzeichen, dauert das je Datei einen Augenblick, der Film wird nicht neu geschrieben
- **Tonspur auffrischen, ganz ohne Anpassen:** Brummen, Pfeifton, Knackser, übersteuerte Spitzen und Rauschen in einem beliebigen Film oder einer Tondatei, auch nur in einem Abschnitt und mit eigenen Störtönen (`--refresh-sound`). Vorher eine Hörprobe, auch von dem, was entfernt wurde
- **Einzelne Fehler beheben:** Netzbrummen, dauernde Pfeiftöne, Knackser und schiefe Balance, jeweils nur wenn messbar (`--fix-hum`, `--fix-clicks`, `--fix-balance`)
- **Leiernden Ton glätten** am Originalton, ohne reine Sprachstellen anzufassen (`--steady`)
- Prüft an gemeinsamer Musik, ob die Tonhöhe stimmt
- Gleicht einen schiefen Tonkopf aus
- Hebt leise Dialoge an, für den Abend auch mit zurückgenommenen lauten Stellen
- Macht die ganze Spur so laut wie das Original, bringt sie auf −23 LUFS oder so weit, wie es ohne Übersteuern geht
- **5.1 für die Synchronfassung:** Raumklang vom Original, Stimmen aus der Stereo-Spur, ohne KI (`--surround`, `--voices`)

## Kontrolle vor dem Schreiben

- **Alles im Editor:** Die Liste „Stellen“ führt durch das, was unsicher ist, auf Wunsch das Wichtige zuerst und gleiche Befunde auf einmal
- **Splitscreen:** Im Editor laufen beide Fassungen nebeneinander, solange du willst, auch im eigenen Fenster (Knopf in der Leiste oder Taste B)
- Beide Bilder laufen nebeneinander mit dem neuen Ton, in Stereo und voller Güte
- Fragt nur nach, wo es sich lohnt. Kurze und unsichere Stellen zeigt es auf Wunsch
- **Einfach oder Profi:** „Einfach“ zeigt nur Film wählen, Ergebnis, Nacharbeit und Export, „Profi“ alles. Die Einstellungen stehen in beiden, zugeklappt mit dem gewählten Profil. Umschalten geht jederzeit oben rechts
- **Editor:** Bild, gewähltes Stück mit Wellenform und Anzeigen und alle Spuren auf einem Schirm, das Ergebnis in Farben, dazu was an den Originalstellen gesagt wird, Schere, Kleben und Fades mit formbarem Verlauf, Schnitte ziehen, Ton verschieben, Stücke dehnen, wiederholen, kopieren und dazumischen, Grundrauschen unterlegen, Pegelsprünge um den gemessenen Wert angleichen, zu einer Zeit springen, Zoom auf Tasten, Lautstärke als Kurve zeichnen, alles mit Tasten, die du selbst festlegen kannst
- **Mit der Maus:** Stück anklicken und seine Wellenform ziehen verschiebt den Ton, Kanten ziehen verlegt den Schnitt. Jede Änderung ist sofort zu sehen und zu hören. Der ganze Film liegt als Leiste darunter
- **Nichts geht verloren:** Analyse und jede Änderung liegen sofort auf der Platte. Nach Abbruch, Absturz oder Neustart geht der Film ohne Wartezeit wieder im Editor auf
- **Original ohne Stimme:** eingesetzte Stücke behalten Musik und Geräusche (`--calm-inserts`)
- **Zeitleiste:** Bilder und Ton beider Fassungen untereinander, hineinzoomen, mit der rechten Maustaste je Stück Synchronton, Original oder Stille wählen, je Bereich Quelle und Lautstärke ändern. Die Lautstärke eingesetzter Stellen lässt sich als Linie ziehen
- **Belege:** Grün bestätigen gemeinsame Geräusche oder das Bild den Ton, gelb bleibt zum Anhören, mit einem Knopf zur nächsten Stelle. Auch beim fertigen Film und für ältere Filme (`--evidence`)
- **Teilstück löschen und Blöcke verschieben:** Entf nimmt nur den Ton eines Stücks weg. „Verschieben“ zieht einen Block im Ergebnis an eine andere Stelle, er rastet an Kanten ein und behält Lautstärke und Blenden
- **Gesagtes suchen:** unter „Andere Stelle suchen“ ein Wort oder einen Satz eintippen und sehen, wo die Synchronfassung es sagt. So lässt sich ein fehlender Satz aus vorhandenen Wörtern setzen.
- **Plötzlich lauter oder leiser:** Springt die Lautstärke der neuen Spur mitten im Stück um 8 dB und mehr, das Original aber nicht, steht die Stelle in der Liste. Springt sie später zurück, gleicht ein Klick das Stück dazwischen an. Von selbst ändert sich nichts.
- **Sätze und Übergänge als Listen,** anfangs nur die auffälligen. Ein Klick springt in der Zeitleiste hin und spielt die Stelle
- **Bild auf dem zweiten Bildschirm:** im eigenen Fenster, in höherer Auflösung, mit den Untertiteln und eigener Bedienleiste, auch im Vollbild (Doppelklick). Alle Tasten des Editors gelten dort, der Platz im Editor geht an die Regler
- **Lücken schließen:** Kante bis ans andere Ende der Lücke ziehen, sie rastet dort ein, oder an der Lücke „Davor verlängern“ und „Danach früher beginnen“
- **Nach dem Ton oder nach dem Bild:** Läuft in einer der Quellen der Ton neben ihrem eigenen Bild, zeigt der Editor die Stellen. Ein Klick entscheidet, wonach sich die neue Spur dort richtet (`--follow-picture` für alle). „Wer hat recht? Ansehen“ zeigt dazu die Bilder beider Dateien um einen deutlichen Schlag
- **Mehrere Blöcke zusammen verschieben:** mit Cmd oder Strg wählen, dann mit „Verschieben“ ziehen oder unter „Versatz“ gemeinsam rücken
- **Mehrere Blöcke wählen und herausschneiden:** Cmd oder Strg und Klick nimmt Blöcke dazu. „Herausschneiden“ oder Umschalt und Entf nimmt Bild und Ton ganz aus dem Film, etwa Intro oder Werbung. Ohne Neukodieren, erst beim Schreiben, bis dahin jederzeit rückgängig (`--cut-out 0:00-0:45`)
- **Vorher und nachher:** Taste A gedrückt halten, und dieselbe Stelle klingt wie vor der letzten Änderung. Loslassen führt zurück
- **Halbes Tempo:** Taste J. So ist leichter zu sehen, ob Lippen und Schläge zum Ton passen. Die Stimmen bleiben gleich hoch
- **Schnitt holen:** Dort anhalten, wo er sitzen soll, und I drücken. Der nächstgelegene Schnitt, der in der Zeitleiste zu sehen ist, springt genau dorthin
- **Pegelanzeige** neben dem Bild: links und rechts, mit Spitzenwert, für Ergebnis, Original oder Synchronfassung
- **Ab hier abspielen:** läuft im Editor ab jeder Stelle ohne Pausen durch, die Zeitleiste läuft mit. Die Leertaste startet und hält an. Nach einer Änderung bleibt der Film stehen, auf Wunsch spielt er sie gleich an
- **Problem melden:** packt Stelle, Beschreibung, Projekt und Protokoll in eine ZIP, ohne Ordner und Benutzernamen, auf Wunsch auch ohne Filmnamen. Verschickt wird nichts
- **Untertitel schreiben und ändern:** beginnt mit den Stellen im Originalton, den Untertiteln des Films, einer SRT-Datei oder leer. Text in der Liste, Zeiten mit der Maus auf der Zeitleiste, mit Lesetempo. Kommt als eigene Spur in den Film, auf Wunsch auch als SRT
- **Hier stimmt’s nicht:** Klingt eine Stelle versetzt, genügt ein Knopf oder die Taste H. DubSplice misst dort Geräusche, Sprechrhythmus und Bild neu und schlägt bis zu drei Lagen vor, jede mit Anfang und Ende. Vorher und nachher lassen sich gleich vergleichen (`--spot`)
- **Satzliste:** jeder Satz mit Zustand und Text, verschieben per Knopf. Sätze lassen sich auch von Hand zuordnen
- Alle Übergänge nacheinander anhören, gleichartige Stellen auf einmal entscheiden, Lesezeichen setzen
- Jede Änderung einzeln zurücknehmen. Antworten bleiben im Projekt, Gewohnheiten gelten für die nächsten Folgen
- **Schließen und weiter bearbeiten:** Ein Film im Editor lässt sich jederzeit schließen. Unter „Aufträge“ geht es genau dort weiter, mit jeder Änderung, Lesezeichen und Rückgängig. Wartet ein anderer Film, beginnt der
- Kapitel benennen

## Ausgabe

- **Ton unverändert übernehmen:** Ist nichts zu schneiden, kommen AC3, E-AC3, DTS und TrueHD ohne Neukodieren in den Film
- **Gestrecktes Bild** erkennen und das Seitenverhältnis berichtigen, ohne neu zu kodieren (`--aspect 4:3`, `--fix-aspect`)
- FLAC, AC3, E-AC3, DTS, AAC, Opus, MP3 oder WAV (16 oder 24 Bit) in Stereo, 5.1 oder 7.1, oder eine fertige MKV oder MP4
- AC3, E-AC3 und DTS bleiben unverändert, wenn nichts geschnitten werden muss
- Tonspuren und Untertitel wählen, ordnen, benennen und kennzeichnen, Kanäle umsortieren
- Format passend zum Gerät: Fernseher, Computer oder Handy (`--device`)
- Kapitel an Szenenwechseln, wenn die Quelle keine hat
- Trailer vor dem Film abschneiden
- Liest die fertige Datei noch einmal ein und prüft Spuren, Länge, Synchronität und Zeitstempel
- Ordner „Titel (Jahr)“, Prüfsummen, NFO und Plakat für Medienserver (`--media-files`), Manifest mit der Begründung zu jedem Stück der Spur
- Einstellungen als Profil speichern und vergleichen (`--profiles`). „Standard“ holt die Grundwerte zurück, Abweichungen davon sind gekennzeichnet

## Fertige Filme

- **Filmkarte:** Plakat, Note, Regie, Darsteller und Inhalt, daneben Datei, Bild- und Tonquelle. Links zu TMDB, IMDb, OFDb, Synchronkartei, Schnittberichte, DVDCompare, Blu-ray.com, Videotapes und eigenen Seiten, jede Gruppe ausblendbar
- Als Liste oder Plakatwand, mit Suche, Notizen und Ordnen nach Note, Genre oder Jahrzehnt
- **Zeitleiste zum Anklicken** mit Vorschaubild. Ein Knopf spielt nur die Stellen im Originalton, ein anderer alle offenen Stellen
- **Beim Anhören korrigieren:** Ton einer Szene verschieben oder Originalton wählen, vormerken, alles zusammen einbauen
- Schleife, Zeitlupe, einzelne Kanäle, Spektrogramm, beide Fassungen nebeneinander oder mit Schieber übereinander
- Weiterschauen, wo man aufgehört hat, und Lesezeichen mit Notiz
- **Nie schlechter:** Rechnest du einen Film neu, vergleicht der Dub Doctor beide, und die bessere bleibt (abschaltbar, `--always-new`)
- **Frühere Schnittpläne** ansehen und zurückholen (`--plans`, `--plan-take`)
- Einzelne Stellen ohne neue Analyse mit Originalton füllen (`--fill`)
- **Mehrere Sprachen** nacheinander in denselben Film, oder denselben Film mit besserer Referenz neu aufbauen (`--new-ref`)
- **Aus der Liste entfernen**, einzeln oder mehrere per Haken. Auch das Protokoll dazu wird vergessen, die Dateien bleiben (`--forget`)
- Verschieben samt Bericht und Projekt, verschobene wiederfinden (`--history`, `--move-film`, `--find-moved`, `--take-over`, `--note`)

## Dub Doctor und Berichte

- **Eigener Dub:** Ein Haken genügt, dann zeigt der Dub Doctor nur die Stellen und vergibt keine Note (`--doctor FILM --own`)
- **Doppelte Silben:** Findet Stellen, an denen ein kurzes Stück Sprache zweimal läuft, in jedem fertigen Film
- **Weit verschobener Ton:** Findet Stücke, die bis zu 30 Sekunden falsch liegen, und nennt, wie viel vom Film überhaupt messbar war
- **Benotet jeden fertigen Film**, auch aus anderen Programmen: Synchronität, Vollständigkeit, Klang, Übergänge und Lautstärke (`--doctor`)
- Nennt Stellen zum Nachhören statt Urteile. Gewertet wird, was man beim Ansehen merkt, die Grenze lässt sich einstellen (`--tolerance`). Was du als „Kein Fehler“ abhakst, zählt nicht mehr mit
- Findet Versatz, Aussetzer, fehlende Sätze, fremde Sprachen, Lautstärkesprünge und Knackser und sagt, woran es liegt und was zu tun ist
- **Beheben** richtet die Synchronspur am Originalton neu aus (`--repair`)
- Benennt Bildstörungen: durchlaufendes Bild, Standbild, Schwarzbild, Klötzchen, hochgerechnete Auflösung
- Merkt sich Stand und Notiz zu jedem Befund und zeigt beim nächsten Prüfen, was neu und was behoben ist
- Vergleicht zwei Fassungen, auf Wunsch blind (`--against`, `--compare`)
- **Alle Lücken in einem Durchgang:** Vorschlag ansehen, übernehmen, weiter zur nächsten. Vorher und nachher laufen auf Wunsch direkt nacheinander, alles auch mit der Tastatur
- **Vom Befund an die Stelle:** Ein Klick öffnet den Schnittplan ohne neue Analyse, die Lücke ist gewählt, Vorschläge für den Synchronton stehen bereit
- **Dein eigener Dub gegen den Vorschlag:** zeigt nur, wo beide abweichen, und spielt sie nacheinander vor, ohne Urteil (`--compare --own`)
- **Rechtsklick im Finder oder Explorer:** „Mit DubSplice prüfen“, einzuschalten unter „Einstellungen“, „Allgemein“ (`--context-menu on`)
- **Bericht** mit Ergebnis, Note und Hörprobe am Befund, auch auf Englisch (`--english-report`). Übersicht aller Filme auf einer Seite (`--overview`)
- **Gleich laut wie das Original:** Ist die neue Spur mindestens 4 dB leiser oder lauter, gleicht ein Klick beim fertigen Film das an, ohne neue Analyse (`--match-level`)
- **Fehlende Szenen:** Hat die andere Fassung ganze Szenen, die deinem Film fehlen, steht das mit Länge und Stelle beim fertigen Film. „Ansehen“ zeigt jede mit Bild, von dort geht es zur Langfassung
- **Schnittbericht** mit Standbildern: Was fehlt, was ist zusätzlich? (`--cut-report`)
- **Mitschrift** von Original und Synchronfassung nebeneinander (`--transcript`)
- Die Datei von innen: Datenrate, Bilddauer, Verpackung (`--inside`). Hängende MKV reparieren
- **Prüfsatz:** rechnet schwierige Filme nach jeder Änderung am Programm nach und meldet, wenn einer schlechter wird (`--proof-set`, `--golden`)

## Bild und Schnitt umbauen

- **Bild nach dem Schnitt der Synchronfassung:** Der Synchronton läuft unverändert durch, das bessere Bild wird passend dazu neu zusammengesetzt. Vorher sagt DubSplice, wie viel davon das wäre (`--recut`, mit `--check` nur nachsehen)
- **Ist aller Synchronton im Film?** Eine Zeile beim fertigen Film sagt es und führt zu den Szenen, die übrig sind
- **Langfassung (Composite):** Szenen aus der anderen Fassung samt Bild und Ton einsetzen, vorher jede Szene ansehen und auswählen (`--long-cut`, `--list`, `--pick`). Was der Film schon zeigt, auch spiegelverkehrt oder nur mit anderem Ton, ist nicht angehakt, oder als eigene Datei (`--scenes-only`)
- **Kurzfassung** ohne das, was im Original läuft. Jede Stelle lässt sich vorher ansehen und abwählen (`--short-cut`, `--list`, `--pick`)
- **Langfassung als Projekt** für DaVinci Resolve, Premiere Pro und Shotcut: Szenen an ihrem Platz, beide Filme ganz dabei (`--long-cut --project`)
- **Titel der Synchronfassung übernehmen:** findet Titel und Einblendungen, die nur sie übersetzt zeigt, und setzt dort nach deiner Wahl ihr Bild ein (`--titles`)
- **DVD-Bild bleibt, wie es ist:** Auch bei MPEG-2 werden nur eingesetzte Szenen und wenige Bilder an den Schnitten neu kodiert
- **Bild bleibt unverändert:** Bei Langfassung, Kurzfassung und Werbung werden nur die eingesetzten Szenen und wenige Bilder an den Schnitten neu kodiert, der übrige Film wird übernommen. Das geht bei H.264 und H.265 mit fester Bildrate, sonst wird wie bisher alles neu kodiert (`--full` erzwingt das)
- **HDR und 10 Bit bleiben:** Lang- und Kurzfassung behalten Farbtiefe, Farbangaben und HDR10. Szenen aus einer SDR-Fassung werden auf den Kontrastumfang des Films umgerechnet, und umgekehrt
- **Übergänge einstellen:** Bei Langfassung, Kurzfassung und Werbung zeigt „Übergang einstellen“ die letzten Bilder davor und die ersten danach. Verschoben wird bildweise, der Übergang lässt sich gleich abspielen (`--shift`, bei Werbung `--exact`)
- **Gestörtes Bild** durch das der anderen Fassung ersetzen (`--mend-picture`)

## Untertitel

- **Gestaltete Untertitel (ASS):** Kommen sie aus der anderen Fassung, bleiben Farben, Plätze und Schriften erhalten, auch bei anderem Schnitt. Für Fernseher, die das nicht zeigen, auf Wunsch als einfacher Text (`--plain-subs`)
- **Forced-Untertitel ergänzen:** Hat der fertige Film schon welche, auch als Bilder (PGS, VobSub), bleiben ihre Zeilen, und nur die fehlenden für Stellen im Original kommen dazu. Das Ergebnis ist eine SRT neben dem Film (`--gap-subs`)
- **Versteckte Untertitel (Closed Captions):** Amerikanische DVDs und Sendungen tragen oft englische Untertitel im Bild, die in keiner Spurliste stehen. Für Stellen im Original nutzt DubSplice sie vor der Spracherkennung, auch aus dem fertigen Film.
- **Videotext:** Untertitel aus dem Videotext einer TV-Aufnahme erscheinen wie jede andere Untertitelspur und wandern angepasst in den Film. Beim Sender hieß die Seite meist 150, 149 oder 777.
- Für Stellen, die im Original laufen, auch nachträglich, auf Wunsch übersetzt, offline oder mit DeepL oder DeepSeek und eigenem Schlüssel (`--gap-subs`)
- **Direkt beim fertigen Film angeboten:** Laufen Szenen im Original, steht es dort, ein Klick erstellt die Untertitel
- Für jeden fertigen Dub, auch von Hand gemacht: findet die Stellen mit Originalton und schreibt dafür übersetzte Untertitel (`--gap-subs FILM`)
- Durchsehen und verbessern: Bild, Originalsatz und Übersetzung nebeneinander, das Original zum Anhören. In der Kommandozeile öffnest du die SRT-Datei in jedem Texteditor
- Aus der Synchronspur mitschreiben
- Untertitel und Kapitel der anzupassenden Fassung auf die neue Länge übertragen
- **Beliebig viele eigene Untertitel** zugleich mit anpassen: komplett, Forced oder SDH, in mehreren Sprachen, als SRT, ASS, VTT, SUP oder IDX mit SUB (`--adj-subs-file`, mehrfach)
- Fremde SRT-Dateien am Sprechrhythmus ausrichten und prüfen, auch bei anderem Schnitt (`--sync-subs`)
- **Nur Untertitel aus einer anders geschnittenen Fassung anpassen**, ohne Ton zu schreiben, auch Bild-Untertitel (`--tool submove`), auf Wunsch für eine ganze Staffel (`--tool subseason`)
- Bild-Untertitel von DVD und Blu-ray in Text umwandeln, unter Mac und Windows ohne Zusatzprogramm (`--read-subs`, `--subs-to-text`)
- Übersetzte Schilder und Briefe aus dem Bild ablesen (`--sign-subs`)

## Titel und Dateinamen

- Erkennt Kürzel wie `Di89Wo.avi` und schlägt den Film nach: in der Filmliste von IMDb auf dem eigenen Rechner (`--imdb-get`, nur für private Nutzung), sonst bei Wikidata, Wikipedia und TMDB
- **Aus dem Film lesen:** Verrät der Name nichts, liest DubSplice Vor- und Abspann und sucht den Film, in dem mehrere der Namen zusammen vorkommen (`--read-title`). Braucht einen eigenen, kostenlosen TMDB-Schlüssel
- Benennt Originaldateien einzeln oder ordnerweise um, mit einzeln wählbaren Angaben samt Gruppennamen oder eigener Vorlage, und macht es rückgängig (`--tidy-name`, `--tidy-folder`, `--parts`, `--template`, `--untidy-name`)
- Hört auf Wunsch hinein, ob die genannte Sprache stimmt (`--listen`)
- Bildet Namen nach den „DL / Multi Audio Release Rules“

## Sammlung

- **Filmbestand:** merkt sich Filme aus vielen Ordnern und Festplatten und schlägt vor, welche zwei zusammengehören, auch bei verschiedenen Namen (`--stock-read`, `--stock-pairs`, `--stock-list`, `--stock-versions`)
- **Auswertungen:** Filme ohne Ton in deiner Sprache, fehlende Folgen und Teile von Filmreihen, wo sich Neurechnen lohnt (`--stock-advice`, `--stock-hide`)
- **Neue Filme** auf Wunsch von selbst anhören und schwache Tonspuren melden
- Welche Tonquelle passt zu welchem Film? (`--fit-matrix`) Welche Folge fällt aus der Reihe? (`--doctor-folder`)
- Satz oder Tonstück in der ganzen Sammlung finden (`--find-text`, `--find-sound`), dieselbe Synchronfassung oder denselben Film wiedererkennen (`--same-dub`, `--same-films`)
- Beschädigte, veränderte und doppelte Dateien melden (`--archive`, `--spot-check`), auch ohne Laufwerk durchsuchen (`--catalog`)
- **Folgen benennen:** Folgentitel nachschlagen und auf Wunsch in „Serie (Jahr)/Season 01“ legen, wie es Plex, Jellyfin, Emby und Kodi erwarten (`--tidy-folder --seasons`)
- **Aufräumen:** zeigen, wofür der Platz draufgeht, nicht mehr gebrauchte Quellen und überholte Fassungen nennen, Filme in Ordner legen, Suchliste fehlender Tonquellen (`--unneeded`, `--needed-by`, `--sort-folder`, `--wishlist`). Immer in den Papierkorb, nie endgültig
- **Quellen auslagern:** gebrauchte Quellen auf eine andere Platte verschieben, jede Kopie wird vorher geprüft. Projekte finden sie dort weiter (`--offload`)

## Aufträge und Automatik

- **DVDs auslesen:** alle Titel vieler DVDs, Blu-rays und ISO-Dateien mit Bild, Laufzeit, Größe und Spuren sehen und die gewählten mit den gewünschten Sprachen verlustfrei als MKV schreiben, ohne Kopierschutz (`--discs`)
- **Ganze Staffel:** alle Folgen von DVD oder Blu-ray in einem Zug auslesen, am Ton der richtigen Folge zuordnen und einreihen. Die Reihenfolge auf der DVD spielt keine Rolle (`--season`)
- Warteschlange mit geschätzter Fertig-Uhrzeit, Reihenfolge durch Ziehen, Pause und Höchstdauer
- Ganze Ordner zuordnen, Ordner überwachen (Browser), sichere Paare über Nacht (`--stock-run`)
- Nur nachts, nur am Strom oder mit halber Kraft rechnen
- **Grafikkarte testen:** Rechnet sie wirklich, wie schnell und richtig? (`--gpu-test`)
- Meldungen im Browser, auf dem Handy (ntfy) oder an eine eigene Adresse. Jellyfin, Emby und Plex lesen neu ein
- Merkt sich Messungen und unfertige Aufträge, öffnet gespeicherte Filme dadurch in wenigen Sekunden, wiederholt nach kurzen Störungen des Netzlaufwerks
- Hält die Filmordner übersichtlich: Projektdatei, Bericht und Hörproben liegen im Unterordner „DubSplice“, ältere Filme räumt „Gruppieren“ um (`--group-folder`)
- Auf Server und NAS mit Docker, siehe [Installation](README.md#server-und-nas)

## Weitergeben

Beim fertigen Film unter „Export“.

- **Direkt ins Schnittprogramm:** Bei „Wie fertigstellen?“ auf „Für mein Schnittprogramm“ stellen. DubSplice findet die Schnitte und legt einen Ordner mit Bild, Tonstücken, einem Projekt und einer Prüfliste an. Kontrolle, Editor und fertiger Film entfallen, die Wahl bleibt (`--cutter shotcut`)
- **Paket fürs Tonstudio:** Bild, Originalton und jedes Stück der Synchronfassung einzeln, mit Projekt für DaVinci Resolve, Premiere Pro, Shotcut, Nuendo und Cubase (ab 14), Studio One, Bitwig, Reaper und Samplitude. Für Shotcut zusätzlich ein Projekt mit nur einer Tonspur, auf der alle Stücke hintereinander liegen. Für Magix Video deluxe und andere sind alle Dateien gleich lang (`--studio`)
- **Prüfliste im Schnittprogramm:** Öffnest du das Projekt aus dem Paket, stehen die offenen Stellen nummeriert auf der Zeitleiste, mit Hinweis. Abgehaktes fehlt
- **Marker** für Audacity, DaVinci Resolve und LosslessCut oder als Tabelle
- **Wo fehlt die Synchronfassung?** Alle Stellen mit Zeit, Länge und ob dort gesprochen wird (`--missing`)
- **Zwei Ergebnisse vergleichen:** nur die Unterschiede hören (`--compare-results`). Nach dem Neurechnen steht von selbst da, was anders ist
- **Fehlende Quellen:** nennt das Laufwerk, das angeschlossen werden muss, und findet verschobene und umbenannte Dateien (`--missing-sources`, `--find-moved`)
- **Fertige Filme nachprüfen:** findet, wo eine frühere Version Synchronton weggelassen oder das Original zu laut eingesetzt hat, und schreibt den Film ohne neue Analyse daneben (`--tool review`)
- **Antworten auswerten:** Welche Vorschläge in der Kontrolle wurden übernommen, welche geändert? (`--tool lessons`)
- **Zuordnung weitergeben:** nur die Zeiten, ohne Namen und Ton. Wer dieselben zwei Fassungen hat, spart sich die Analyse (`--share-times`, `--use-times`)
- **Projekt zum Einschicken:** ganzer Schnittplan mit Prüfpunkten und Antworten, ohne Ordner, Dateinamen, Titel und Sätze aus dem Film (`--share-project`)
- **Sammelbericht für Tester:** Notizen, Befunde und Projekt in einer Datei, ohne Namen, Ton und Bild (`--tester-report`)
- Befunde mit kurzen Ausschnitten als ZIP, ohne Benutzername und Ordner
- Eine Stelle melden, nur mit Zahlen und eigenem Text (`--report-spot`)
- Testende mit Zugangscode schicken Berichte und Wünsche aus dem Programm und sehen vorher, was verschickt wird (`--send-report`, `--wish`)

## KI-Programme befragen lassen (MCP)

Programme, die das Model Context Protocol sprechen, können DubSplice befragen: „Welche fertigen Filme sind am schwächsten und warum?“, „Was ist bei 0:18:20 los?“ Den Eintrag für die Einstellungen des KI-Programms gibt DubSplice aus:

```bash
.venv/bin/python DubSplice.pyw --mcp --config
```

- **Nur lesen:** Bestand, Verlauf, Befunde, einzelne Stellen und der Dub Doctor. Anpassen, löschen oder verschieben kann die KI nicht
- **Vorschläge entscheidest du:** Sie warten unter „Aufträge“, „Fertig“. Nimmst du einen an, entsteht der neue Film neben dem bisherigen
- **Datenschutz:** DubSplice schickt selbst nichts ins Netz. Was das KI-Programm abfragt, etwa Filmtitel, Pfade, Befunde, Notizen, Mitschriften und auf Wunsch Standbilder, geht aber an dessen Anbieter, wenn das Modell nicht auf deinem Rechner läuft. Dein Benutzerordner erscheint nur als `~`
