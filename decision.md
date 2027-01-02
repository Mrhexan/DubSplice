# Entscheidungen

Hier steht, warum DubSplice so gebaut ist. Neue Einträge kommen ans Ende. Wird eine Entscheidung geändert, bleibt die alte stehen und bekommt den Vermerk **Ersetzt durch Nr. …**. Wie gearbeitet wird, steht in [agent.md](agent.md).

Aufbau: **Lage** (was war das Problem), **Entscheidung**, **Preis** (was wir dafür in Kauf nehmen).

## Grundlagen

### 1. Ein Kern für alle Oberflächen
24.12.2026
- **Lage:** App, Browser und Kommandozeile sollen dasselbe Ergebnis liefern.
- **Entscheidung:** Alles läuft über `pipeline.run_job`. Oberflächen sammeln nur Einstellungen und zeigen Ergebnisse.
- **Preis:** Jede neue Einstellung muss an mehreren Stellen eingetragen werden.

### 2. ffmpeg und numpy, sonst nichts
24.12.2026
- **Lage:** Die Einrichtung soll mit einem Doppelklick gelingen, auf Mac und Windows.
- **Entscheidung:** Medien liest und schreibt ausschließlich ffmpeg, gerechnet wird mit numpy. Kein scipy, kein MKVToolNix.
- **Preis:** Einiges ist selbst geschrieben, zum Beispiel die Prüfung der Verzahnung in `filecheck.py`.

### 3. Browser-Oberfläche ohne Framework und nur für den eigenen Rechner
24.12.2026
- **Lage:** Filme sind groß und privat, eine Cloud kommt nicht in Frage.
- **Entscheidung:** Ein kleiner Server aus der Standardbibliothek, nur unter `127.0.0.1` erreichbar und mit Schlüssel. HTML, CSS und JavaScript ohne Build-Schritt.
- **Preis:** Kein Zugriff von anderen Geräten. Die Timeline mit Player gibt es nur in der App.

### 4. Erst prüfen, dann an den Platz legen
24.12.2026
- **Lage:** Ein Abbruch beim Zusammenfügen konnte eine vorhandene Datei zerstören.
- **Entscheidung:** Alles entsteht in einem Zwischenordner. Die fertige Datei wird neu eingelesen und kontrolliert, erst dann ersetzt sie eine ältere.
- **Preis:** Vorübergehend etwa doppelter Speicherbedarf.

## Zuordnen

### 5. Das Bild entscheidet über Schnitte, der Ton über die genaue Lage
24.12.2026
- **Lage:** Reine Tonsuche fand Schnitte, wo keine waren. Reine Bildsuche ist nur auf ein Einzelbild genau, und in alten Aufnahmen liegt der Ton gegen das eigene Bild versetzt.
- **Entscheidung:** Das Bild sagt, *ob* geschnitten wurde, der Ton, *wo genau* er liegt. Widersprechen sie sich bei einem kurzen Stück, entscheidet der Ton zwischen dem eigenen Versatz und dem der Nachbarn (`_ask_neighbours`).
- **Preis:** Ohne gemeinsame Geräusche und ohne brauchbares Bild bleibt die Lage unsicher. Das wird gemeldet.

### 6. Kein Treffer zählt allein
24.12.2026
- **Lage:** Filmmusik wiederholt sich. Einzelne sehr gute Treffer lagen am falschen Ort.
- **Entscheidung:** Jede Messung braucht eine zweite, unabhängige Bestätigung. Überlappende Fenster gelten nicht als unabhängig. Wo möglich, wird zwischen bekannten Werten entschieden statt frei gesucht.
- **Preis:** Manche richtige Stelle bleibt unbestätigt und wird vorsichtig behandelt.

### 7. Verlorenen Ton aus der Datei lesen statt schätzen
24.12.2026
- **Lage:** Eine VHS-Digitalisierung verlor über den Film verteilt 33 Sekunden Ton. Nach dem Bild ausgerichtet, lag die Spur bis zu 29 Sekunden falsch.
- **Entscheidung:** Aufnahmeprogramme hinterlassen in AVI-Dateien leere Ton-Blöcke. Diese werden an ihren Platz zurückgesetzt, danach läuft alles normal. Nur ohne solche Marken wird der Verlauf am Ton gemessen, mit dem Wissen, dass der Versatz dabei nur in eine Richtung wandern kann.
- **Preis:** Zwei Wege für dasselbe Problem. Die Messung lag im Vergleich zu 97 % innerhalb von 0,15 s richtig und bleibt deshalb die Reserve.

### 8. Originalton nur, wenn wirklich etwas fehlt
24.12.2026
- **Lage:** Der Benutzer will die Synchronfassung hören, nicht einen Wechsel der Sprache.
- **Entscheidung:** Vor dem Einsetzen wird in der ersten und dann in der zweiten Fassung nachgesucht. Lücken bis 0,2 s werden mit der eigenen Spur überbrückt. Stille gibt es nur, wo auch die Referenz still ist. Läuft eine Fassung bei gleichem Versatz durch, bleibt sie, auch wenn ihr Bild gestört ist.
- **Preis:** Im Zweifel bleibt Ton stehen, der vielleicht nicht ganz passt. Solche Stellen nennt die Diagnose.

## Ton

### 9. Nichts darf den Ton verschieben
24.12.2026
- **Lage:** Der Entrauscher von ffmpeg verschob den Ton um 25 ms.
- **Entscheidung:** `restore.py` hat ein eigenes Verfahren ohne Versatz, `match.py` arbeitet mit symmetrischen Filtern. Tests prüfen das auf den Tonwert genau.
- **Preis:** Eigener Code für etwas, das es fertig gäbe.

### 10. Kopieren statt neu kodieren, wenn nichts zu schneiden ist
24.12.2026
- **Lage:** Jedes Neukodieren kostet Qualität.
- **Entscheidung:** Gibt es nur einen Versatz und keine Änderung am Ton, werden die Pakete unverändert übernommen, und nur ihr Zeitstempel ändert sich.
- **Preis:** Nur für AC3, E-AC3 und DTS und nur in MKV. Schwankt der Versatz um mehr als 10 ms, wird neu kodiert.

### 11. Lauter ja, übersteuern nein
24.12.2026
- **Lage:** Synchronspuren sind oft viel leiser als das Original.
- **Entscheidung:** Die Lautheit wird nach EBU R128 gemessen. Seit dem 25.12.2026 fängt ein Limiter seltene Spitzen ab (höchstens 0,4 % der Spur, bis 8 dB). Die Verstärkung wird vorab für die ganze Spur berechnet und sinkt schon vor einer Spitze. Wird das Ziel trotzdem nicht erreicht, steht es in der Diagnose.
- **Preis:** Die lautesten Momente verlieren etwas Wucht. „So laut wie möglich“ kommt weiter ohne Limiter aus.

### 12. Eingesetzte Stücke klingen wie ihre Umgebung
25.12.2026
- **Lage:** Auch bei gleicher Lautstärke fällt ein Stück durch seine Klangfarbe auf.
- **Entscheidung:** Der Unterschied wird an gemeinsamen Szenen gelernt, als Median über viele Stellen. Angewendet wird nur, was zwei unabhängige Hälften bestätigen. Ein erster Versuch mit Mittelwerten machte einen Film schlechter.
- **Preis:** Kleine Unterschiede bleiben bestehen. Hall wird nicht angeglichen.

## Prüfen und berichten

### 13. Diagnose statt Warnliste
24.12.2026
- **Lage:** Ein guter Film konnte zwanzig Einzelwarnungen haben. Niemand wusste, was davon wichtig ist.
- **Entscheidung:** `diagnose.py` fasst zusammen: was es ist, woran es liegt, was zu tun ist. Die Ampel folgt daraus. Grün heißt nichts zu tun, Gelb anhören, Rot so nicht verwenden.
- **Preis:** Neue Hinweise müssen dort eingeordnet werden.

### 14. Fehlalarme sind Fehler
24.12.2026
- **Lage:** Von 36 gemeldeten Pegelsprüngen waren 30 keine: Dieselbe Aufnahme lief weiter, nur der Film wurde lauter.
- **Entscheidung:** Gemeldet wird nur, was an guten Filmen praktisch nie vorkommt. Was auch im Originalton steckt, zählt nicht.
- **Preis:** Sehr kleine Mängel bleiben unerwähnt.

### 15. Noten bestehen aus begründeten Abzügen
25.12.2026
- **Lage:** Eine nackte Zahl hilft nicht weiter.
- **Entscheidung:** `quality.py` und `doctor.py` ziehen für jeden Befund Punkte ab und nennen ihn mit Zeit und Folge. Eine schlechte Teilnote lässt sich nicht wegmitteln.
- **Preis:** Die Gewichte sind Ermessenssache. Eine Note ersetzt das Anhören nicht.

### 16. Der Dub Doctor vergleicht mit dem Originalton
25.12.2026
- **Lage:** Ohne Vergleich lässt sich nicht sagen, ob Stille, Knacken oder Lautstärke zum Film gehören.
- **Entscheidung:** Geprüft wird gegen die Originalspur derselben Datei. Fehlt sie, gibt es nur Noten für das, was sich allein messen lässt.
- **Preis:** Filme mit nur einer Tonspur bekommen eine unvollständige Prüfung.

### 17. Der Testclip ist ein echter kleiner Auftrag
24.12.2026
- **Lage:** Eine vereinfachte Vorschau hätte anders geklungen als später der Film.
- **Entscheidung:** Es werden zwei Ausschnitte geschnitten, und der normale Ablauf rechnet darüber, mit allen Einstellungen.
- **Preis:** Etwa eine halbe Minute Wartezeit. Lautstärke-Ziele gelten nur für den Ausschnitt.

### 24. Leere Stellen werden zweimal angehört
25.12.2026
- **Lage:** Die Spracherkennung überhört leise Sätze. Ein einfacher Vergleich meldete deshalb zur Hälfte Sätze, die gar nicht fehlten.
- **Entscheidung:** Jede Stelle ohne Stimme wird einzeln und auf gleichen Pegel gebracht noch einmal geprüft. Erst wenn auch dann niemand spricht, gilt der Satz als fehlend. Whisper bleibt dabei außen vor, es würde Minuten kosten.
- **Preis:** Sätze unter einer Sekunde werden nicht beurteilt. Sprechen andere Figuren zur selben Zeit, bleibt ein fehlender Satz unbemerkt.

### 25. Lieber kurz etwas daneben als ein zerteiltes Wort
25.12.2026
- **Lage:** Das Bild zeigt genau, wo eine Fassung geschnitten ist. Springt der Ton dort um Zehntelsekunden, während jemand spricht, fehlt oder doppelt sich ein Stück Wort.
- **Entscheidung:** Bei Sprüngen bis 0,2 s wandert der Schnitt bis zu 1,5 s weit in die nächste Sprechpause. Größere Sprünge folgen dem Bild oder behalten den ganzen Satz.
- **Preis:** Bis zum neuen Schnitt liegt der Ton um den kleinen Sprung daneben, also höchstens 0,2 s.

### 26. Klang wird in festen Fenstern bewertet
25.12.2026
- **Lage:** Eine Note für den ganzen Film verdeckt, wo es schlecht klingt. Szenengrenzen aus dem Bild sind oft nur wenige Sekunden lang.
- **Entscheidung:** `scenes.py` misst je zehn Sekunden. Gemeldet wird nur, was im Original an derselben Stelle nicht auch so ist. Eine zweite Fassung ersetzt nur ab 30 Sekunden, ab 25 Punkten Vorsprung und nur, wenn die erste dort schlecht ist.
- **Preis:** Kurze Störungen fallen im Fenster nicht auf.

## Tests

### 18. Künstliche Filme mit bekannter Wahrheit, dann echte
24.12.2026
- **Lage:** An echten Filmen kennt niemand den richtigen Versatz, künstliche verhalten sich zu brav.
- **Entscheidung:** Tests erzeugen Filme mit eingebauten Fehlern und prüfen, ob sie gefunden werden. Schwellen werden zusätzlich an echten Filmen geeicht. Verwendet wird `unittest`, damit nichts installiert werden muss.
- **Preis:** Die Tests rechnen einige Minuten. Echte Filme können aus rechtlichen Gründen nicht beiliegen.

## Projekt

### 19. Nur ungeschützte Quellen
24.12.2026
- **Entscheidung:** DVD-Ordner werden gelesen, verschlüsselte erkannt und abgelehnt. DubSplice umgeht keinen Kopierschutz.

### 20. Dateinamen erfinden nichts
24.12.2026
- **Lage:** Namen nach den „DL / Multi Audio Release Rules“ enthalten Angaben zu Quelle und Synchronfassung.
- **Entscheidung:** Was nicht belegt ist, fehlt im Namen und heißt in der NFO „unknown“.

### 21. Eigener Fork, klar gekennzeichnet
24.12.2026
- **Lage:** Die GPL verlangt, dass veränderte Fassungen als solche erkennbar sind.
- **Entscheidung:** README und Fehlermeldungen von Benutzern gehören in dieses Repository, das Original wird genannt. Von dort wird nur abgeholt.
- **Preis:** Der Update-Hinweis im Programm bezieht sich noch auf das Original.

### 22. Öffentlich, aber nichts Persönliches
24.12.2026
- **Lage:** Jeder Commit wird sofort hochgeladen.
- **Entscheidung:** Zwei Kontrollen vor Commit und Hochladen stoppen Filme, Protokolle und persönliche Angaben. Die gesuchten Wörter werden auf dem jeweiligen Rechner abgefragt und stehen nicht im Projekt.
- **Preis:** Gelegentlich muss ein Muster nachgebessert werden. Text in Bildern erkennt die Sperre nicht.

### 23. Eine Ideenliste als Quelle, die Webseite entsteht daraus
24.12.2026
- **Entscheidung:** Gepflegt wird nur `movie-dub-feature-audit.md`. Die HTML-Seite wird bei jedem Commit erzeugt. Ein Status gilt erst, wenn er am Code belegt ist.

### 27. Filme zuordnen: Der Ton entscheidet, nicht der Name
25.12.2026
- **Lage:** Deutsche Titel heißen oft ganz anders, Aufnahmen tragen Kürzel wie „Sta94Vo“.
- **Entscheidung:** Länge und Jahr schließen Unmögliches aus, dann bestätigt der Schnelltest am Ton. Beim Überwachen startet nur, was er sicher bestätigt.
- **Preis:** Etwa zehn bis zwanzig Sekunden je geprüftem Paar.

### 28. Ein Auftrag nach dem anderen
25.12.2026
- **Lage:** Ein Auftrag nutzt bereits alle Kerne: Lesen, Bild und Spracherkennung laufen gleichzeitig.
- **Entscheidung:** Die Warteschlange rechnet nacheinander. Anhalten, umsortieren und wiederholen geht.
- **Preis:** Auf sehr großen Rechnern bliebe etwas Leistung ungenutzt.

### 29. Zugangsdaten bleiben auf dem Rechner
25.12.2026
- **Lage:** Medienserver brauchen einen Schlüssel.
- **Entscheidung:** Er liegt in einer nur für den Benutzer lesbaren Datei im Einstellungsordner, wird nie an den Browser zurückgegeben und steht in keinem Protokoll. Gemeldet wird nur an selbst eingetragene Adressen.

### 30. Erst messen, ob die Grafikkarte hilft
25.12.2026
- **Lage:** Auf einem Apple M4 Pro machte die Grafikkarte das Lesen der Bilder 2,5- bis 5-mal langsamer, weil jedes Bild zurückkopiert werden muss. Auf anderen Rechnern kann es umgekehrt sein.
- **Entscheidung:** Zwölf Sekunden des Films werden auf beiden Wegen gelesen, der schnellere gewinnt.
- **Preis:** Unter zwei Sekunden je Bildformat.

### 31. Untertitel am Sprechrhythmus prüfen
25.12.2026
- **Lage:** Untertitel-Dateien stammen oft von einer anderen Fassung.
- **Entscheidung:** Verglichen wird nur, *wann* gesprochen wird, nicht was. Das geht in jeder Sprache und ohne Whisper. Berichtigt wird nur bei eindeutigem Ergebnis. Eine Datei neben dem Original, nie das Original selbst.
- **Preis:** Fehlende Szenen in der Mitte erkennt das nicht.

### 32. Bedeutung findet die Szene, der Rhythmus legt sie fein
25.12.2026
- **Lage:** In langen Dialogen haben zwei Sprachfassungen weder Geräusche noch Wörter gemeinsam.
- **Entscheidung:** Whisper schreibt beide Fassungen mit und übersetzt dabei ins Englische, ein zweites Modell ist nicht nötig. Mehrere Sätze müssen denselben Versatz nennen. Weil Whisper Satzanfänge nur auf etwa eine Sekunde genau setzt, wird danach am Sprechrhythmus fein gelegt. An vier Filmen lagen alle als sicher gemeldeten Funde richtig, auf etwa 0,2 s genau.
- **Preis:** Einige Sekunden je Stelle. Verschoben wird nichts von selbst.

### 33. Was beide Fassungen zeigen, ist kein Fehler
25.12.2026
- **Lage:** Ein „durchlaufendes Bild“ war ein Fernseher im Film, ein „Schwarzbild“ eine Nachtszene.
- **Entscheidung:** Störungen zählen nur, wenn die andere Fassung an derselben Stelle etwas anderes zeigt. Schwarz ist nur, was gleichmäßig dunkel ist.

### 34. Messwerte aufheben, aber keine Inhalte
25.12.2026
- **Lage:** Das Lesen der Bilder ist der längste Teil eines Auftrags und beim zweiten Lauf unnötig.
- **Entscheidung:** Aufgehoben werden winzige Graustufen-Raster (16 mal 9 Punkte), kein Ton, kein erkennbares Bild, kein Dateiname. Erkannt wird eine Datei an Größe, Zeit und Stichproben. Höchstens 1,5 GB, das Älteste fällt weg, im Browser löschbar.
- **Preis:** Etwa 12 MB je Film.

### 35. Nicht jede Idee kommt auf die Liste
25.12.2026
- **Lage:** Mehrere Ideenrunden brachten über 300 Vorschläge, viele davon doppelt.
- **Entscheidung:** Aufgenommen wird, was es noch nicht gibt, was sich ohne großes Modell zuverlässig messen lässt und was beim Anpassen eines Films hilft.
- **Preis:** Stimmprofile, Gefühle, Laute und Lippen bleiben draußen.

### 36. Ton an seiner Form wiedererkennen
25.12.2026
- **Lage:** Dieselbe Synchronfassung liegt oft in ganz verschiedener Qualität vor, verrauscht, dumpf oder im PAL-Tempo.
- **Entscheidung:** `dna.py` vergleicht den Verlauf von sechs Sprachbändern statt der Töne selbst und probiert die üblichen Tempi. An echten Filmen fand es alle Stellen derselben Fassung und keine einer anderen.
- **Preis:** Etwa 30 Sekunden je Film beim ersten Mal, danach unter einer Sekunde.

### 37. pipeline.py wird schrittweise kleiner
25.12.2026
- **Lage:** Die Datei hat über 4000 Zeilen. Ein Umbau auf einmal wäre riskant.
- **Entscheidung:** Neues entsteht in eigenen Dateien. Ausgelagert wird, was ohnehin geändert wird, zuerst `versions.py` und die Bildbefunde. `run_job` bleibt, wie es ist.
- **Preis:** Der Umbau dauert.
- **Nachtrag:** Noch am selben Tag abgeschlossen, weil die Tests ihn absichern. `pipeline.py` enthält nur noch den Ablauf, acht neue Dateien enthalten die Schritte.

### 38. Programme samt ihren Kindern beenden
25.12.2026
- **Lage:** Unter Windows starten Chocolatey und Scoop ffmpeg über ein Zwischenprogramm. Wurde nur dieses beendet, lief ffmpeg weiter und hielt Dateien fest.
- **Entscheidung:** Immer `ff.kill(p)` statt `p.kill()`, Zwischenordner mit `ff.remove_tree`.
- **Preis:** Das Beenden dauert unter Windows einen Augenblick länger.

### 39. Fertige Filme sind der Maßstab
25.12.2026
- **Lage:** Künstliche Tests finden nicht alles, echte Filme dürfen nicht ins Repository.
- **Entscheidung:** `--golden` rechnet die Projektdateien fertiger Filme auf dem eigenen Rechner nach und vergleicht die Schnittliste. Dabei zeigt sich auch, ob die angegebene Sicherheit stimmt.
- **Preis:** Einige Minuten Rechenzeit je Film, deshalb nicht bei jedem Commit.

### 40. Regeln für Bereiche sind Zuordnungen von Hand
25.12.2026
- **Lage:** „Hier immer das Original“ sollte eine zweite Fassung oder ein neuer Vorschlag nicht wieder überschreiben.
- **Entscheidung:** Es ist eine Zuordnung ohne Versatz und benutzt denselben Weg wie „Satz suchen“. Damit ist sie geschützt und einzeln zurücknehmbar.

### 41. Reparieren ist ein gewöhnlicher Auftrag
25.12.2026
- **Lage:** Der Dub Doctor fand Fehler, beheben konnte er sie nicht.
- **Entscheidung:** Referenz und anzupassende Fassung sind zwei Spuren derselben Datei. Das Bild ist dabei ausgeschaltet: Es ist für beide dasselbe und würde jeden Versatz für richtig halten.
- **Preis:** Die Synchronspur wird neu kodiert, wenn etwas zu schneiden ist.

### 42. Tonhöhe wird gemessen, nicht gefragt
25.12.2026
- **Lage:** Ob eine PAL-Fassung schon berichtigt ist, sollte der Benutzer wissen. Das weiß fast niemand.
- **Entscheidung:** Die Frequenzen gemeinsamer Musiktöne werden verglichen. Passt die Einstellung nicht, fragt DubSplice und rechnet neu.
- **Preis:** Einige Sekunden je Film, im Fehlerfall eine zweite Analyse.

### 43. Die einfache Ansicht ist die Vorgabe
25.12.2026
- **Lage:** Über siebzig Einstellungen verdecken, dass zwei Dateien und ein Knopf meist genügen.
- **Entscheidung:** Der Browser zeigt nur das Nötige und fragt nach, was er nicht erkennt. Ein Knopf öffnet alles Übrige, die Wahl bleibt gemerkt.

### 44. Eigener Name: DubSplice
25.12.2026
- **Lage:** Die Fassung unterscheidet sich stark vom Original. Mit demselben Namen landen Fehlermeldungen und Hinweise auf neue Versionen am falschen Ort.
- **Entscheidung:** Sichtbar heißt alles DubSplice (Splice: die Klebestelle im Film). Intern bleiben das Python-Paket `dubsync`, die Endung `.dubsync.json` und der Kopfteil `X-DubSync`: So gehen keine Einstellungen verloren, und Änderungen des Originals lassen sich weiter übernehmen. Der Urheber steht in README, „Über“ und LICENSE.
- **Preis:** Wer in den Code schaut, sieht zwei Namen.

### 45. Tempo-Umrechnung nur einmal
25.12.2026
- **Lage:** Bei PAL-Fassungen las jeder Arbeitsschritt die ganze Spur neu und rechnete sie um, je 25 bis 47 Sekunden.
- **Entscheidung:** `ff.prepare` schreibt die umgerechnete Spur einmal als FLAC in den Zwischenordner, danach dauert ein Durchgang 2 bis 5 Sekunden. Für Mono wird erst gemischt, dann umgerechnet.
- **Preis:** Knapp 1 GB Platz im Zielordner, solange der Auftrag läuft. Sind weniger als 6 GB frei, bleibt es beim alten Weg.

### 46. Das Logo ist ein Programm
25.12.2026
- **Lage:** Das alte Logo stammte vom Original und steckte in über zwanzig Bilddateien.
- **Entscheidung:** Ein offenes D mit schrägem Schnitt und drei Pegelbalken, schwarz und weiß. Die Form steht nur in `tools/logo.py`, das Skript erzeugt daraus alle Bilder. Bis 24 Pixel fallen die Balken weg.

### 47. Suche nach fehlenden Szenen: Nenner nur einmal
25.12.2026
- **Lage:** Die Suche war der langsamste Schritt. Für jeden Abschnitt wurde die Streuung der ganzen Spur neu berechnet, und die Nachsuche in Lücken lief auf einem Kern.
- **Entscheidung:** Die Streuung wird je Spur einmal gerechnet, die Fourier-Längen sind genauer gewählt, Lücken werden auf mehreren Kernen durchsucht. Gemessen 2,7-mal so schnell bei denselben Treffern.

### 48. Andere Aufnahmen: Satz für Satz statt nach der Musik
25.12.2026
- **Lage:** Manche Filme wurden für mehrere Sprachen doppelt gedreht. Die Szenen sind gleich, aber jede Einstellung ist ein anderer Take und anders lang. DubSplice folgte der Musik, nur 26 % der Sätze lagen auf eine halbe Sekunde richtig.
- **Entscheidung:** Sind sich die Bilder trotz passenden Tons zu unähnlich (Mitte unter 0,82, bei allen anderen Filmen über 0,86), wird jedes Sprechstück einzeln gesetzt (`takes.py`). Whisper rechnet aus, wie wahrscheinlich eine Zeile des Originals die Übersetzung des Tonstücks ist. Es zählt nur, was Nachbarsätze bestätigen, und das Ergebnis gilt nur, wenn deutlich mehr Sätze richtig liegen als vorher.
- **Gemessen wird ehrlich:** Ein Satz, der beim Setzen geholfen hat, liegt natürlich richtig. Deshalb prüft jede Hälfte der Sätze die andere. Im ersten echten Film stieg die Quote so von 26 auf 58 %, der Dub Doctor gab 68 statt 45 Punkte, und statt 118 fehlten noch 9 Sprechstücke, die meisten davon aus einer Szene, die es nur auf Deutsch gibt.
- **Preis:** Drei bis vier Minuten mehr, nur bei solchen Filmen. Die Referenz muss Englisch sein oder englische Untertitel haben, denn Whisper übersetzt nur dorthin. Lippengenau kann es nicht werden: Es sind andere Aufnahmen.
- **Nachtrag 26.12.2026:** Bei einem doppelt gedrehten Film erkannte nicht einmal das Bild die Szenen wieder. Das Zeichen dafür: In beiden Fassungen bleibt mehr als 15 % übrig. Dann zählt neben den Sätzen auch, wie viel Film eine Zuordnung bekommt. Gemessen an zurückgehaltenen Sätzen 33 statt 27 % auf eine halbe Sekunde, zugeordnet 85 statt 75 % des Films.

### 49. Browser und Kommandozeile statt Programmfenster
25.12.2026
- **Lage:** Jede Funktion musste in drei Oberflächen gebaut und getestet werden. Der Browser läuft auf jedem System gleich und kann vieles besser (Drag & Drop, Ordner überwachen, Hör-Rundgang).
- **Entscheidung:** App und Startdateien öffnen den Browser. Das tkinter-Fenster bleibt über `--window` erreichbar, bekommt aber nichts Neues. Browser (für alle) und Kommandozeile (für Kenner und Automatisierung) sollen alles können, was das Fenster kann. Erst dann wird es gelöscht.
- **Preis:** Der Dienst hat kein Fenster, das man schließen könnte. Dafür gibt es „DubSplice beenden“, und ohne offene Seite und ohne Arbeit endet er nach zwei Stunden selbst.

### 50. Weboberfläche: Schwarz-Weiß, ohne Framework
25.12.2026
- **Lage:** Grün, Rot und Gelb nebeneinander wirkten bunt, und für die vielen Einstellungen des alten Fensters war kein Platz.
- **Entscheidung:** Alles schwarz-weiß wie das Logo, der schräge Schnitt trennt die Tonstücke. Gelb steht nur dort, wo jemand entscheiden oder hinhören soll. Fünf Gruppen mit Suche und „Übliche / Alle“; was vom Üblichen abweicht, bleibt immer sichtbar. Weiter reines HTML, CSS und JavaScript: kein Build, kein Node, läuft ohne Internet.
- **Hüllkurve:** Der Ton wird nicht ganz gelesen, 120 Stichproben von je einer Sekunde genügen (ein bis zwei Sekunden Wartezeit).

### 51. Größeres Sprachmodell für die Satzzuordnung: nein
25.12.2026
- **Gemessen** an „Andere Aufnahmen“ (Entscheidung 48): `large-v3` bestätigt mehr Sätze (277 statt 196), setzt zurückgehaltene Sätze aber nicht genauer (47 statt 54 % auf eine halbe Sekunde) und rechnet sechsmal so lang. Auch nur Stellen zu nehmen, an denen beide Modelle einig sind, half nicht.
- **Entscheidung:** Es bleibt bei `small`. Die Grenze sind die verschiedenen Aufnahmen, nicht das Verstehen.

### 52. Kontrolle im Browser: Bereiche statt Stücke
25.12.2026
- **Lage:** Im alten Fenster ließ sich ein Stück teilen, um die Hälften verschieden zu behandeln. Die Teile wurden aber sofort wieder verbunden, weil sie gleich waren. Mehrere Benutzer hielten das zu Recht für einen Fehler.
- **Entscheidung:** Im Browser markiert man einen Bereich und sagt, was dort gelten soll. Geteilt wird dabei von selbst. Jede Änderung wird als Schritt gemerkt und auf den Vorschlag neu angewendet, so geht „zurücknehmen“ für alles.

### 53. Projektseite zeigt den Schnitt statt Bildschirmfotos
25.12.2026
- **Entscheidung:** Die Seite hat denselben Stil wie die Weboberfläche. Bewegt wird nur, was etwas erklärt: der Schnitt und die Schrittliste, beide einmal. Bei „Bewegung reduzieren“ steht gleich das Ergebnis da. Filme und Bilder sind erfunden, echte Filmbilder gehören nicht auf eine öffentliche Seite.

### 54. Jeder fertige Film bekommt eine unabhängige Note
25.12.2026
- **Lage:** „Submarine Attack“ galt nach den eigenen Kontrollen als brauchbar, im Dub Doctor kam er auf 45 von 100. Die Zuordnung prüft sich selbst mit ihren eigenen Annahmen und kann sich sicher sein und trotzdem irren.
- **Entscheidung:** Zum Schluss prüft der Dub Doctor die fertige Datei, ohne die Schnittliste zu kennen. Unter 70 Punkten wird daraus ein Befund, unter 50 einer, der eine Handlung verlangt. Schlägt die Benotung fehl, bleibt der Film fertig.
- **Preis:** Etwa eine Minute je Film. Abschaltbar.

### 55. Das Programmfenster ist weg
25.12.2026
- **Lage:** Der Browser kann alles, was das tkinter-Fenster konnte. Beide zu pflegen kostete bei jeder Funktion doppelte Arbeit.
- **Entscheidung:** Fenster, Kontrollfenster, Player, Ladebild und Infobereich sind gelöscht, zusammen gut 7000 Zeilen. Tk, sounddevice und pystray braucht die Installation nicht mehr. Wer etwas nachsehen will, findet den letzten Stand mit Fenster im Commit bb9b73b.
- **Preis:** Änderungen des Originals am Fenster lassen sich nicht mehr übernehmen, am Kern weiterhin.

### 56. Unlesbarer Ton wird nach den Zeitstempeln gefüllt
25.12.2026
- **Lage:** Bei einem echten Film waren 334 Tonpakete der Referenz defekt. ffmpeg lässt solche Pakete ersatzlos weg. Der ganze Ton dahinter lag 8 s zu früh, und DubSplice richtete rund 11 Minuten der neuen Spur danach aus. Die eigene Kontrolle misst am selben Ton und meldete deshalb „alles passt“; aufgefallen ist es nur am Bild.
- **Entscheidung:** Meldet ffmpeg Fehler oder springen die Zeitstempel, liest DubSplice die Spur noch einmal und füllt die Löcher mit Stille. Das gilt für alle weiteren Durchgänge und steht in der Projektdatei. Eine solche Spur wird nie unverändert kopiert.
- **Preis:** Beschädigte Dateien werden einmal mehr gelesen. Heile Dateien brauchen dafür eine kurze Prüfung der Zeitstempel, ihr Ergebnis bleibt gleich.

### 57. Bild und Ton prüfen sich gegenseitig, in beide Richtungen
25.12.2026
- **Lage:** Zwei echte Filme zeigten das gleiche Muster. Bei einem ruckelte das Bild einer WEB-Fassung um 60 bis 100 ms, und DubSplice zog den Ton über 48 Minuten mit. Beim anderen hatte der Ton nichts Gemeinsames, das PAL-Tempo blieb unerkannt und die ganze Zuordnung war Zufall.
- **Entscheidung:** Folgt der Versatz vielen kleinen Bildsprüngen, wird der Ton über vier Minuten zusammengezählt. Dort ragt der wahre Versatz auch bei schwachem Ton heraus. Umgestellt wird nur, wenn der Ton an genau diesen Stellen deutlich dagegen spricht. Gesucht wird bis 0,45 s neben dem bisherigen Versatz, wo es reicht in Fenstern von zwei Minuten, und lange Stücke werden dabei geteilt (ein Film lag mit dem engeren Bereich sechs Minuten lang 0,26 s daneben). Umgekehrt entscheidet das Bild über Tempo und „derselbe Film“, wenn der Ton nichts bestätigt.
- **Preis:** Die Frage „Ist das wirklich derselbe Film?“ kommt bei Dateien mit Bild erst, wenn beide Videos gelesen sind, rund eine Minute später.

### 58. Verschiedene Bildausschnitte werden gelernt, nicht gerechnet
25.12.2026
- **Lage:** Eine stark umgeschnittene Fassung ohne gemeinsamen Ton war enger beschnitten als die Referenz, und diese hatte Untertitel im Bild. Zusammengehörige Bilder ähnelten sich nur zu 76 %, die Hälfte des deutschen Tons blieb unzugeordnet.
- **Entscheidung:** Aus den sicher zugeordneten Bildern wird eine lineare Abbildung der 144 Bildblöcke gelernt und an anderen Stellen geprüft. Hilft sie, werden die Lücken Bild für Bild durchsucht, bis zu zwei Minuten verschoben. Eine Stichprobe von 24 neuen Treffern zeigte durchweg dieselben Szenen.
- **Nicht gewählt:** Zuschnitt und Streckung einzeln schätzen. Das hilft nicht gegen feste Einblendungen und braucht mehr Rechenzeit.

### 59. Der Filmbestand merkt sich einen kleinen Fingerabdruck des ganzen Tons
25.12.2026
- **Lage:** Passende Fassungen heißen oft völlig verschieden, zum Beispiel ein Kürzel gegen den Originaltitel. Zweimal lag ein passender Ton unbemerkt im Ordner, einmal passte ein vermutetes Paar nicht.
- **Entscheidung:** Je Film acht Klanglagen mit zehn Werten je Sekunde, in einer SQLite-Datei im Einstellungsordner. Länge und Jahr grenzen ein, der Ton entscheidet. Ein Vergleich dauert 45 ms, das Ergebnis wird gemerkt.
- **Nicht gewählt:** Nur Stichproben lesen (die Stellen liegen bei anderem Schnitt nicht übereinander) und Bild-Fingerabdrücke für alle (ein bis zwei Minuten je Film). Am Bild wird nur auf Wunsch gesucht, für Fassungen, die am Ton kein Gegenstück haben.
- **Preis:** Jede Datei wird einmal ganz gelesen.

### 60. Die lange Fassung ist eine eigene Datei und wird ganz neu kodiert
25.12.2026
- **Lage:** Eine VHS hatte 19 Minuten mehr als die DVD. Bisher gilt: Das Bild wird nur kopiert, nie neu kodiert.
- **Entscheidung:** Der normale Weg bleibt unverändert. Die lange Fassung entsteht danach als zweite Datei aus dem fertigen Film und seiner Projektdatei. Alle Bilder laufen durch einen einzigen Kodierer, damit jedes Stück genau so viele Bilder hat wie gewollt.
- **Schnitte:** Geschnitten wird am Bild, nicht am Ton. Der Ton der Synchronspur wechselt sonst absichtlich in einer Sprechpause daneben. Bild gegen Ton wird je Szene neu gemessen, denn alte Bänder verschieben beides stellenweise um bis zu 0,2 s.
- **Farben:** Gelernt aus Bildern beider Fassungen rund um jede Stelle, einschließlich verdrehtem Farbton.
- **Nicht gewählt:** Nur die eingesetzten Szenen kodieren und den Rest kopieren. Die Nähte wären bei DVD-Bild nicht sauber möglich.
- **Preis:** Dauert ungefähr so lange wie die Anpassung selbst, und im eingesetzten Teil gibt es keinen Originalton.

### 61. Der fertige Film wird mit anderen Mitteln gemessen als die Zuordnung
26.12.2026
- **Lage:** Die eingebaute Kontrolle meldete „alles passt“, obwohl der Ton sechs Minuten lang 0,26 s zu spät lag. Sie prüft, ob geschrieben wurde, was geplant war, nicht ob der Plan stimmt.
- **Entscheidung:** Der Dub Doctor misst an der fertigen Datei, neu auch über anderthalb Minuten zusammengezählt. Findet er einen Versatz, steht das mit Zeitangabe in den Befunden des Auftrags, unabhängig von der Gesamtnote.

### 62. Raumklang ohne KI-Trennung
26.12.2026
- **Lage:** Viele Serien erscheinen in Deutschland nur mit Stereoton, im Original aber in 5.1. Stimmen per KI zu trennen bräuchte ein großes Modell, eine weitere Abhängigkeit und viel Rechenzeit, und es bleiben Reste.
- **Entscheidung:** Beide Spuren liegen nach dem Anpassen genau übereinander und enthalten dieselbe Musik. Wie die äußeren Kanäle des Originals in der Stereo-Spur stecken, lässt sich deshalb je Frequenz messen und abziehen. Übrig bleibt der Center.
- **Grenze:** Hat die Synchronfassung eine eigene Musik oder stammt sie von einem alten Band, passt das nicht mehr zusammen. Das Programm misst, wie gut es ging, und sagt es.

### 63. Schwankendes Tempo vor dem Anpassen begradigen
26.12.2026
- **Lage:** Die Zuordnung rechnet mit einem Tempo je Film und folgt nur kleinem Wandern. Aufnahmen, die mal zu schnell und mal zu langsam laufen, waren nicht lösbar.
- **Entscheidung:** Ein eigener Schritt davor schreibt die Aufnahme gleichmäßig neu. So bleibt die Zuordnung, wie sie ist. Aufsummierte Tempi laufen mit der Zeit davon, deshalb halten die am Ton gemessenen Stellen die Kurve fest.
- **Grenze:** Ein sehr kurzer Schnitt sieht aus wie ein kurzer Tempowechsel und wird mit begradigt.

### 64. Leiern doch glätten, Gewohnheiten statt Lernen
26.12.2026
- **Leiern:** Zuerst abgelehnt, weil sich die Tonhöhe ohne durchgehende Musik nicht verfolgen lässt. Der winzige Zeitversatz zum Original lässt sich aber zwanzigmal je Sekunde messen. An einem echten Film sank er von 0,57 auf 0,16 ms, die Tonhöhe schwankt danach ebenfalls weniger. Bringt es nichts, bleibt der Film, wie er ist.
- **Lernen aus Korrekturen:** Schnittpunkte übertragen sich nicht von Film zu Film, Vorlieben schon. DubSplice zählt, wie Prüfpunkte einer Art beantwortet werden, und stellt die Antwort voreingestellt dazu, wenn sie fünfmal und zu 80 % gleich war. Es steht immer dabei, und jede Antwort lässt sich ändern.

### 65. Bild-Untertitel mit der Texterkennung des Systems lesen
26.12.2026
- **Entscheidung:** macOS bringt eine sehr gute Texterkennung mit, sie läuft ohne Internet und ohne Zusatzprogramm. Anderswo nutzt DubSplice ein installiertes tesseract. Mitgeliefert wird keins.

### 66. Der Dub Doctor bestraft kein Lied
26.12.2026
- **Lage:** Ein tadellos angepasster Film bekam 46 Punkte, weil Vor- und Abspannlied in beiden Fassungen englisch gesungen werden.
- **Entscheidung:** Liegt die Projektdatei neben dem Film, weiß der Dub Doctor, was aus der Synchronfassung stammt. Läuft dort trotzdem der Originalton, ist er schon in der Quelle so und kostet nichts. Der Film kommt jetzt auf 92.

### 67. Englisch nur für den Kurzbericht
26.12.2026, für die Oberfläche durch Entscheidung 69 ersetzt
- Bericht, Befunde und Oberfläche teilen sich hunderte Sätze, eine zweite Sprache dafür müsste jemand pflegen. Zum Weitergeben genügen Noten, Befunde und Zeiten. Die übersetzt DubSplice nach festen Mustern, ein Test prüft, dass keins fehlt.

### 68. Schneller nur, wo dasselbe herauskommt. SciPy bringt nichts
26.12.2026
- **Gemessen** an einem ganzen Film (88 min, ohne Zwischenspeicher, 12 Kerne): 266 s. Mit den Fourier-Rechnungen aus SciPy 270 s, bei gleicher Schnittliste. Dafür lohnen sich 98 MB mehr nicht.
- **Entscheidung:** Der Dub Doctor misst jetzt gleichzeitig, was voneinander nichts wissen muss, und der Feinabgleich prüft alle Neigungen in einem Zug. Ein ganzer Film dauert damit 234 s oder etwas weniger, der Dub Doctor allein 48 statt 70 s. Schnittliste und Befunde sind Zeichen für Zeichen gleich.
- **Regel:** Eine Beschleunigung kommt nur hinein, wenn ein ganzer Film vorher und nachher dieselbe Schnittliste ergibt.

### 69. Die englische Oberfläche entsteht erst beim Anzeigen
26.12.2026
- **Lage:** Rund 2.000 Sätze stehen verteilt in Python und JavaScript. Schlüssel statt Sätzen hätten jede Datei verändert und den Code schwerer lesbar gemacht.
- **Entscheidung:** Das Programm spricht weiter Deutsch. Eine kleine Schicht im Browser schlägt jeden Text beim Anzeigen in einer Liste nach. Was fehlt, bleibt deutsch, statt zu stören. Ein Test verlangt für jeden Text der Oberfläche und jede Meldung aus dem Programm eine Zeile.
- **Grenze:** Protokoll, HTML-Bericht und Kommandozeile bleiben deutsch.

### 70. ffmpeg per Knopf, aber nur eine geprüfte Fassung
26.12.2026
- **Entscheidung:** Die App lädt ffmpeg erst, wenn jemand den Knopf drückt, und legt es in den eigenen Ordner. Version und SHA-256 stehen fest im Code. Passt die Prüfsumme nicht, wird die Datei verworfen und nie gestartet.
- **Folge:** Eine neue ffmpeg-Fassung braucht eine Änderung in `getff.py`. Mitgeliefert wird ffmpeg nicht, die App bleibt klein.

### 71. KI-Programme dürfen fragen, aber nichts ändern
26.12.2026
- **Lage:** Über MCP kann ein KI-Programm Befunde mehrerer Filme verbinden und in Worten erklären. Hören kann es nichts.
- **Entscheidung:** Der Zugang liest nur und kennt nur Filme aus Bestand und Verlauf. Dateinamen und Notizen könnten Anweisungen enthalten, denen ein Modell folgt: Solange nichts geschrieben wird, bleibt der Schaden klein.
- **Entscheidung:** Ohne fremdes Paket. Gebraucht werden fünf Nachrichtenarten, das sind rund 100 Zeilen. Es gehen die Fassung von Juli 2026 und die älteren, weil viele Programme noch die alte sprechen.

### 72. Vorschläge der KI liegen auf einem Zettel
26.12.2026
- **Entscheidung:** Ein KI-Programm kann nur einen Vorschlag hinterlegen, und nur aus einer festen Auswahl: Originalton an einer Stelle oder eine von sechs Ton-Einstellungen. Annehmen kann ihn allein der Benutzer im Browser. Was dann geschieht, formuliert DubSplice selbst, die Begründung der KI steht getrennt daneben.
- **Grund:** Ein Modell kann sich irren oder durch einen präparierten Dateinamen gelenkt werden. So kostet ein schlechter Vorschlag einen Klick und keinen Film.

### 73. Der Prüfsatz misst gegen den ersten Lauf
26.12.2026
- **Entscheidung:** Gemeldet wird, wenn ein Film mehr als 0,5 Prozentpunkte unter seinen ersten Lauf fällt. 100 % wären das falsche Ziel, denn in der Projektdatei stecken auch Korrekturen von Hand.
- Gerechnet wird nur, wenn sich am Zuordnen etwas geändert hat, zwischen 0 und 6 Uhr oder in der eingestellten Rechenzeit, und nur solange nichts anderes läuft.

### 74. Unter Windows prüft Windows die Zertifikate
26.12.2026
- **Lage:** Ein Nutzer konnte ffmpeg nicht laden: „unable to get issuer certificate“. Python kennt unter Windows nur, was schon im Zertifikatsspeicher liegt, Windows selbst holt fehlende Wurzeln bei Bedarf nach.
- **Erster Versuch, verworfen:** Bei diesem Fehler lud das `curl.exe` von Windows. Der Windows Defender stufte die Fassung danach als verdächtig ein. Ohne `curl` meldete er sich weiter, es war also nicht die alleinige Ursache. Verdeckt ein anderes Programm zum Herunterladen zu starten ist trotzdem keine gute Idee.
- **Entscheidung:** `truststore` lässt Windows im eigenen Prozess prüfen. DubSplice startet zum Laden kein fremdes Programm und auch keine PowerShell mehr, ein Test wacht darüber. Abgeschaltet wird die Prüfung nie.

### 75. Selber bauen ist kein Weg mehr für Nutzer
26.12.2026
- **Entscheidung:** Das fertige Programm für Windows baut und prüft GitHub. `DubSplice_starten.bat` richtet nur noch den Quelltext ein. Die Frage nach einer eigenen EXE, `DubSplice_Browser.bat` und `GPU_Unterstuetzung_installieren.bat` sind weg.
- **Grund:** Selbst gebaute Fassungen hat niemand geprüft, und die GPU-Datei half nur mit dem Quelltext. Die NVIDIA-Bibliotheken lädt jetzt ein Knopf unter „Einstellungen“, für beide Wege gleich.

### 76. Windows: Python und Quelltext statt einer eigenen EXE
26.12.2026
- **Lage:** Der Windows Defender meldete `DubSplice.exe` zweimal als verdächtig („!ml“, die Einschätzung eines lernenden Modells). Die Datei war mit PyInstaller gebaut und nicht signiert. Andere Projekte berichten dasselbe.
- **Entscheidung:** Das fertige Programm ist ein Ordner mit dem offiziellen Python zum Mitliefern, den Zusatzpaketen und dem lesbaren Quelltext. Gestartet wird über `DubSplice.bat`. Jede EXE darin trägt die Unterschrift der Python Software Foundation, der Bau prüft das.
- **Gewinn nebenbei:** Eigene Fassungen für x64 und ARM64, und jeder kann nachlesen, was läuft.
- **Grenze:** Ob der Defender damit ruhig bleibt, zeigt nur ein echter Rechner. Veröffentlicht wird erst danach.

### 77. Neue Version per Knopf: Die Prüfsumme steht im Projekt, nicht beim Download
26.12.2026
- **Lage:** An einem Tag kamen drei Windows-Fassungen. Wer eine davon hatte, erfuhr von den Korrekturen nichts.
- **Entscheidung:** `version.json` im Projekt nennt je System die neueste Fassung samt SHA-256. Geladen und ausgetauscht wird nur auf Knopfdruck, und nur, wenn die Prüfsumme stimmt.
- **Ablauf:** Ein laufendes Programm kann sich nicht ersetzen. Das neue wartet daneben auf dessen Ende und nimmt dann seinen Platz ein. Misslingt etwas, kommt die bisherige Fassung zurück. ffmpeg, Modelle und Einstellungen bleiben.
- **Grenze:** Fassungen vom 26.12.2026 und älter kennen den Knopf noch nicht und müssen einmal von Hand ersetzt werden.

### 78. Lautstärke kurzer Einsätze: die Umgebung messen, nicht den Nachbarn
26.12.2026
- **Lage:** Ein doppelt gedrehter Film hatte fast 300 kurze Einsätze im Originalton. Jeder bekam seine Lautstärke aus den ein, zwei Sekunden daneben, das ergab Werte von −14 bis +18 dB.
- **Entscheidung:** Gemessen wird über alle Stücke der anzupassenden Fassung bis 30 s davor und danach. Bei wenig Messwerten zieht der Grundunterschied des Films mit. Bei anderen Aufnahmen liegen Satz und Pause nicht aufeinander, dort zählt nur, wie laut beide Fassungen insgesamt sind.
- **Preis:** Eine einzelne Stelle, die im Original wirklich viel lauter abgemischt ist, wird weniger genau getroffen.

### 79. Tonkontrolle: Gegenprobe statt fester Grenze
26.12.2026
- **Lage:** Zwei DVDs desselben Films waren um rund 0,4 s verschieden synchron. Die Tonkontrolle hätte das gesehen, lief aber nur ab 50 % sicher verfolgter Zeit. Der Film hatte 48 %.
- **Entscheidung:** Darunter misst das Programm noch einmal an absichtlich falschen Stellen. Trifft der Ton dort mindestens achtmal seltener, sind es keine Zufallstreffer, und die Messung gilt ab 20 %. Stücke ohne eigene Messung, die nur nach dem Bild liegen, folgen ihren Nachbarn.
- **Beleg:** An diesem Film lagen vorher 17 % der Messstellen auf 80 ms genau, danach 71 %. Die Gegenprobe traf zu 0,5 %.
- **Ergänzung:** Zwei besonders klare Messfenster genügen, auch wenn sie keine 4 s auseinanderliegen. Damit wurden an diesem Film 86 statt 77 % der Messstellen auf 80 ms genau, die Gegenprobe stieg auf 1 %.
- **Preis:** Bei solchen Filmen etwa eine halbe Minute mehr.

### 80. Sehr kurze Einsätze im Originalton: lieber eine Pause
26.12.2026
- **Lage:** Von 286 Einsätzen eines Films waren 130 kürzer als eine halbe Sekunde. Der ständige Wechsel klang unruhig.
- **Entscheidung:** Bis 1 s füllt ruhiger Ton der eigenen Aufnahme aus der Nähe die Stelle. Das Original bleibt bei Musik, bei einem Geräusch, das nur dort kommt, bei einem ganzen Wort ab 0,6 s und überall, wo der Nutzer entschieden hat.
- **Preis:** Ein sehr kurzer Ausruf kann fehlen.

### 81. Quellen gegen ihr eigenes Bild prüfen
26.12.2026
- **Lage:** Zwei DVDs waren um rund 0,4 s verschieden synchron. Im Bericht stand davon nichts.
- **Entscheidung:** Der Unterschied wird am Bild und an gemeinsamen Geräuschen gemessen. Welche Quelle falsch liegt, zeigt der Klangwechsel an den Kameraschnitten. Genannt wird sie nur, wenn beide Messungen klar sind und den Unterschied erklären.
- **Nicht gemacht:** Den Originalton der Referenz verschieben. Er bleibt, wie er ist, und die neue Spur folgt ihm.

### 82. Lange Stücke ohne sichere Messung stimmen ab
26.12.2026
- **Lage:** Der Abspann eines Films lag 0,35 s daneben. Jede einzelne Messung dort war zu schwach, um zu zählen.
- **Entscheidung:** Ab 40 s Länge stimmen Fenster von 8 s ab. Landet mindestens die Hälfte innerhalb von 60 ms beim selben Versatz, gilt er.
- **Beleg:** 14 von 19 Fenstern waren sich einig. An 320 absichtlich falschen Stellen kam nie eine Mehrheit zustande.

### 83. Filmtitel nachschlagen und Originaldateien umbenennen: nur auf Wunsch
26.12.2026
- **Lage:** Aufnahmen heißen oft nur nach einem Kürzel aus Wortanfängen und Jahr. Der fertige Film bekam dann denselben unbrauchbaren Namen.
- **Entscheidung:** DubSplice erkennt solche Kürzel, nutzt das Jahr daraus und nimmt den Namen der anderen Fassung. Nachschlagen muss man einschalten. Zuerst zählt die IMDb-Liste auf dem Rechner, dann Wikidata und Wikipedia. Übernommen wird ein Titel nur, wenn auch Jahr oder Laufzeit passen und kein zweiter Film in Frage kommt.
- **Originaldateien:** Umbenannt wird nur per Klick, mit sichtbarem altem und neuem Namen. Ein Protokoll macht es rückgängig und lässt alte Projekte die Datei weiter finden.
- **IMDb:** Die Liste ist nur für private, nicht kommerzielle Nutzung erlaubt. Deshalb liefert DubSplice sie nicht mit und lädt sie erst nach dem Einschalten.

### 84. Schnittgrenzen nach dem Ton
26.12.2026
- **Lage:** Nach allen Kontrollen stimmte der Versatz der Stücke, aber viele Grenzen saßen ein paar Sekunden falsch. Bild und Ton einer Fassung sind nicht immer an derselben Stelle geschnitten.
- **Entscheidung:** Für jede halbe Sekunde stehen die Versätze der Umgebung und deutliche eigene Messungen zur Wahl. Gewählt wird die Folge, die am besten zum Ton passt. Eine Änderung braucht eine deutliche Messung genau dort und mindestens 20 ms Unterschied.
- **Schutz:** Eine Gegenprobe an falschen Stellen muss mindestens achtmal seltener anschlagen. Bei doppelt gedrehten Filmen bleibt die Stufe aus.
- **Preis:** Etwa eine halbe Minute je Film.

### 85. Höhen, die auf dem Band fehlen, vom Original leihen
26.12.2026
- **Lage:** Auf mancher Kassette ist oberhalb von 5 bis 7 kHz nur noch Rauschen. Aufhellen verstärkt dort nichts als das Rauschen.
- **Entscheidung:** Musik und Geräusche sind in beiden Fassungen dieselben. An Stellen ohne Sprache kommen die Höhen deshalb aus der Originalspur dazu, so laut, wie es zu den Mitten der Synchronspur passt.
- **Schutz:** Zu bleibt es in Dialogen samt 0,4 s Rand, sonst zischten fremde S-Laute mit. Außerdem muss der Lautstärkeverlauf beider Spuren übereinstimmen. An richtigen Stellen gelingt das zu 65 %, an falschen zu 1,6 %.
- **Preis:** In Dialogszenen bleibt der Ton dumpfer als dazwischen. Ob das stört, entscheidet das Ohr, deshalb ist es ein Schalter und nicht die Regel.

### 86. Entrauschen macht keine Löcher
26.12.2026
- **Lage:** Kräftiges Entrauschen drückte leise Hintergrundgeräusche unter −65 dB. Zwischen zwei Sätzen fiel der Ton in ein Loch, und der Dub Doctor zählte neun Aussetzer.
- **Entscheidung:** Was vorher zu hören war, bleibt bei mindestens −63 dB stehen.

### 87. Frühere Schnittpläne behalten
26.12.2026
- **Lage:** Ein neuer Lauf überschrieb den Schnittplan eines besseren.
- **Entscheidung:** Vor dem Überschreiben wandert der alte Plan mit seiner Note in den Datenordner, bis zu zwölf je Film. Gespeichert sind nur Zeiten und Einstellungen, kein Ton und kein Bild. Zurückholen schreibt den Film daneben neu, der jetzige bleibt.

### 88. Filmplakate von TMDB, nicht von IMDb
26.12.2026
- **Lage:** Die Filmkarte sollte ein Bild zeigen.
- **Entscheidung:** Zuerst das Cover aus der Datei, sonst ein Standbild aus dem Film. Beides braucht kein Netz. Plakate kommen auf Wunsch von TMDB, gefunden über die IMDb-Nummer, mit dem Schlüssel des Nutzers.
- **Grund:** IMDb erlaubt Programmen das Abrufen seiner Bilder nicht, und die freien IMDb-Listen enthalten keine.

### 89. Einstellungen stehen dort, wo sie wirken
26.12.2026
- **Lage:** Die fünf Rubriken waren lange Listen. Tempo und Überblendung standen unter „Ton“, Schnitte in Sprechpausen unter „Sprache“, das Protokoll unter „Abgleich“.
- **Entscheidung:** Die Rubriken folgen dem Ablauf: Abgleich, Ton, Sprache und Untertitel, Spuren, Datei. Jede ist mit Zwischentiteln nach Thema gegliedert. Was nur zusammen mit einer anderen Einstellung wirkt, steht eingerückt darunter und erscheint erst mit ihr.
- **Folge:** Namen und Wirkung der Einstellungen sind gleich geblieben, Profile gelten weiter.

### 90. Der Zugangsschlüssel übersteht einen Neustart
26.12.2026
- **Lage:** Jeder Start machte einen neuen Schlüssel. Offene Seiten und Lesezeichen zeigten danach nur „Kein Zugriff“.
- **Entscheidung:** Der Schlüssel liegt im Einstellungsordner, nur für den eigenen Benutzer lesbar, und wird alle drei Monate erneuert. Der Browser merkt ihn sich für die Adresse statt für einen Tab. Offene Seiten verbinden sich nach einem Neustart selbst wieder.
- **Abwägung:** Ein Schlüssel gilt damit länger. Erreichbar ist DubSplice weiter nur vom eigenen Rechner, und fremde Webseiten kommen nicht an ihn heran.

### 91. Auch der Einstellungsordner heißt DubSplice
26.12.2026
- **Lage:** Der Ordner trug noch den alten Namen „DubSync by MoMoH“ (Entscheidung zum Namen vom selben Monat).
- **Entscheidung:** Er heißt jetzt „DubSplice“. Beim ersten Start wird der alte umbenannt, mit allem, was darin liegt. Gelingt das nicht, weil ihn noch ein Fenster benutzt, arbeitet DubSplice dort weiter und versucht es beim nächsten Start wieder.
- **Folge:** Wer danach eine ältere Version startet, beginnt dort mit leeren Einstellungen.

### 92. Alles heißt DubSplice
26.12.2026
- **Lage:** Nach außen hieß das Programm schon DubSplice, innen noch dubsync: Paket, Befehl, Projektdateien, Merkzettel.
- **Entscheidung:** Alles heißt jetzt dubsplice, auch die Projektdatei (`.dubsplice.json`). Projektdateien mit der alten Endung gehen weiter auf. Wird ein Film neu geschrieben, ersetzt die neue Projektdatei die alte.
- **Folge:** Änderungen aus dem ursprünglichen Projekt lassen sich nicht mehr mit einem Befehl übernehmen, nur noch von Hand. Der Ordner `dubsync` enthält nur noch eine Kopie der Neuigkeiten: Die ersten Beta-Fassungen fragen dort nach neuen Versionen.
- **Bleibt:** Nennung und Verweis auf DubSync von xXMoMoHXx, dazu die alten Einträge der Versionsgeschichte.

### 93. Nach dem Zuordnen noch einmal messen
26.12.2026
- **Lage:** Bei einem schwierigen Film lag der Ton an 16 Stellen daneben, und an sieben Stellen lief Originalton, obwohl es dort deutschen Dialog gab.
- **Entscheidung:** Steht die Schnittliste, wird der ganze Film mit einem zweiten Verfahren geprüft: Klangänderungen in zwanzig Frequenzbändern statt des Tonsignals. Umgelegt wird nur, was dort sehr eindeutig ist und was die Feinmessung am Tonsignal bestätigt.
- **Geprüft:** An zehn fertigen Filmen findet es höchstens neun Stellen je Film, meist um 0,1 bis 0,3 s. Was der Nutzer selbst festgelegt hat, bleibt.

### 94. Verbesserungen müssen allen Filmen nützen
26.12.2026
- **Lage:** Viele Verbesserungen entstehen an einem einzelnen schwierigen Film. Sie können andere, schon gute Filme verschlechtern.
- **Entscheidung für die Entwicklung:** Änderungen an Zuordnung, Schnitt oder Klang werden an einem breiten Prüfsatz verglichen, bevor sie hineinkommen. Wird ein Film klar schlechter, bleibt die Änderung draußen.
- **Entscheidung im Programm:** Liegt am Zielort schon eine Fassung aus denselben Quellen, wird sie nicht überschrieben, sondern mit der neuen verglichen. Die bessere bleibt. Eigene Entscheidungen in der Kontrolle gehen jeder Note vor.
- **Prüfsatz:** Anders heißt nicht schlechter. Weicht eine Schnittliste ab, entscheidet, welche besser zu den gemeinsamen Geräuschen passt.

### 95. Einrichtung in fünf Schritten
26.12.2026
- **Lage:** Neue Nutzer sahen zuerst das Formular für einen Film. Fehlende Programmteile, Zielordner und Filmdaten standen an verschiedenen Stellen.
- **Entscheidung:** Beim allerersten Start öffnet sich eine Einrichtung in fünf Schritten, jederzeit mit „Später“ zu verlassen. Wer schon Filme gemacht hat, sieht sie nur auf Wunsch.
- **Geladen wird nichts ungefragt.** Große Dateien nennen vorher Größe und Herkunft, die Sammlung wird erst nach dem letzten Schritt gelesen.
- **Befehlszeile:** `--setup` fragt dasselbe. Ohne `--out` und `--adj-lang` gilt danach, was eingerichtet ist, eine Angabe hat Vorrang.

### 96. Wahlweise bestimmt die Synchronfassung den Schnitt
26.12.2026
- **Lage:** Manche Synchronfassungen zeigen eine andere Auswahl von Szenen. Nach dem Schnitt der Referenz blieb dann bis zu einem Fünftel im Originalton, auch bei richtiger Zuordnung.
- **Entscheidung:** Für einen fertigen Film lässt sich das Bild nach dem Schnitt der Synchronfassung neu zusammensetzen. Ihr Ton wird nur kopiert. Das bleibt eine Wahl von Hand, der normale Weg ändert sich nicht.
- **Versatz an der Bewegung:** In ruhigen Einstellungen sehen viele Bilder fast gleich aus. Standbilder allein lagen an einem Film bei rund 16 % der Zeit um einige Bilder daneben, mit dem Vergleich der Bewegung bei unter 2 %.
- **Gleiche Kulisse, andere Handlung** gilt nicht als Treffer: Knappe Ähnlichkeit zählt nur, wenn sich dasselbe bewegt oder die Stelle nahtlos anschließt.

### 97. Der Player kommt zur angeklickten Stelle
26.12.2026
- **Lage:** Bei vielen Befunden stand das Video weit oben, man musste nach jedem Klick zurückscrollen.
- **Entscheidung:** Es öffnet sich unter der angeklickten Zeile. „Beide nebeneinander“ zeigt beide Fassungen in einem gemeinsamen Video, mit je einer Tonspur links und rechts. So bleibt das Bild beim Umschalten stehen, wo es ist.

### 98. Fertige Filme: Zu tun, freiwillig, Datei
26.12.2026
- **Lage:** Beim fertigen Film waren über dreißig Möglichkeiten in einem Menü mit weiteren Auswahllisten versteckt. Wer neu war, fand nichts und wusste nicht, was geändert wird.
- **Entscheidung:** Oben steht ein Satz, was als Nächstes sinnvoll ist, mit genau einem Hauptknopf. Darunter drei Bereiche: „Zu tun“ (nur was eine Entscheidung braucht), „Wenn du möchtest“ (verbessern oder eine weitere Fassung erstellen) und „Datei“.
- **Jede Möglichkeit ist eine Zeile** mit einem Satz und ihrem Knopf. Fortschritt, Rückfragen und Ergebnis erscheinen in derselben Zeile.
- **Zugeklappt ist ein Film eine Zeile:** Bild, Titel, Stand, Note. Als Überschrift steht der Titel, nicht der Dateiname, außer zwei Dateien heißen sonst gleich.
- **Zeitleiste:** Offene Stellen stehen in einer eigenen Zeile darüber, dicht beieinander liegende als eine Marke mit Anzahl. Auf der Spur selbst verdeckten sie bei schwierigen Filmen den ganzen Ton.
- **Die Note selbst ist keine Aufgabe** und steht deshalb nicht unter „Zu tun“.
- **Der bisherige Film bleibt immer liegen**, das steht über den freiwilligen Möglichkeiten.

### 99. Schnittbericht: erst das Ganze, dann die Szenen
27.12.2026
- **Lage:** Der Bericht war eine lange Liste von Zeiten und Bildern. Wo sich die Fassungen im Ganzen unterscheiden, sah man nicht.
- **Entscheidung:** Oben stehen beide Fassungen als Leisten, Bänder dazwischen verbinden, was zusammengehört. Ein Klick auf eine Lücke springt zur Szene.
- **Zusammengehöriges zusammen:** Fehlt eine Szene und läuft an derselben Stelle eine andere, stehen beide untereinander als „Verschieden“.
- **Viele kleine Unterschiede** unter 5 Sekunden sind ab 40 Stellen zuerst ausgeblendet. Der Bericht bleibt eine einzige Datei ohne Zugriff aufs Internet.

### 100. Korrekturen beim Anhören vormerken
27.12.2026
- **Lage:** Wer beim Ansehen einen Fehler hörte, musste den Schnittplan öffnen und die Stelle dort wiederfinden.
- **Entscheidung:** Im Player lässt sich der Ton einer Szene verschieben oder ein Stück Originalton wählen. Das wird vorgemerkt und danach zusammen eingebaut, ohne neue Analyse.
- **Eine Szene** ist, was nahtlos und mit fast demselben Versatz läuft. Die nächste bleibt, wo sie ist.
- **Gleich laut** ist beim Vergleichen eine Wahl und nicht die Regel, sonst blieben echte Lautstärkefehler verborgen.

### 101. Nachrichten nur, wenn sie gewünscht sind
27.12.2026
- **Entscheidung:** Fertig, Fehler, Entscheidung und Zwischenstand sind einzeln wählbar, dazu eine Ruhezeit. Was darin anfällt, kommt danach in einer Nachricht.
- **Neue Versionen** sucht DubSplice nur von selbst, wenn man es einschaltet. Dafür fragt es einmal in der Woche die Projektseite.

### 102. Tonfehler einzeln beheben, erst messen, dann eingreifen
27.12.2026
- **Lage:** Gegen ein Brummen half nur „Alten Ton auffrischen“, das die ganze Spur entrauscht.
- **Entscheidung:** Netzbrummen, Knackser und schiefe Balance sind eigene Schalter. Jede Korrektur misst zuerst und lässt die Spur unberührt, wenn sich der Fehler nicht klar zeigt.
- **Aufhellen** richtet sich nur dann nach Abschnitten des Bandes und dämpft S-Laute, wenn eine Gegenprobe an anderen Stellen desselben Films besser ausfällt.

### 103. Aufräumen nur mit Ankreuzen und Papierkorb
27.12.2026
- **Entscheidung:** DubSplice sagt, welche Quellen kein fertiger Film mehr braucht. Vorausgewählt ist nichts, gelöscht wird nie endgültig, und vor jeder Datei wird noch einmal nachgesehen.
- **Im Zweifel gebraucht:** Alles, was im Ordner eines fertigen Films liegt, bleibt, denn dort liegen auch lange Fassungen und eigene Schnitte.

### 104. Dateinamen nennen nur, was feststeht
27.12.2026
- **Lage:** Zwei verschieden lange Fassungen eines Films bekamen denselben Vorschlag. Ob eine Datei „Uncut“ ist, lässt sich an der Laufzeit nicht sicher sagen.
- **Entscheidung:** Bezeichnungen wie „Uncut“ übernimmt DubSplice nur aus dem alten Namen. Sonst unterscheidet die Laufzeit die Fassungen, und bei klarer Abweichung von der bekannten Länge steht ein Hinweis da.
- **Sprache:** Widerspricht das Gesprochene der Angabe in Datei oder Name, ist die Datei nicht angekreuzt und der Grund steht dabei.

### 105. Fremde Zuordnungen: nur Zahlen, und immer nachmessen
27.12.2026
- **Lage:** Wer dieselben zwei Fassungen hat wie jemand anderes, rechnet heute alles noch einmal.
- **Entscheidung:** Weitergegeben werden nur Zeiten. Beim Laden zählen allein bekannte Felder mit Zahlen, alles andere fällt weg.
- **Ob sie passt,** entscheidet der Ton und kein Name: Eine Messung an 24 Stellen muss übereinstimmen, dazu die Länge der Referenz.
- **Vorspulen** liefert je Datei einen festen Fehler von bis zu 59 ms. Er wird am Anfang der Datei gemessen und herausgerechnet, sonst würde ein guter Film verschoben.

### 106. Bericht: erst das Ergebnis, die Technik auf Wunsch
27.12.2026
- **Lage:** Der Bericht begann mit Dateipfaden und Kennzahlen. Was zu tun ist, stand verstreut in neun Tabellen.
- **Entscheidung:** Oben stehen Urteil, Note und der Film als Leiste mit nummerierten Befunden. Danach folgt, was zu tun ist, mit Hörprobe direkt am Befund. Alles Technische ist zugeklappt.
- **Sicherheit je Stück:** Klingt eine Synchronfassung anders gemischt, ist der Tonvergleich schwach. Stimmen das Bild und viele Messpunkte überein, gilt das Stück trotzdem als sicher. Sonst stünde bei guten Filmen fast überall „niedrig“.
- **Ältere Berichte** zeichnet DubSplice beim Öffnen neu, aus dem alten Bericht, dem Projekt und dem Verlauf. Passt etwas nicht zusammen, bleibt der alte.
- **Englisch** entsteht aus dem deutschen Bericht mit denselben Übersetzungen wie im Browser, als eigene Datei daneben.

### 107. Paket fürs Tonstudio: Stücke liegen schon an ihrem Platz
27.12.2026
- **Lage:** Schnittprogramme rechnen in ganzen Bildern. Verweist ein Clip mit eigenem Versatz in die Quelle, liegt er bis zu 20 ms daneben.
- **Entscheidung:** Die Stücke stehen abwechselnd in zwei durchgehenden Dateien, auf den Abtastwert genau und mit bis zu 2 s Überstand. Im Projekt haben Clip und Datei dieselbe Zeit, gerundet wird nur der Schnitt.
- **Format:** Das XML von Final Cut Pro 7 öffnen Resolve und Premiere, Reaper bekommt sein eigenes. Für Pro Tools liegen gleich lange WAV-Dateien und eine Markerliste bei.
- **Keine Pfade** in den Projekten, damit sich das Paket ohne Benutzernamen weitergeben lässt. Das Programm fragt dafür einmal nach dem Ordner.

### 108. Spiegelverkehrte Einstellungen nur für den Vergleich umdrehen
27.12.2026
- **Lage:** Manche Fernsehfassung zeigt einzelne Einstellungen seitenverkehrt. Der Bildvergleich hielt sie für andere Szenen.
- **Entscheidung:** Jede Einstellung, die normal nicht passt, wird auch gespiegelt gesucht. Umgedreht wird sie nur, wenn das klar besser passt und die Stelle dort liegt, wo auch ihre Nachbarn liegen.
- **Gemessen:** Am Beispielfilm fünf echte Einstellungen, an acht anderen Filmen keine einzige falsche. Der fertige Film behält das Bild der Referenz, dort ist nichts gespiegelt.

### 109. Kontrolle: Schritt für Schritt oder frei
27.12.2026
- **Lage:** Der Editor lag zugeklappt am Ende der Kontrolle. Ein geübter Nutzer hielt ihn für abgeschafft. „Anhören“ spielte nur den Ton zu zwei Standbildern, das sah nach einem Fehler aus.
- **Entscheidung:** Oben steht ein Umschalter, der sich den gewählten Weg merkt. „Ansehen“ spielt beide Bilder nebeneinander mit dem neuen Ton.

### 110. Originalstellen dürfen nicht aus dem Film herausstechen
27.12.2026
- **Lage:** Zwei Regler hoben eingesetzte Originalstellen nacheinander an, zusammen um bis zu 37 dB. In einem fertigen Film lief eine Szene von fast vier Minuten 13 dB lauter als alles ringsum.
- **Entscheidung:** Zum Schluss wird jedes Stück mit der Minute davor und danach verglichen. Ist es mehr als 6 dB lauter und zugleich mehr als 6 dB stärker angehoben, als sich die Fassungen dort unterscheiden, bekommt es genau diesen Unterschied.
- **Nur leiser, nie lauter:** Laute Szenen des Originals bleiben laut. An elf geprüften Filmen ändern sich drei, alle an Stellen, die nachweislich zu laut waren.

### 111. Berichte schicken nur Testende, mit eigenem Code
27.12.2026
- **Entscheidung:** Empfänger ist ein privates GitHub-Repository, jeder Bericht wird dort ein Eintrag. Ein eigener Server ist damit unnötig.
- **Zugangscode:** Er enthält Repository und Schlüssel und kommt vom Empfänger. Im öffentlichen Quelltext steht davon nichts, und jeder Code lässt sich einzeln sperren.
- **Kein stiller Versand:** Vor jedem Senden ist zu sehen, was hinausgeht. Ist das Repository öffentlich, verweigert DubSplice das Senden.
- **Grenze:** Wer einen Code hat, kann auch die Berichte der anderen lesen. Sie enthalten deshalb keine Filmnamen, Ordner, Benutzernamen und keinen Ton.

### 112. Unter Windows liest Windows die Schrift
28.12.2026
- **Lage:** Schilder, Titel und Bild-Untertitel brauchten unter Windows das Programm tesseract, das kaum jemand hat. Ein Nutzer blieb daran hängen.
- **Verworfen:** PowerShell zu starten. Virenscanner melden unsignierte Programme, die das verdeckt tun, siehe Entscheidung 74. tesseract mitzuliefern hätte das Paket vergrößert.
- **Entscheidung:** PyWinRT spricht die Texterkennung von Windows im eigenen Prozess an, zusammen unter 0,5 MB. Wer tesseract installiert hat, behält es.

### 113. Der Editor zeigt zuerst und prüft danach
28.12.2026
- **Lage:** Ein geübter Tester fand den Editor der alten Fassung besser: schneller Überblick, einzelne Stücke verschieben, Änderungen sofort da. Im Browser wartete jede Änderung auf die Prüfung aller Sätze. Verschobene Schnitte lagen in einer eigenen Liste und gingen verloren, wenn danach etwas anderes geändert wurde.
- **Entscheidung:** Alle Änderungen stehen in einer Liste und werden in ihrer Reihenfolge angebracht, die spätere gilt. Zu sehen sind sie sofort, geprüft wird, sobald gerade nichts mehr kommt. Jede Änderung liegt gleich auf der Platte.
- **Nebenwirkung:** Hinweise zu Sätzen erscheinen etwa eine Sekunde nach der Änderung.

### 114. Das Tempo wird am Ton geschätzt, nicht an der Stückliste
28.12.2026
- **Lage:** Die erste Erkennung übersah einen verdeckten Tempofehler. Eine zweite Schätzung aus der fertigen Stückliste lag um 100 ppm daneben und machte den Testfilm schlechter.
- **Entscheidung:** Geschätzt wird aus den einzelnen deutlichen Messungen am Ton. Neu gerechnet wird höchstens einmal.
- **Offen:** Der Film des Testers lag nicht vor, geprüft ist an einem Nachbau mit derselben Störung.

### 115. Zwei Ansichten statt weniger Funktionen
28.12.2026
- **Lage:** Tester fanden das Programm überladen. Andere nutzen gerade die Werkzeuge.
- **Entscheidung:** „Einfach“ blendet aus, was für den Weg von zwei Fassungen zum fertigen Film nicht nötig ist. Entfernt wird nichts. Führt die Hilfe zu etwas Ausgeblendetem, schaltet die Seite auf „Profi“ um und sagt es.
- **Nebenwirkung:** Einstellungen aus „Profi“ gelten auch in „Einfach“. Darauf weist die Seite hin.

### 116. „Neuer Film“ ist ein Weg in Schritten, kein Formular
28.12.2026
- **Lage:** Auf der Seite standen Quellen, Prüfungen, Einstellungen und Start gleichrangig untereinander. Was Pflicht ist und was nicht, war nicht zu sehen.
- **Entscheidung:** Erst die Quellen (Schritte 1 und 2), danach prüfen, einstellen, erstellen. Pflicht ist nur Schritt 1. Grün heißt „hier ist etwas gemacht“, grau „kannst du überspringen“, gelb „bitte ansehen“. Einen Knopf „Fortfahren“ gibt es nicht: Er hätte keine Wirkung, und freiwillige Schritte sähen unerledigt aus.
- **Schnelltest:** Er beginnt nur auf Knopfdruck. Von selbst zu starten war ausprobiert und wurde verworfen: Er liest beide Tonspuren und belastet den Rechner, ohne dass jemand darum gebeten hat.
- **Profile:** Vorlagen legen nur einen Teil fest. Jede beginnt beim eigenen Stand vor dem ersten Profil, sonst hinge das Ergebnis davon ab, was man vorher angeklickt hat.

### 117. Der Editor sieht wieder aus wie bei DubSync 2.1
28.12.2026
- **Lage:** Der eigene Editor konnte mehr, war aber nicht zu durchschauen. Tester vermissten den Überblick aus DubSync 2.1 von xXMoMoHXx: Farben für die Quellen, eine Zeile für die Sicherheit, alles auf einem Schirm.
- **Entscheidung:** Aufbau und Handgriffe folgen dem Vorbild (GPL 3), darunter arbeitet weiter unsere Schnittliste. Seltenes steht unter „Mehr“ und „Listen und weitere Werkzeuge“. Der Editor öffnet sich von selbst.
- **Farben:** Dieselben Werte wie bei DubSync 2.1, auch die Ampel in der Zeile „Sicherheit“. Rot heißt dort „bitte anhören“, nicht „falsch“. Die Zeile erklärt sich beim Darüberfahren selbst.
- **Tasten:** 1, 2 und 3 schalten wieder um, was zu hören ist. Die Quelle wechseln jetzt D, O und S.

### 118. Werkzeuge wie im Schnittprogramm
28.12.2026
- **Lage:** Tester mit Erfahrung in Nuendo wünschen Schere, Kleben, Fades und Werkzeuge auf Tasten.
- **Tasten:** Videoprogramme sind sich nicht einig: Premiere nimmt V, C und Y, DaVinci Resolve A und B, Nuendo und Cubase 1, 3 und 4. Vorgabe sind V, C, G, Y und F nach Premiere, die Belegung von Nuendo gibt es mit einem Klick.
- **Teilen** ist zuerst nur ein Strich auf der Zeitleiste. Eine Überblendung einer Spur mit sich selbst wäre zu hören. Erst wer ein Teilstück ändert, macht daraus einen Schnitt.
- **Fades** gehören zum Rand und wandern mit dem Schnitt. Sie laufen durch dieselbe Verstärkung wie die Lautstärkekurve, damit Vorschau und fertiger Film gleich klingen.

### 119. Der Platz im Editor gehört Bild und Spuren
28.12.2026
- **Lage:** Auf großen Schirmen war das Bild oben und unten abgeschnitten, daneben und darüber blieb viel leer, und für die Spuren musste man rollen.
- **Entscheidung:** Alles gehört auf einen Schirm. Bild und Regler bekommen die Höhe, die neben Werkzeugen und Spuren übrig bleibt, bei niedrigen Fenstern werden die Spuren flacher. Der Rahmen nimmt die Form des Bildes an.
- **Kopf:** Stand, Name, Warnung, Umschalter und „Übernehmen und Film erstellen“ stehen neben dem Bild. Die Menüleiste lässt sich am Griff ausblenden.
- **Aufteilung:** Ein Zieher zwischen Bild und Spuren, denn beim Suchen zählt das Bild, beim Schneiden zählen die Spuren.
- **Rechts vom Bild** drei Gruppen: ausgewähltes Stück, Ändern, ganzer Film. Darunter die Bedienhinweise.
- **Andere Aufträge** und fertige Filme sind im Editor ausgeblendet, ein Knopf ganz unten holt sie zurück.

### 120. Handgriffe zeigen vorher, was sie tun
28.12.2026
- **Vorschau:** Jedes Werkzeug zeigt unter dem Zeiger die Stelle und sagt, was ein Klick bewirkt. Danach muss niemand mehr raten und zurücknehmen.
- **Regler:** Links weniger, rechts mehr, in der Mitte der Wert zum Eintippen, für Lautstärke und Versatz gleich.
- **Pegelsprung:** Der Knopf ändert das kürzere der beiden Stücke um den gemessenen Wert. Von selbst geschieht nichts, denn oft ist der Film so abgemischt.
- **Leertaste** spielt immer ab oder hält an. Knöpfe bedient man mit der Eingabetaste.
- **Befunde** stehen im Editor in einfachen Worten, der genaue Satz beim Darüberfahren und im Protokoll. So bleiben alte Projekte lesbar und die Fehlersuche genau.
- **Kein Zucken:** Meldungen liegen über dem Bild, Knöpfe behalten ihre Breite.
- **Nur für den Schreibtisch:** Schmale Fenster und Handys werden im Editor nicht eigens berücksichtigt.

### 121. Ein Baustein für Dehnen, Wiederholen, Kopieren und die zweite Ebene
28.12.2026
- **Lage:** Tester wünschen Dehnen, Verlängern durch Wiederholen, Kopieren und eine Spur für Atmo.
- **Entscheidung:** Alles ist ein „eigenes Tonstück“ mit Quelle, Ziel, Art, Lautstärke und Fades, das ersetzt oder dazukommt (`ownclips.py`). Die Schnittliste bleibt, wie sie ist, die Analyse merkt nichts davon.
- **Gleicher Klang:** Vorschau und fertiger Film mischen mit derselben Klasse, erst was ersetzt, dann was dazukommt.
- **Schlusskontrolle:** Wo eigene Stücke liegen, gibt es keinen Vergleich mit den Quellen, dort prüft sie nicht.
- **Grenzen:** halbe bis doppelte Länge, Vorlagen bis zwei Minuten, zusammen 400 Sekunden, damit der Speicher reicht.

### 122. Tasten und Ansicht liegen auch in DubSplice
28.12.2026
- **Lage:** Eigene Tasten merkte sich nur der Browser. In einem anderen Browser, nach dem Löschen der Browserdaten oder auf einem anderen Port galt wieder die Vorgabe.
- **Entscheidung:** Sie stehen zusätzlich in den Einstellungen (`/api/look`). Beim Öffnen gilt, was DubSplice weiß, Neues aus dem Browser wird übernommen. Auch Gelöschtes bleibt vermerkt, sonst brächte ein anderer Browser die alten Tasten zurück. Zugangsschlüssel und Angaben zu einzelnen Filmen bleiben im Browser, das Handy behält seine eigene Ansicht.

### 123. Herausschneiden erst ganz am Schluss und ohne Neukodieren
29.12.2026
- **Lage:** Ein Intro oder Werbung ließ sich im Editor nur stumm schalten, das Bild blieb.
- **Entscheidung:** Alles rechnet weiter in der Zeit des ganzen Films: Editor, Projekt, Schlusskontrolle, Bericht und die Liste „Fertig“. Erst die geprüfte Datei wird geschnitten (`cutout.py`), `file_time` übersetzt danach. So bleibt jede Änderung rückgängig zu machen, und keine Prüfung muss von Schnitten wissen.
- **Preis:** Hinter einem Schnitt muss ein Schlüsselbild kommen. An acht Filmen lag es bei DVD-Material höchstens 0,4 s vor dem gewünschten Ende, bei H.264 meist 0,5 bis 2 s, höchstens 4,8 s. Der Editor zeigt das wirkliche Ende und bietet das nächste Bild dahinter an.
- **Ton und Bild:** An acht echten Filmen mit je vier Stücken lagen beide nach dem Schnitt auf 0,0 ms so zueinander wie vorher, gemessen an den Zeitstempeln wiedererkannter Pakete. Vor einer Naht hört das Bild an einer abgeschlossenen Gruppe auf, das sind bis zu 0,1 s früher als der Ton.
- **Nicht möglich:** Werkzeuge, die am fertigen Film nach der Zeit der Projektdatei arbeiten, sind bei geschnittenen Filmen aus. Der Editor geht.

### 124. Löschen nimmt nur den Ton, Verschieben bewegt den Block
29.12.2026
- **Lage:** Ein Tester suchte in 3.6 vergeblich, wie man ein Teilstück löscht und das nächste heranzieht. „Verschieben“ bewegte nur den Ton im Stück, zu sehen war das allein in der unteren Spur. In 3.7 schnitt Entf dagegen Bild und Ton heraus.
- **Entscheidung:** Entf leert das Stück, das Bild und die Nachbarn bleiben. Herausschneiden liegt auf dem Knopf und auf Umschalt und Entf. „Verschieben“ zieht im Ergebnis den ganzen Block, wo er lag, bleibt es still. Er rastet zuerst an Kanten ein, sonst bliebe neben der Abspielstelle eine winzige Lücke. Nur Blöcke der Synchronfassung lassen sich verschieben, das Original gehört zum Bild.
- **Listen:** Sätze und Übergänge spielten Ausschnitte ab, ohne dass die Zeitleiste folgte. Im Editor springt jetzt jede Zeile dorthin, und eigene kleine Zeitleisten in der Liste entfallen.

### 125. Ein direkter Weg ins Schnittprogramm
29.12.2026
- **Lage:** Ein Nutzer fand DubSplice zunehmend unübersichtlich. Ihm reicht, dass es die Schnitte findet, fertig macht er sie im gewohnten Programm. Dafür musste er bisher Kontrolle, fertigen Film und den Export unter „Fertig“ durchlaufen.
- **Entscheidung:** Der Schritt „Wie fertigstellen?“ steht gleich nach den zwei Dateien und kennt zwei Wege, „Fertiger Film“ und „Für mein Schnittprogramm“. Der zweite schreibt nur einen Ordner mit Bild, Tonstücken, genau einer Projektdatei und der Prüfliste. Die Projektdatei von DubSplice liegt mit darin, so führt ein Weg zurück in den Editor.
- **Dazu:** Die Leiste „Erstellen“ klebt nicht mehr am unteren Rand, beim Vergrößern deckte sie fast die halbe Seite zu. Es bleibt eine schmale Zeile mit Name und Knopf, solange der Abschnitt nicht zu sehen ist.

### 126. Dialog und Geräusche berichtigen gemeinsam
29.12.2026
- **Lage:** Bei einem Film mit vielen kleinen Sprüngen meldete DubSplice acht versetzte Dialogstellen, an denen auch die Geräusche den Versatz bestätigten. Berichtigt wurden sie nicht, und die Note war trotzdem 89.
- **Entscheidung:** Zeigen Sprechrhythmus und Geräusche denselben Versatz, wird die Stelle umgelegt. Mindestens drei einzelne Messungen müssen klar sein, und danach muss weniger Dialog versetzt sein als vorher. Handarbeit bleibt unberührt. Verlegt die Nachmessung etwas und passt der Dialog erst danach schlechter, wird das zurückgenommen.
- **Gemessen:** An 16 Filmen änderte sich im Bestand nur eine Stelle, dort war der Dialog vorher versetzt. Mit absichtlich verschobenen Stücken blieben 3112 statt 3390 Sekunden falsch.
- **Note:** Bestätigter Versatz kostet 6 Punkte je Stelle und mehr, je länger er dauert. Ab drei Stellen ist die Gesamtnote auf 70 begrenzt.

### 127. Läuft das Bild ohne Schnitt durch, gilt das Bild
29.12.2026
- **Lage:** Dieselbe Synchronfassung von zwei DVDs nachgerechnet. Das Bild ist in beiden gleich, vom Anfang bis zum Ende, bei gleichem Tempo. Die Musik der Synchronfassung liegt aber Szene für Szene etwas anders als im Original. DubSplice folgte der Musik, weil sie am klarsten zu messen ist, las daraus ein falsches Tempo, machte 67 Schnitte und schob dabei Dialoge um bis zu eine Sekunde vom Bild weg.
- **Entscheidung:** Wirken mindestens 40 Sekunden Dialog versetzt, wird das Bild über den ganzen Film geprüft. Liegt es auf einer einzigen Geraden und sind die Stimmen dort klar besser, beginnt die Analyse neu, mit dem Tempo des Bildes und ohne Schnitte. An diesem Film sank der versetzte Dialog von 246 auf 0 Sekunden.
- **Vorsicht:** Sitzen die Dialoge schon, wird gar nicht erst gefragt. Ein einziger echter Schnitt im Bild genügt, und es bleibt beim bisherigen Weg.
- **Note:** Der Dub Doctor wertet abweichende Musik dann nicht als Fehler, solange der Ton an einem Stück läuft.

### 128. Eine Kontrolle statt drei
29.12.2026
- **Lage:** Neben dem Editor gab es „Schritt für Schritt“ mit eigenen Antworten und eine verkleinerte Ansicht fürs Handy. Tester fanden den geführten Weg umständlich, den Editor dagegen genau und schnell.
- **Entscheidung:** Es bleibt der Editor. Die Liste „Offene Stellen“ übernimmt, was gefehlt hat: Wichtiges zuerst, gleiche Befunde auf einmal, die eigenen Antworten mit „Wieder öffnen“. Auch ohne Dialogprüfung gibt es jetzt eine Zeitleiste.
- **Handy:** Der Zugang im WLAN entfällt. Gearbeitet wird am PC, und ein Zugang weniger ins Netz ist auch sicherer. Meldungen aufs Handy bleiben.

### 129. Kapitel gehören dem Film
29.12.2026
- **Lage:** War etwas aus dem Original eingesetzt, standen zwischen den Kapiteln Marken wie „Englisch eingefügt #1“. Ein Nutzer hat sie übersehen und zwei Filme damit weitergegeben.
- **Entscheidung:** Kapitel kommen unverändert mit. Was wo eingesetzt ist, steht im Schnittbericht. Hat der Film keine Kapitel, kommen sie wie bisher aus der anderen Fassung oder von Szenenwechseln.

### 130. Eine Richtung für alle Dialogmessungen
29.12.2026
- **Lage:** Rhythmus und Bedeutung messen beide, wie weit ein Dialog daneben liegt. Die Prüfung nach der Bedeutung nannte die Richtung verkehrt herum. Die Meldung sagte „zu spät“, wo der Ton zu früh kam. Automatisch verschoben wurde danach nichts, wer aber der Meldung folgte, schob den Ton weiter weg.
- **Entscheidung:** Überall gilt: positiv heißt zu spät. Ein Test vergleicht beide Messungen an derselben Stelle. Was die Bedeutung ergab, gilt nach einer Änderung weiter, solange der Ton dort gleich liegt. So kommt die Stelle nach „Rückgängig“ wieder.

### 131. Ohne Bild gilt die Lage davor und danach
29.12.2026
- **Lage:** Ist die Tonquelle eine reine Tondatei, blieb in Lücken über 3 Sekunden meist das Original, wenn die Geräusche nichts bestätigten. Bei einer VHS-Aufnahme waren das rund zehn Blöcke, obwohl der Synchronton dort vorhanden war und saß.
- **Entscheidung:** Liegt der Ton davor und danach auf 0,35 s gleich, fehlt dort nichts, und die Fassung läuft in Stufen von höchstens 40 ms durch. Heben sich zwei Schnitte auf, wäre das falsch: Passt der Sprechrhythmus woanders deutlich besser, bleibt das Original. Gibt es ein Bild, entscheidet weiter das Bild.
- **Gemessen:** 12 Filme ohne Bild zugeordnet und mit dem Ergebnis samt Bild verglichen. 1336 s Original wurden ersetzt, 1300 s davon richtig, 9 s mit falschem Versatz, bei 27 s wäre das Original richtig gewesen. Mit Bild ändert sich nichts.

### 132. Untertitel bearbeiten, aber nur auf Wunsch
29.12.2026
- **Lage:** Nutzer wollten Untertitel im Editor ändern, vor allem an Stellen, die im Original laufen. Der Editor soll dabei nicht voller werden.
- **Entscheidung:** Eine Liste „Untertitel“ neben den anderen. Erst wer sie öffnet und einen Anfang wählt, bekommt die Zeile zum Ziehen. Die Änderungen laufen über dasselbe Rückgängig wie alles andere, stehen aber nicht einzeln unter „Änderungen“. Decken sie nur die Stellen im Original ab, wird die Spur „Forced“ und ersetzt die automatische.

### 133. Die Analyse liegt sofort auf der Platte
29.12.2026
- **Lage:** Wer den Editor schloss oder das Programm neu startete, wartete auf eine neue Analyse, obwohl sich nichts geändert hatte.
- **Entscheidung:** Vor der Kontrolle kommt die fertige Analyse in den Datenordner, höchstens zehn. Sie gilt für dieselben Dateien, Einstellungen und Programmversion. Ist der Film geschrieben, verschwindet sie, ab dann gilt das Projekt neben dem Film.

### 134. Stotternder Ton wird Original
29.12.2026
- **Lage:** Steht im Original lange fast dasselbe Bild und zeigt die andere Fassung es nur kurz, wurde dieses kurze Stück bis zu zehnmal hintereinander daruntergelegt.
- **Entscheidung:** Ab dreimal hintereinander läuft statt der Wiederholungen das Original. Verglichen an rund 30 Filmen: Es greift bei 5, je 3 bis 26 Sekunden, und nirgends sonst. Nachtrag 30.12.2026: Verglichen war nur die Schnittliste, nicht der ganze Auftrag. Fand sich für die Stelle kein anderer Synchronton, brach die Analyse ab (3.8.3 bis 3.8.5). Seitdem läuft ein Test durch den ganzen Auftrag.

### 135. Wer eine falsche Stelle hört, bekommt Vorschläge statt Regler
29.12.2026
- **Lage:** Versetzte Stellen sind die häufigste Rückmeldung. Die Automatik verwirft, was sie nicht sicher weiß, und von Hand war es mühsam, Versatz und Grenzen zu finden.
- **Entscheidung:** „Hier stimmt’s nicht“ misst nur rund um die Abspielstelle und zeigt auch schwächere Treffer, denn dort entscheidet ein Mensch. Von selbst ändert sich nichts, deshalb kann kein Film schlechter werden. An 140 absichtlich verschobenen Stellen in 10 Filmen lag die richtige Lage zu 94 % unter den drei Vorschlägen, zu 85 % an erster Stelle. Die Grenzen stimmten zu 71 % auf eine Sekunde. Am schwächsten ist es bei Filmen, die fast nur über das Bild zugeordnet sind.

### 136. Eigens angelegte Musik entscheidet nicht über die Lage
29.12.2026
- **Lage:** Bei einem Film wanderten Musik und Geräusche der Synchronfassung um rund 0,25 s hin und her, während Bild und Stimmen überall passten. „Hier stimmt’s nicht“ folgte den Geräuschen und riet an 15 von 19 richtigen Stellen zu einer Verschiebung.
- **Entscheidung:** Schwanken die Geräusche innerhalb durchgehender Stücke um mehr als 0,12 s, zählen sie nur noch ein Fünftel, und Verschiebungen unter 0,2 s werden nur vorgeschlagen, wenn ein Stück daneben genau so liegt. Ergebnis: 0 statt 15 falsche Vorschläge, verschobene Stellen dort häufiger gefunden. In 10 anderen Filmen lag die Schwankung höchstens bei 0,07 s, dort bleibt alles gleich.

### 137. Der Editor spielt nichts von selbst
29.12.2026
- **Lage:** Nach jeder Änderung lief der Film los, Strg und Mausrad vergrößerte neben den Spuren die ganze Seite. Ein Tester fand beides störend. Schnittprogramme machen beides nicht.
- **Entscheidung:** Nach einer Änderung bleibt alles stehen, auch der Zeiger. „Änderungen gleich anspielen“ gibt es weiter als Haken. Strg und Mausrad zoomt im ganzen Editor die Zeitleiste. Klingt das Original eindeutig nach einer anderen Sprache als eingestellt, gilt die gehörte.

### 138. Schließen verliert nichts
29.12.2026
- **Lage:** „Später weitermachen“ war versteckt und erschien nur, wenn ein anderer Film wartete. Nach dem Wiederöffnen fehlten Lesezeichen und die Liste der eigenen Änderungen, sie steckten fest im Schnittplan.
- **Entscheidung:** „Schließen“ steht immer neben „Film erstellen“, in der Liste heißt es „Weiter bearbeiten“. Ins Projekt kommen zusätzlich der Vorschlag und jede Änderung einzeln, bis der Film geschrieben ist. Wer weiter bearbeitet, kommt vor wartende Analysen, denn das Öffnen braucht keine neue.

### 139. Die Lange Fassung zeigt erst, was hineinkommt
29.12.2026
- **Lage:** Eingesetzt wurde jede Szene, die der Schnittplan nicht verwendet. Lief an einer Stelle der Originalton, etwa weil eine Szene umgestellt ist, kam sie doppelt. Was vor dem ersten und nach dem letzten gemeinsamen Bild liegt, fehlte stillschweigend, stand aber im Schnittbericht.
- **Entscheidung:** Jede Szene wird mit dem ganzen Film verglichen, Bild und Bewegung zusammen. An 9 Filmen: 43 von 54 nachgestellten Doppelten sicher erkannt, 4 als „vielleicht“ markiert, keine an falscher Stelle. Danach entscheidet der Nutzer an einer Liste mit Bild und Video. Doppelte und die Ränder (oft Logo, Abspann, Werbung) sind dort genannt, aber nicht angehakt. Der Schnittbericht rechnet mit den Zeiten des neuen Films.

### 140. Eine Zeile sagt, ob noch Synchronton übrig ist
30.12.2026
- **Lage:** Ob eine Langfassung lohnt, ließ sich nur aus dem Bericht ableiten. Ein Tester wünschte sich eine einfache Antwort und klarere Namen.
- **Entscheidung:** Beim fertigen Film steht der Anteil des verwendeten Synchrontons. Szenen mittendrin zählen einzeln, Anfang und Ende getrennt, denn dort ist es meist Logo oder Abspann. „Ansehen“ öffnet die Szenenauswahl. Aus „Lange“ und „Kurze Fassung“ werden „Langfassung (Composite)“ und „Kurzfassung“, beide mit derselben Auswahl.

### 141. Die Zeitleiste zeichnet auf Vorrat
30.12.2026
- **Lage:** Beim Schieben wanderten die Blöcke sofort, Wellen und Bilder erst mit der nächsten Antwort des Programms. In 60 von 60 Bildern standen sie still.
- **Entscheidung:** Geladen wird je ein Ausschnitt mehr nach links und rechts, beim Schieben wandert das Gezeichnete mit. Wellen sind je Farbe ein einziger Pfad statt Tausender Rechtecke, das halbiert die Zeit je Bild.

### 142. Der Splitscreen ist ein einziges Bild
30.12.2026
- **Lage:** Beide Fassungen nebeneinander gab es nur beim fertigen Film und im Editor als Ausschnitt von sechs Sekunden.
- **Entscheidung:** Das Programm setzt beide Bilder zusammen und schickt sie als einen Strom. Zwei Videos im Browser liefen auseinander, und Springen, Schleife und eigenes Fenster bräuchten alles doppelt. Rechts springt das Bild mit dem Ton. Was die andere Fassung nicht hat, bleibt schwarz. Der Ausschnitt entfällt, wo der Splitscreen geht.

### 143. Bedienung im eigenen Fenster, aber nicht unter dem Bild im Editor
30.12.2026
- **Lage:** Das eigene Fenster und sein Vollbild zeigten nur das Bild. Zum Anhalten musste man zurück in den Editor.
- **Entscheidung:** Dort erscheint mit der Maus eine Leiste und verschwindet nach drei Sekunden. Sie steuert den Editor, damit beide Fenster nie Verschiedenes zeigen, und reicht alle Tasten weiter. Im Editor selbst kommt keine zweite Leiste unter das Bild: Dieselben Knöpfe stehen direkt darunter.

### 144. Die Kanten einer eingesetzten Szene gehören zusammen
30.12.2026
- **Lage:** Ein Tester meldete kleine Dopplungen in der Langfassung. Anfang, Ende und Einsatzstelle rückten einzeln auf den nächsten Kameraschnitt. Rückte nur eines, liefen Bilder doppelt oder fehlten. Außerdem galt als neu, was im Film nur mit anderem Ton läuft.
- **Entscheidung:** Alle drei werden gemeinsam am Bild bestimmt. An 131 nachgestellten Kanten aus 17 Filmen sind 114 statt 42 bildgenau, in keinem Film weniger als vorher. Zeigt der Film neben der Einsatzstelle weiter dasselbe Bild, zählt das Bild und nicht der Ton. Sehen beide Fassungen zu verschieden aus, rücken Anfang und Ende gemeinsam mit der Stelle.
- **Gespiegelt:** Szenen werden auch spiegelverkehrt gesucht. Von 60 umgedrehten Stücken aus drei Filmen fanden sich 51, keines an falscher Stelle. Sehen beide Fassungen sehr verschieden aus, sind es deutlich weniger.

### 145. Laufwerke nicht ansprechen, nur zählen
30.12.2026
- **Lage:** Unter Windows prüfte jedes Öffnen eines Ordners alle Buchstaben von A bis Z. Schlafende Platten und getrennte Netzlaufwerke hielten es auf.
- **Entscheidung:** Windows nennt die vergebenen Buchstaben, ohne die Laufwerke zu wecken.

### 146. Übergänge von Hand einstellen, ohne zweiten Editor
30.12.2026
- **Lage:** Sehen beide Fassungen sehr verschieden aus, trifft keine Automatik jeden Übergang. Tester wünschten sich dafür einen Editor.
- **Entscheidung:** In der Szenenauswahl zeigt jede Szene auf Wunsch die letzten fünf Bilder vor und die ersten fünf nach dem Übergang. Doppelte sieht man so sofort, vier Knöpfe verschieben bildweise. Dasselbe gilt für Kurzfassung und Werbung. Die Vorschau liest die Bilder mit demselben Filter wie das Schreiben.

### 147. Das Bild darf eine Strecke umlegen, der Ton hat das letzte Wort
30.12.2026
- **Lage:** Ein Tester fand eine halbe Minute, in der der Ton drei Sekunden neben dem Bild lag. Die Schlusskontrolle vergleicht jedes Stück nur im Mittel: Von 69 Sekunden passten 42, das ergab 79 % und galt als gut.
- **Entscheidung:** Verglichen wird Sekunde für Sekunde. Umgelegt wird eine Strecke ab acht Sekunden, wenn das Bild jetzt klar nicht und anderswo sehr gut passt, die Geräusche nicht an der jetzigen Lage festhalten und danach nichts doppelt läuft. An 29 Schnittplänen fertiger Filme bleiben 26 unverändert. Wo die Geräusche die jetzige Lage stützen, ragen sie mindestens viermal aus dem Zufall, an den umgelegten Strecken höchstens 2,7-mal.

### 148. Andere Originalspuren sind Zeugen
30.12.2026
- **Lage:** Gemessen wurde nur gegen die gewählte Originalspur. Hat sie andere oder schwache Geräusche, etwa weil sie selbst eine Synchronfassung ist, bleibt vieles ungenau.
- **Entscheidung:** Enthält die Datei weitere Sprachen mit denselben Geräuschen, helfen sie beim Nachmessen. Ein leichter Versatz zwischen den Spuren wird vorher herausgerechnet, und wo die gewählte Spur deutlich ist, gilt sie. Nachgemessen wird, bis sich nichts mehr bewegt. Am schwierigsten Testfilm liegen 89 statt 68 % der messbaren Stellen auf 0,1 s genau. An 29 Schnittplänen wird der versetzte Dialog nirgends mehr, an drei deutlich weniger. Neue Schnitte wandern danach in Sprechpausen: Dort sind 23 statt 44 mitten im Wort.

### 149. Rauschen ist nur, was immer da ist
30.12.2026
- **Lage:** Eingesetzte Stücke bekommen das Bandrauschen ihrer Umgebung. Bei einer DVD galten leise Szenen als Rauschen, und dem Original wurde Rauschen beigemischt, das es nirgends gab.
- **Entscheidung:** Rauschen kann nicht lauter sein als die ruhigsten Stellen der Fassung.

### 150. Untertitel: Was überhört wurde, wird nachgelesen
30.12.2026
- **Lage:** Ein Tester vermisste Dialoge. Der Vorfilter hält Stimmen unter Musik und Lärm für Geräusche, solche Abschnitte las die Erkennung nie.
- **Entscheidung:** Wo nach dem ersten Durchgang nichts steht und es nicht still ist, wird ohne Vorfilter gelesen. Dafür gilt nur, was die Erkennung sicher versteht, typische Erfindungen und Wiederholungen fallen weg. Verglichen mit echten Untertiteln an je 15 Minuten aus sieben Filmen haben 79 bis 98 % der Zeilen Text, vorher 52 bis 97 %.

### 151. Die Langfassung gibt es auch als Projekt
30.12.2026
- **Lage:** Für ein wirklich sauberes Composite wollen Tester ein Schnittprogramm. Ein eigener Video-Editor wäre ein zweites Programm im Programm.
- **Entscheidung:** Dieselbe Szenenauswahl legt auf Wunsch ein Projekt für DaVinci Resolve, Premiere Pro und Shotcut an. Die andere Fassung liegt dort schon in Tempo, Bildrate und Ausschnitt des Films, beide Filme sind ganz dabei, damit sich jede Kante ziehen lässt.

### 152. Das Bild wird nur dort neu kodiert, wo es sein muss
30.12.2026
- **Lage:** Lang- und Kurzfassung kodierten den ganzen Film neu. Das kostete etwas Qualität und bei einer Langfassung 19 Minuten. Tester kennen von anderen Programmen, dass es auch ohne geht.
- **Entscheidung:** Der Film wandert in Stücken von Schlüsselbild zu Schlüsselbild unverändert in die neue Datei. Neu entstehen eingesetzte Szenen und die Bilder zwischen Schnitt und Schlüsselbild, mit eigener Kennung im Bildstrom. Ein übernommenes Stück beginnt nur dort, wo der Film wirklich neu ansetzt (IDR): Bei offenen Bildgruppen sieht ffmpeg über Verweise auf fehlende Bilder hinweg, andere Geräte vielleicht nicht.
- **Gemessen:** Eine ganze Langfassung mit 22 Szenen dauert 6 statt 19 Minuten, alle 141 974 Bilder des Films liegen an ihrem Platz. Eine Kurzfassung mit 88 Minuten Film dauert etwa eine Minute.
- **Grenze:** Nur H.264, progressiv, 8 Bit, feste Bildrate. Alles andere geht den bisherigen Weg. Ein Haken schaltet das Verfahren ab, falls ein Fernseher an den Nahtstellen stockt.

### 153. Schneller, ohne am Ergebnis zu drehen
31.12.2026
- **Lage:** Eine Analyse von 90 Minuten Film dauerte auf einem M4 Pro gut drei Minuten. Gemessen wurde, worauf der Ablauf wartet.
- **Entscheidung:** Die Bilder werden schon gelesen, während die Tonspuren dran sind. Stimmen und Tonverlauf beider Fassungen entstehen gleichzeitig. Die Suche nach gespiegelten Einstellungen schaut zuerst dort nach, wo die Nachbarn liegen, und nur sonst im ganzen Film. Bei „Andere Programme vorlassen“ läuft weiter alles nacheinander.
- **Gemessen:** Drei Filme ohne Zwischenspeicher brauchen bis zum Editor 148, 168 und 183 statt 189, 209 und 236 Sekunden. An 14 ganzen Filmen sind die Schnittpläne gleich, an 28 auch die gefundenen gespiegelten Einstellungen.
- **Verworfen:** Filme in Abschnitten zugleich lesen bringt kaum etwas, und bei 1080p kamen andere Bilder heraus. Weniger Bilder zu lesen ginge auf Kosten der Genauigkeit.

### 154. Jede weitere Tonspur bekommt ihren eigenen Versatz
31.12.2026
- **Lage:** Ein Tester passte eine DVD mit mehreren Spuren an. Deutsch saß, Englisch lag stellenweise daneben, obwohl auf der DVD alles zusammenpasst. Alle weiteren Spuren bekamen die Schnitte der ersten, auch die, die nur deren kleine Lücken ausgleichen.
- **Entscheidung:** Jede weitere Spur wird für sich an der Referenz und an der fertigen neuen Spur gemessen. Weicht sie über mindestens zwei Sekunden um mehr als 20 ms ab, bekommt sie eigene Schnitte. Passt sie, oder lässt sie sich nicht sicher messen, bleibt alles wie bisher.
- **Grenze:** Geprüft an künstlichen Filmen. Die DVD des Testers lag nicht vor.

### 155. Der Editor nach der Rückmeldung vom 31.12.
31.12.2026
- **Entscheidung:** Meldungen gehen beim nächsten Klick. Die Schere darf bis auf ein Bild an einen Schnitt heran. Gewählte Blöcke rücken zusammen. Die Spuren der Quellen bleiben stehen, wenn sich anderswo etwas ändert, und ihre Höhe hängt nicht mehr am Ausschnitt. Gedehnter und wiederholter Ton ist in der Zeitleiste zu sehen.
- **Bleibt:** Wer den Ton eines Stücks verschiebt, sieht ihn auch in der Quellspur wandern. Nur so lässt er sich nach Augenmaß unter das Original legen.

### 156. Widersprechen sich Ton und Bild, entscheidet der Mensch
31.12.2026
- **Lage:** Ein Film lag trotz Bildabgleich immer wieder daneben. Der Synchronton saß auf Millisekunden genau am Ton der Referenz, das Bild wollte aber bis zu 0,8 s woandershin. An einer Explosion war zu sehen: Der Ton der Referenz kommt dort eine halbe Sekunde zu spät. An einer anderen Stelle sieht es umgekehrt aus. Keine der beiden Dateien ist durchgehend richtig, eine Regel für den ganzen Film hülfe also nicht.
- **Entscheidung:** DubSplice misst je Stück, wohin die Bewegung im Bild den Ton legen würde. Ab 0,15 s Unterschied steht es im Editor, und ein Klick richtet das Stück nach dem Ton oder nach dem Bild, auch für mehrere oder alle (`--follow-picture`). Von selbst ändert sich nichts.
- **Grenze:** Welche Datei recht hat, sagt DubSplice nicht. Das zeigen nur Lippen und Schläge.

### 157. Handarbeit gilt für alle Tonspuren
31.12.2026
- **Lage:** Derselbe Tester stellte klar, was er erwartet: Was er an der ersten Spur ändert, soll auf allen genauso ankommen. Eingefügte, kopierte und gedehnte Stücke landeten aber nur auf der ersten. Und das Nachmessen aus Entscheidung 154 konnte einen von Hand gesetzten Versatz bei den übrigen Spuren überstimmen.
- **Entscheidung:** Jede weitere Spur bekommt den fertigen Schnittplan der ersten samt aller eigenen Stücke, mit ihrem eigenen Ton. Gemessen wird nur noch, wie weit die Spuren in der Datei selbst auseinanderliegen, und nur um diesen Unterschied rückt eine nach. Das ersetzt die Messung am fertigen Film aus Entscheidung 154.

### 158. Lücken schließen, Kopieren und Einfügen dort, wo man sie sucht
31.12.2026
- **Lage:** Nach dem Verschieben eines Blocks war das Auffüllen der Lücke mühsam. Kopieren und Einfügen gab es längst, zwei Tester fanden es nicht.
- **Entscheidung:** Die Kante rastet am anderen Ende der Lücke ein und lässt sich auch mit dem Werkzeug „Verschieben“ ziehen. An der Lücke stehen zwei Knöpfe, die dasselbe mit einem Klick tun. Kopieren und Einfügen stehen in der Leiste neben „Rückgängig“ und im Rechtsklick-Menü.

### 159. H.265, 10 Bit und HDR in Lang- und Kurzfassung
31.12.2026
- **Lage:** Neu kodiertes Bild war immer 8 Bit in H.264 ohne Farbangaben. Aus einem HDR-Film wurde so ein blasser Film, den jedes Gerät falsch zeigt.
- **Entscheidung:** Filme mit 10 Bit werden H.265 mit 10 Bit und behalten Farbangaben und HDR10-Werte. Szenen aus einer Fassung mit anderem Kontrastumfang gehen vorher durch eine Farbtabelle (SDR-Weiß bei 203 cd/m² nach BT.2408), danach gleicht DubSplice die Farben wie bisher an. Auch H.265 wird nur an den Schnitten neu kodiert. Ein offenes Schlüsselbild am Anfang eines Stücks wird dafür zu einem Neubeginn (BLA), wie es die Norm fürs Schneiden vorsieht.
- **Gemessen:** Aus einem Film entstand ein HDR10-Gegenstück, bei dem das richtige Ergebnis bekannt ist. Die eingesetzte SDR-Szene weicht im Mittel um 2 von 1023 Stufen davon ab, der übrige Film ist unverändert. ffmpeg, mpv und der Hardware-Dekoder des Macs lesen die Schnitte ohne Fehler.
- **Grenze:** Geprüft an umgerechnetem Material, nicht an gekauften HDR-Filmen oder 4K. Dolby Vision fällt weg, HDR10 darunter bleibt. Ohne HDR10 darunter lehnt DubSplice ab.

### 160. Zur Meldung gehört auf Wunsch ein kurzer Ausschnitt
31.12.2026
- **Lage:** Zwei gemeldete Fehler blieben ungeklärt, weil der Film fehlte. Ganze Filme zu verschicken ist mühsam.
- **Entscheidung:** „Problem melden“ legt auf Wunsch eine Minute des Films und eineinhalb der anderen Fassung bei, mit allen ihren Tonspuren und einem Schnittplan, der dazu passt (`--sample-spot`). Der Haken ist von Anfang an aus, denn sonst sind Bild und Ton nie dabei. Titel und Namen stehen nicht darin, verschickt wird weiterhin nichts von selbst.

### 161. Ob Ton oder Bild recht hat, zeigt DubSplice, statt zu raten
31.12.2026
- **Lage:** Widersprechen sich Ton und Bild, liegt in einer der beiden Dateien der Ton neben dem eigenen Bild. Eine Empfehlung, in welcher, wäre bequem.
- **Gemessen:** Verglichen wurde an bekannten Verschiebungen, ob Geräusche mit Bewegung oder Schnitten im Bild zusammenfallen. Die Treffer lagen bei 29 bis 49 %, Raten allein ergibt 33 %.
- **Entscheidung:** Keine Empfehlung. „Wer hat recht? Ansehen“ sucht einen Schlag, der in beiden Spuren zugleich einsetzt, und zeigt aus beiden Dateien die Bilder darum herum. Das erkennt ein Mensch auf einen Blick.

### 162. Warnung vor dem Auftrag, wenn eine Quelle in sich versetzt ist
31.12.2026
- **Lage:** Dass Ton und Bild einer Quelle auseinanderlaufen, stand erst nach der ganzen Analyse da.
- **Entscheidung:** Der Schnelltest prüft bis zu 14 Stellen von je 24 s. Er warnt ab drei Widersprüchen, wenn das mindestens ein Fünftel der Stellen ist. Ein überall gleicher Abstand zählt nicht mit, den gleicht die Analyse aus.
- **Gemessen:** An 21 fertigen Filmen keine Warnung, an einem Film mit bekanntem Fehler 5 von 14 Stellen, um bis zu 0,5 s. Zählte der gleichmäßige Abstand mit, warnte es bei 8 Filmen zu Unrecht. Die Probe dauert 4 bis 12 s.
- **Grenze:** Nur ein Film mit einem solchen Fehler lag vor. Kurze versetzte Abschnitte fallen durch die Stichprobe. Die findet erst die Analyse.

### 163. Ungewöhnliches Tempo am Bild messen
31.12.2026
- **Lage:** Eine deutsche Fassung lief 3,4 % schneller statt der üblichen 4,3 %. Der Ton passte bei keiner bekannten Stufe, und der Schnelltest hielt beide Dateien für verschiedene Filme.
- **Verworfen:** Am Ton alle Tempi durchzuprobieren dauerte 40 s und ergab nur 4 Treffer von 20, bei mehreren Tempi gleich viele.
- **Entscheidung:** Passt keine Stufe, sucht DubSplice dieselben Einstellungen in beiden Bildern. Zwischen zwei Treffern ohne Schnitt dazwischen ist der Anstieg überall gleich, das ist das Tempo. Danach muss die übliche Probe es bestätigen, und zwar an deutlich mehr Stellen als bei jeder bekannten Stufe: Mit 24 zu 25 passte hier zufällig ein Fünftel, mit dem gemessenen Tempo drei Viertel.
- **Gemessen:** Am betroffenen Film 1981 einige Bildpaare, beim nächstbesten Tempo 74. An 23 weiteren Filmen kam 21-mal das bekannte Tempo heraus, zweimal nichts. An 21 falschen Paaren kam nie ein Tempo heraus.
- **Grenze:** Der Schnelltest liest dafür beide Bilder. Bei verschiedenen Filmen oder ganz neu gemischtem Ton dauert er deshalb bis zu einer Minute.

### 164. DTS-HD wird bei „automatisch“ zu FLAC
31.12.2026
- **Lage:** DubSplice kann nur den verlustbehafteten DTS-Kern schreiben. Aus einer verlustfreien Tonspur wurde bei „automatisch“ so eine schlechtere.
- **Entscheidung:** DTS-HD wird zu FLAC, gewöhnliches DTS bleibt DTS.

### 165. Vorhandene Forced-Untertitel werden ergänzt, nicht ersetzt
31.12.2026
- **Lage:** Hatte der Film schon Forced-Untertitel, bot DubSplice für die Szenen im Original gar keine an. Lagen sie als Bilder vor, hätten zwei Spuren nebeneinander gestanden, und Player zeigen nur eine.
- **Entscheidung:** Die vorhandenen Zeilen kommen mit in die SRT neben dem Film, Bilder liest die Texterkennung. Wo schon eine Zeile steht, kommt keine zweite dazu. Angeboten wird es nur, wenn für mindestens 5 s Original Zeilen fehlen.
- **Verworfen:** Neue Zeilen als Bilder in die PGS-Spur zu schreiben. Das bräuchte einen eigenen Encoder, und verbessern ließe sich der Text danach nicht mehr.
- **Grenze:** Schrift, Farbe und Lage der Bilder gehen in der SRT verloren. Die Spur im Film bleibt, wie sie ist.

### 166. Fehlende Szenen beim Namen nennen, den Abspann nicht
31.12.2026
- **Lage:** Dass einem Film fast zwei Minuten fehlten, stand nur als „216 s werden nicht gebraucht“ im Bericht. In derselben Zahl steckte ein Abspann, der in der anderen Fassung langsamer läuft. Den schlug die Langfassung als Szene vor.
- **Entscheidung:** Ab 20 s nennt DubSplice Länge und Stelle jeder Szene, die der Film nirgends zeigt. Als Abspann gilt, was in den letzten 7 Minuten liegt und in beiden Fassungen zu mindestens 80 % fast schwarz ist. Er bleibt wählbar, ist aber nicht vorausgewählt.
- **Gemessen:** Unter allen zusätzlichen Stellen ab 10 s in 22 Filmen trifft die Regel zwei Abspänne und keine Szene. Der Vergleich dauert wenige Sekunden.
- **Grenze:** Werbung in Fernsehaufnahmen lässt sich so nicht sicher von einer Szene unterscheiden.

### 167. Benoten: gleichzeitig statt nacheinander
31.12.2026
- **Lage:** Das Benoten am Schluss war oft der längste einzelne Schritt. Der Vergleich aller Sprachen begann erst, wenn alles andere fertig war, und alles wartete auf die Klangmessung, die erst später gebraucht wird.
- **Entscheidung:** Beides läuft von Anfang an nebenher. An den Rechnungen selbst ist nichts geändert.
- **Gemessen:** An 14 fertigen Filmen sind alle Werte gleich. An 13 davon zusammen gemessen dauerte es 549 statt 728 s, also 25 % weniger, bei einem Film mit drei Tonspuren 69 statt 117 s.

### 168. „Passt ohne Schnitt“ nur, wenn es wirklich stimmt
01.01.2027
- **Lage:** Die häufigste Frage ist, ob eine Tonspur so passt, wie sie ist. Der Schnelltest nannte nur Zahlen.
- **Entscheidung:** Ändert sich der Versatz nie, steht das zuerst da. Verlangt wird, dass 60 % des Films belegt sind und der Versatz höchstens 0,2 s schwankt.
- **Gemessen:** Unter 18 Filmen trifft das auf drei zu, und bei allen dreien liegt auch der fertige Schnittplan überall gleich. Ohne die 0,2 s hätte es bei einem Film falsch dagestanden, der in kleinen Schritten um 0,7 s wandert.

### 169. Aufgeblasenes 5.1 ist ein Hinweis, kein Abzug
01.01.2027
- **Lage:** Manche 5.1-Spur spielt in allen Boxen dasselbe. Wer nach der Zahl der Kanäle wählt, hält sie für die bessere.
- **Entscheidung:** Sind sich alle belegten Kanäle zu 97 % gleich, steht das bei der Bewertung. Pegel und Klangfarbe dürfen verschieden sein. Punkte kostet es nicht, denn schlechter klingt die Spur dadurch nicht.
- **Gemessen:** Von 15 Spuren mit 5.1 in der Sammlung ist eine betroffen, mit 99 % Gleichheit. Die übrigen vier nachgemessenen liegen unter 10 %.
- **Grenze:** Kommt hinten derselbe Ton verzögert oder mit Hall, fällt es nicht auf.

### 170. Gestaltete Untertitel behalten ihr Aussehen
01.01.2027
- **Lage:** ASS-Untertitel der anderen Fassung wurden zu einfachem Text. Übersetzte Schilder standen danach unten statt am Schild.
- **Entscheidung:** Jede Zeile trägt ihr Aussehen mit, übertragen werden nur die Zeiten. Die Schriften kommen aus der Datei mit. Hat eine Spur nur einen Stil und nichts Gestaltetes, wird sie wie bisher SRT, denn das zeigt jeder Fernseher.
- **Grenze:** Bewegungen in einer Zeile, etwa bei Liedtexten, zählen ab ihrem Beginn. Fällt der weg, bleibt die Zeile stehen, aber ohne Bewegung.

### 171. TrueHD unverändert übernehmen
01.01.2027
- **Lage:** AC3, E-AC3 und DTS kamen ohne Neukodieren in den Film, wenn nichts zu schneiden war. TrueHD wurde zu FLAC, Atmos ging dabei verloren.
- **Entscheidung:** TrueHD wird ebenso kopiert. Lesen lässt es sich nur ab einem Einstiegspunkt, deshalb beginnt die Kopie am letzten passenden oder am nächsten danach.
- **Gemessen:** An einer echten Datei mit fünf verschiedenen Versätzen ist jeder Abtastwert gleich, zwischen den Einstiegspunkten lagen höchstens wenige Hundertstelsekunden.
- **Grenze:** Muss geschnitten werden, wird es weiterhin FLAC.

### 172. Was voneinander nichts braucht, läuft nebeneinander
01.01.2027
- **Lage:** Ein ganzer Auftrag dauerte 262 Sekunden. Oft wartete ein Schritt auf einen anderen, den er nicht brauchte.
- **Entscheidung:** `ahead.py` beginnt früher, was feststeht: beide Tonspuren zugleich lesen, die Spur im neuen Tempo schreiben, während die Bilder verglichen werden, auch beim zweiten Mal nach einer feinen Korrektur des Tempos, Stimmen suchen während des Feinabgleichs, benoten während der Dateikontrolle. Abgeholt wird jedes Ergebnis erst dort, wo es gebraucht wird. Bei „Andere Programme vorlassen“ bleibt alles nacheinander.
- **Gemessen:** Ohne Nebenlast brauchen sechs Filme 10 bis 24 % weniger Zeit, zum Beispiel 199 statt 262, 214 statt 255 und 236 statt 304 Sekunden. Schnittplan und Note sind bei acht ganzen Filmen gleich, das Protokoll auch.
- **Feinheit:** Eine nebenher geschriebene Datei wird erst freigegeben, wenn der Ablauf so weit ist. Sonst hinge es vom Zufall ab, woraus ein Schritt liest.
- **Verworfen:** Das Entschlüsseln des Bildes ist der größte Posten und nutzt schon alle Kerne. Schneller ginge es nur mit anderen Bildern.

### 173. Spurnamen direkt im Kopf der MKV ändern
01.01.2027
- **Lage:** Für einen anderen Spurnamen wurde der ganze Film neu geschrieben.
- **Entscheidung:** Soll die neue Datei das Original ersetzen und ändern sich nur Namen, Sprachen und Kennzeichen, wird der Kopf umgepackt: Freie Stellen wandern ans Ende und machen Platz. Der alte Kopf liegt daneben, bis Angaben und Stichproben der Pakete stimmen. Sonst wird wie bisher neu geschrieben.
- **Gemessen:** Bei 107 von 116 Dateien reicht der Platz, das dauert 0,3 Sekunden.

### 174. Pegelsprünge werden gezeigt, nicht geglättet
01.01.2027
- **Lage:** Von selbst lässt sich ein Fehler der Aufnahme nicht von einer anderen Abmischung unterscheiden.
- **Entscheidung:** Gezeigt wird nur, wo die neue Spur mitten im Stück um mindestens 8 dB springt, davor und danach je 20 Sekunden gleichmäßig ist und das Original nicht springt. Ein Klick gleicht an.

### 175. Videotext selbst lesen
01.01.2027
- **Lage:** Die meisten ffmpeg-Fassungen können Videotext nicht lesen.
- **Entscheidung:** Ein eigener kleiner Leser holt nur die Untertitelseiten. Manche Sender stempeln den Videotext nach einer fremden Uhr, dann zählt wie bei ffmpeg die Uhr des Senders.
- **Grenze:** Die Zeichen sind an einer echten Aufnahme geprüft. Sie hatte keine Untertitelseite, die ist nur an einer selbst gebauten Sendung geprüft.

### 176. Starkes Entrauschen ist ein Hinweis, kein Abzug
01.01.2027
- **Gemessen:** An 24 Filmen wurden Kopien künstlich entrauscht. 21 davon fielen auf, aber auch eine von 46 echten Spuren. Eine saubere neue Aufnahme hat ebenso stille Pausen.
- **Entscheidung:** Der Hinweis erscheint nur, wenn eine zweite Spur desselben Films in derselben Sprache deutlich mehr Hintergrund hat.

### 177. Gespeicherte Filme öffnen sich sofort
01.01.2027
- **Lage:** „Weiter bearbeiten“ brauchte 23 bis 63 Sekunden. Beide Tonspuren wurden neu gelesen, Tonlücken gefüllt, das Tempo umgerechnet und alles noch einmal geprüft.
- **Entscheidung:** Der Ton, an dem geprüft wird (mono, 8 kHz), wird nach der Analyse aufgehoben, auf den Wert genau. Er hat eine eigene Grenze von 2 GB, und unter 15 GB freiem Platz wird nichts angelegt. Lieder und Geräusch-Belege kommen aus dem Speicher, solange Ton und Schnittliste dieselben sind. Lücken und Tempo werden hergerichtet, während der Editor schon offen ist. Wer die Spur vorher liest, wartet darauf.
- **Ausnahme:** Fiel beim Lesen einer Spur etwas auf, wird sie jedes Mal neu gelesen, damit die Warnung nicht verloren geht.
- **Gemessen:** Sechs Filme öffnen sich in 2,8 bis 4,1 statt 23 bis 67 Sekunden. Schnittliste und alle Prüfergebnisse sind gleich, und der daraus geschriebene Ton hat dieselbe Prüfsumme.

### 178. Wo sich weiteres Beschleunigen noch lohnt
01.01.2027
- **Gemessen:** AVI-Dateien nach Tonlücken abzusuchen dauert 0,4 statt 3,5 bis 12 Sekunden, weil in großen Stücken gelesen wird. Tonvergleiche aller Stücke laufen in einem Zug, das spart in der Prüfrunde rund drei Sekunden, die Lautheit neben dem Zusammenfügen zwei.
- **Ernüchterung:** Am ganzen Auftrag ändert das fast nichts. Die meiste Zeit liest DubSplice nebenher die Filmbilder, und die nutzen schon alle Kerne.
- **Verworfen:** Fourier-Rechnungen gebündelt (bitgleich, aber nicht schneller). Übergänge und Note zugleich rechnen (beides wurde langsamer).

### 179. Je Film ein Unterordner für alles, was man nicht abspielt
01.01.2027
- **Lage:** Neben jedem Film lagen Projektdatei, Bericht und Hörproben. In einem Ordner mit mehreren Filmen wurde das unübersichtlich.
- **Entscheidung:** Sie liegen im Unterordner „DubSplice“ neben dem Film. Film und Untertitel bleiben, wo der Player sie sucht. Wo etwas liegt, weiß nur `projectfile.py`. Verschieben, Umbenennen und Aufräumen nehmen den Unterordner mit.
- **Ältere Filme** gehen unverändert auf. „Gruppieren“ unter „Aufräumen“ oder `--group-folder` räumt sie um, ohne etwas zu überschreiben. Verlauf und wartende Aufträge finden die Dateien danach.

### 180. Quellen auf eine andere Platte auslagern
01.01.2027
- **Lage:** Quellen fertiger Filme belegen viel Platz. Löschen geht nicht, ohne sie lässt sich ein Film nicht neu schreiben.
- **Entscheidung:** Unter „Aufräumen“ oder mit `--offload` ziehen sie auf eine andere Platte um. Jede Kopie wird zurückgelesen und verglichen. Erst wenn sie stimmt und der neue Platz im Protokoll steht, verschwindet das Original. Nach Abbruch oder Fehler liegt alles wie vorher.
- **Projekte bleiben unverändert.** Sie finden die Quelle über dasselbe Protokoll wie nach dem Umbenennen. Ist die Platte nicht angeschlossen, nennt DubSplice ihren Namen.
- **Grenze:** DVD-Ordner lassen sich so noch nicht auslagern, nur einzelne Dateien.

### 181. Ganze Staffeln am Ton zuordnen
01.01.2027
- **Lage:** Folgen einer Serie sind alle gleich lang, und eine DVD nennt keine Folgennummern. „Ganze Ordner anpassen“ lässt Serienfolgen deshalb aus.
- **Entscheidung:** DubSplice vergleicht den Ton der ersten Viertelstunde, am liebsten in der Sprache der Referenz. Dafür liest es nur den Anfang jedes Titels, ausgelesen wird erst nach der Zusage.
- **Gemessen:** 22 Folgen auf 4 DVDs, jede mit 57 Treffern bei der richtigen und höchstens 3 bei jeder anderen, in rund einer Minute. Nur mit dem deutschen Ton fanden sich 21 von 22 am Ton, die letzte blieb als einzige übrig.
- **Verworfen:** nach der Reihenfolge auf der DVD zuordnen. Bei 8 der 22 Folgen wäre das falsch gewesen.

### 182. Folgen benennen, wie es Medienserver erwarten
01.01.2027
- **Entscheidung:** „Dateinamen“ kennt jetzt auch Serien. Je Serie wird einmal nachgeschlagen: TMDB (mit Schlüssel, deutsche Folgentitel), TVmaze, Wikipedia. Genommen wird eine Serie nur, wenn Name und Folgen passen. Heißen mehrere so, entscheidet das Jahr im Dateinamen, sonst bleibt alles, wie es ist.
- **Ordner:** „Serie (Jahr)/Season 01“, auf Wunsch. Plex verlangt das englische Wort auch auf Deutsch. Ein vorhandener Serienordner wird weiter benutzt.
- **Gleich beim Anpassen:** „Ganze Staffel“ kann die Folgen schon so schreiben. Die neuen Namen stehen vorher in der Liste. Findet sich die Serie nicht, bleibt der bisherige Name.
- **Fertige Filme und Folgen** wandern beim Umbenennen samt Projekt, Bericht, Hörproben und Untertiteln, und der Verlauf findet sie. Ein Klick nimmt alles zurück.

### 183. Viele DVDs auf einmal auslesen
01.01.2027
- **Entscheidung:** Ein eigenes Werkzeug zeigt alle Titel vieler Scheiben mit Standbild, Laufzeit, Größe und Spuren. Vorgewählt ist der Film oder bei einer Serie jede Folge, nicht der Titel, der alle Folgen am Stück enthält.
- **Spuren:** Jede Ton- und Untertitelspur lässt sich bei ihrem Titel abwählen, oder eine Sprache bei allen zugleich. Ganz ohne Ton geht kein Titel. Eine Datei mit weggelassenen Spuren trägt ein Kennzeichen, damit sie später nicht als vollständig gilt.
- **Grenze:** Kopiergeschützte Scheiben werden erkannt und abgelehnt. Daran ändert sich nichts.

### 184. Was unter „Prüfen“, „Werkzeuge“ und „Sammlung“ steht
01.01.2027
- **Lage:** Arbeit an ganzen Ordnern lag an drei Orten, und „Prüfen“ gab es zweimal. „Ganze Ordner anpassen“ stand unter „Sammlung“, obwohl dabei neue Filme entstehen.
- **Regel:** „Neuer Film“ erzeugt Filme, auch viele auf einmal. „Werkzeuge“ ändern eine Datei. „Prüfen“ sieht nur nach. „Sammlung“ ordnet viele Filme. Neues kommt dorthin, wo diese Regel es hinstellt.
- **Suche:** Das Suchfeld unter „Werkzeuge“ findet alles aus allen Rubriken, damit niemand die Regel kennen muss.
- **Weniger Text:** In den Listen steht ein Satz je Werkzeug, der Rest im Werkzeug selbst. Begrüßung und Neuerungen stehen nur noch auf der ersten Seite.

### 185. Eine Staffel ist ein Eintrag
01.01.2027
- **Lage:** 22 Folgen wären 22 Einträge unter „Fertig“, dazwischen die Filme.
- **Entscheidung:** Ab drei Folgen derselben Staffel im selben Ordner steht dort eine Karte mit allen Noten. Ein Klick auf eine Folge zeigt ihre gewohnte Karte darunter. Die Suche findet weiter einzelne Folgen.
- **Nebenbei:** Zugeklappte Filme sind wieder eine Zeile, Hinweise stehen in der aufgeklappten Karte.

### 186. Wechselndes Tempo am Bild messen
01.01.2027
- **Lage:** In einem Film liefen einzelne Szenen 11 % schneller als der Rest, mit über hundert Wechseln. So kürzen manche Sender und Anbieter, ohne zu schneiden. DubSplice rechnet mit einem festen Tempo und zerlegte den Film in über 500 Stücke. Am Ton ließ sich nichts messen, beide Fassungen hatten zu wenig gemeinsame Geräusche.
- **Entscheidung:** Zu jedem Bild der Referenz wird das passende der Aufnahme gesucht, der Anstieg dieser Linie ist das Tempo. Die Aufnahme wird danach begradigt, wie es für leiernde Bänder schon ging. Beschleunigte Szenen werden ohne Änderung der Tonhöhe gestreckt oder gekürzt, im natürlichen Tempo bleibt der Ton unberührt.
- **Gemessen:** Note 88 statt 66, zum Nachhören bleiben 2,4 statt 15,7 Minuten.
- **Vorsicht:** Begradigt wird nur, wenn zwei Stufen klar getrennt sind, jede längere Strecken trägt und fast der ganze Film messbar ist. Mit lockereren Regeln gab es an 27 normalen Filmpaaren 7 Fehlalarme, jetzt keinen.
- **Von selbst** schreibt DubSplice nichts um. Zerfällt ein Film in auffällig viele Stücke, sieht es nach und bietet „Begradigen und neu anpassen“ an, im Editor und beim fertigen Film. Der bisherige Auftrag weicht erst, wenn die begradigte Aufnahme fertig ist.

### 187. Kleine Datei, gleicher Schnittplan
02.01.2027
- **Lage:** Von einer Blu-ray wird oft nur die Tonspur gebraucht, die Datei belegt trotzdem 25 GB. Zum Anpassen hilft aber das Bild.
- **Gemessen:** Mit einem kleinen Bild allein kam ein anderer Schnittplan heraus, in einem Film 216 statt 2 Stücke. Mehr Qualität half nicht, schon die schwarzen Balken lassen sich im kleinen Bild nicht so genau messen.
- **Entscheidung:** Die Bild-Fingerabdrücke des vollen Bildes liegen der Datei als Anhang bei. Damit ist der Schnittplan genau derselbe.
- **Preis:** Beim Auslesen braucht es vorübergehend den vollen Platz und mehrere Minuten. Als Bild des Films und für eine Langfassung wird die Datei abgelehnt.

## Bewusst nicht gebaut

Stand 26.12.2026. Neue Argumente sind willkommen.

| Idee | Grund |
|---|---|
| Lippen mit dem Bild vergleichen | Bei Synchronfassungen passen sie nie ganz, das Ergebnis wäre unzuverlässig |
| Dialog und Musik per KI trennen | Hinterlässt hörbare Reste und braucht ein großes Modell. Mit 5.1 im Original geht es ohne, siehe Entscheidung 62 |
| Nachvertonte Dialoge erkennen, Atem und Plosive bearbeiten | Jede Synchronfassung ist nachvertont. Eingriffe in die Stimme schaden eher |
| Hall entfernen | Klingt schnell künstlich |
| Lautstärkesprünge innerhalb der Synchronfassung an Schnitten angleichen | In 39 Projekten lagen 257 von 433 Sprüngen zwischen zwei Stücken derselben Tonspur mit gleichem Pegel. Da ist nichts verstellt, Angleichen würde die Abmischung verbiegen. Tester änderten dort nie die Lautstärke |
| Sätze nur mit herausgelöster Stimme vergleichen | An 18 bekannten Stellen in 3 Filmen gemessen: 9 statt 8 gefunden, gleich viele davon sicher, aber rund eine halbe Minute länger je Stelle |
| Aufträge parallel rechnen | Siehe Entscheidung 28 |
| Mehrere Rechner gleichzeitig | Ein Film dauert Minuten, der Aufwand lohnt sich nicht |
| Werkzeuge zum Verpacken und Verbreiten von Releases | DubSplice ist für die eigene Sammlung gedacht |
| Lautstärkesprünge zwischen Szenen glätten | An 20 fertigen Filmen gemessen: Synchronfassungen mischen fast jede Szene anders als das Original, oft um mehr als 5 dB. Von Fehlern der Aufnahme ließ sich das nicht unterscheiden, gute Filme wären schlechter geworden |
| Mit echten Medienservern testen | Dafür müssten sie auf dem Rechner laufen. Geprüft ist gegen eine Nachbildung |
