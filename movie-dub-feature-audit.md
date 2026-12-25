# Movie Dub Tool: Feature-Ideen und Bestandsaufnahme

**Status:** *Implementiert* = mit der Bedienung verbunden und gelaufen. *Teilweise* = ein Teil geht, das Fehlende steht dabei. *Nicht implementiert* = im Code nichts Passendes gefunden.
Die neuen Ideen (Teil A und C bis G) sind am Code nachgesehen und, wo sie dasselbe meinen, zusammengefasst. Teil B ist der ursprüngliche Katalog.

## Übersicht

| | Implementiert | Teilweise | Nicht implementiert | Nicht relevant |
|---|---|---|---|---|
| Teil A, neue Ideen (82) | 68 | 5 | 9 | – |
| Teil C, Ideen für Synchronisation und Klang (27) | 16 | 7 | 4 | – |
| Teil D, Restaurierung und Technik (12) | 5 | 3 | 4 | – |
| Teil E, Synchronfassungen verstehen (13) | 6 | 2 | 5 | – |
| Teil F, Dubbing-Plattform (8) | 4 | 1 | 3 | – |
| Teil G, Serien, Sammlung und Prüfwerkzeuge (12) | 6 | 2 | 4 | – |
| Teil B, bisheriger Katalog (161) | 140 | 14 | 6 | 1 |

## Empfohlene Reihenfolge

1. **Austausch freigeben und mehrere Tonquellen:** die beste Aufnahme je Stelle, mit deiner Zustimmung.
2. **Übergänge benoten** nach Klang, Raum und Pegel, Überblendung danach wählen.
3. **Messungen wiederverwenden,** damit ein zweiter Lauf nur Sekunden braucht.
4. **Spektrogramm** im Kontrollfenster.

**Eher nicht:** Lippenvergleich am Bild, Dialog und Musik trennen, Hall entfernen, mehrere Rechner, Dubletten-Suche, Codec-Artefakte. Viel Aufwand oder unzuverlässig.

**Zur Architektur:** App, Browser und Kommandozeile benutzen dieselbe Verarbeitung (`pipeline.run_job`), die Warteschlange übersteht einen Neustart (`store.py`). Eine Datenbank lohnt sich erst, wenn viele Filme verwaltet werden sollen.

## Teil A: Neue Ideen

### 1. Movie Intelligence

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Movie Fingerprint | Implementiert | video.py fingerprints, cache.py; Test: tests/test_pruefen.py | Gespeichert und am Inhalt wiedererkannt | – |
| Release Similarity Score | Implementiert | pipeline.py check_pair (fit) | Passung in Prozent aus Ton und Länge | – |
| Scene Timeline Mapping | Implementiert | pipeline.py _analyze, _fill_from_shots | – | – |
| Audio Scene Classification | Teilweise | control.py voice (Sprache), checks.py (Stille) | Musik und Effekte werden nicht unterschieden | tief |
| Version Confidence | Implementiert | pipeline.py check_pair (fit), checks.py traffic_light | – | – |
| Opening / Ending Sequence Matcher | Implementiert | checks.py find_checks (head, tail) | – | – |
| Credits Matcher | Teilweise | checks.py find_checks (tail) | Abspann nur als „Filmende passt nicht“ | tief |
| Aspect Ratio Change Detection | Implementiert | picture.py look, findings; Test: tests/test_bild.py | Stichproben über den Film, nicht jedes Bild | – |
| Source Anomaly Detection | Implementiert | losses.py, picture.py findings, ff.py read_note, techinfo.py notes | – | – |

### 2. Intelligent Audio Replacement

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Segmentweise Komposition aus mehreren Quellen | Implementiert | pipeline.py _second_source, _splice_second | Höchstens zwei anzupassende Fassungen | – |
| Fehlende Abschnitte finden und füllen | Implementiert | control.py refill, losses.py fill_holes | – | – |
| Übergänge prüfen, überblenden, markieren | Implementiert | pipeline.py _transition_check, checks.py level_jumps | – | – |
| Freigabe vor dem Einsetzen | Implementiert | review.py, editor.py, web/app.js | – | – |
| Originalton als Backup | Implementiert | output.py plan_tracks | – | – |

### 3. Audio Forensics

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Wellenform-Vergleich | Implementiert | editor.py _wave, web/app.js drStrip | Im Dub Doctor Lautstärke beider Spuren übereinander | – |
| Spektrogramm, Frequenzanalyse | Implementiert | spectrum.py, editor.py _spectrum, webapp.py _spectrum; Test: tests/test_pruefen.py | – | – |
| Phase, vertauschte Kanäle | Implementiert | quality.py measure, _surround; doctor.py _swapped; Test: tests/test_pruefen.py | Links und rechts vertauscht nur mit Originalton | – |
| Clipping-Verteilung | Implementiert | scenes.py distorted, doctor.py check | – | – |
| Lautheits-Verteilung, Dynamik, LRA | Implementiert | scenes.py measure, web/app.js drStrip, quality.py _whole | – | – |
| Stille-Verteilung | Implementiert | checks.py silent, control.py missing, doctor.py matrix | – | – |
| Transienten, Codec-Artefakte | Nicht implementiert | – | Schwer zuverlässig, wenig Nutzen | nein |
| Audio Source Quality Score | Implementiert | quality.py measure, judge; tests/test_bewerten.py | – | – |

### 4. Video Forensics

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Defekte Bilder, Blockbildung, Banding | Teilweise | picture.py blocks | Klötzchen ja, Farbabstufungen (Banding) nicht | tief |
| Standbild, schwarze Bilder | Implementiert | picture.py faults; Test: tests/test_bild.py | Ab 8 s mitten im Film | – |
| Doppelte / fehlende Bilder | Teilweise | picture.py zero_frames | Bei AVI-Aufnahmen aus den leeren Bild-Blöcken, sonst nicht | tief |
| Bildstörung (durchlaufendes VHS-Bild) | Implementiert | picture.py _rolling; checks.py runs_on; Test: tests/test_bild.py | – | – |
| Hochskaliertes 4K erkennen | Implementiert | picture.py detail | Gemessen wird ab 700 Zeilen. Weiche alte Filme können ebenso aussehen, deshalb nur ein Hinweis | – |
| Variable Bildrate | Implementiert | techinfo.py compare | – | – |
| Farbraum und Farbbereich vergleichen | Implementiert | techinfo.py compare | – | – |
| HDR-Metadaten prüfen | Implementiert | techinfo.py lost_hdr, tests/ | Dolby Vision nur Vorhandensein | – |
| Bitraten-Verteilung | Nicht implementiert | techinfo.py nennt den Mittelwert | – | nein |

### 5. Dub Project Templates

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Eigene Vorlagen | Implementiert | store.py profiles; App, Browser, --profile | – | – |
| Format, Namen, Untertitel, Release-Regeln | Implementiert | store.py PROFILE | – | – |
| Zielordner, Sprachprioritäten, Spurauswahl | Teilweise | store.py PROFILE, output.py only_langs; Test: tests/test_pruefen.py | Sprachen und Spurauswahl nach Sprache ja, der Zielordner gehört zum Film | tief |
| Mitgelieferte Vorlagen | Implementiert | store.py TEMPLATES | Archiv, Fernseher, VHS | – |
| Vorlagen austauschen | Implementiert | store.py export_profiles, import_profiles | – | – |

### 6. Automatische Fehlerdiagnose

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Ursache und Folge erklären | Implementiert | diagnose.py findings; tests/test_diagnose.py | – | – |
| FFmpeg-Fehler verständlich | Implementiert | diagnose.py explain | Die häufigsten Ursachen, Unbekanntes bleibt im Wortlaut | – |
| Fehlende Spur, defekte Quelle | Implementiert | pipeline.py _verify_output, ff.py read_note | – | – |
| Speicherplatz-Warnung | Implementiert | pipeline.py _disk_check | – | – |
| Metadaten-Verlust | Implementiert | techinfo.py lost_hdr, _verify_output | – | – |
| Engpass-Erkennung | Nicht implementiert | – | – | nein |

### 7. Smart File Management

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Dateinamen, Release-Gruppe | Implementiert | namesearch.py, release.py | – | – |
| Ordnerstruktur anlegen | Implementiert | library.py folder_for | – | – |
| Gleiche / ähnliche Dateien finden | Nicht implementiert | – | Eher Aufgabe eines anderen Programms | nein |
| Temporäre Dateien, Quellen geschützt | Implementiert | pipeline.py _deliver, _tmp | – | – |
| Verlauf der Aufträge | Implementiert | store.py | – | – |

### 8. Professional Preview Studio

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Abspielen, Quelle wechseln, Stellen markieren | Implementiert | editor.py, player.py | Voll nur in der Desktop-App | – |
| A/B-Vergleich zweier fertiger Dateien | Implementiert | compare.py | – | – |
| Vorher-/Nachher bei der Auffrischung | Implementiert | web/app.js, restore.py | – | – |
| Synchronpunkte setzen | Implementiert | anchor.py, anchordialog.py, web/app.js anchorBox | – | – |
| Versatz live verändern | Implementiert | web/app.js clipBox, doctor.py clip; Test: tests/test_pruefen.py | Im Browser zur Probe, der Wert wird dann eingetragen | – |
| Kanäle einzeln abhören | Implementiert | web/app.js clipBox, doctor.py clip; Test: tests/test_pruefen.py | Im Browser | – |
| 30-Sekunden-Testexport | Implementiert | clip.py; tests/test_auftrag.py Testclip | – | – |

### 9. API und Automatisierung

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Kommandozeile | Implementiert | cli.py | – | – |
| JSON-Projekte | Implementiert | pipeline.py save_project | – | – |
| HTTP-Schnittstelle | Implementiert | API.md, webapp.py ROUTES | Nur auf diesem Rechner, kann sich mit jeder Fassung ändern | – |
| Webhook, Media Server, NAS | Implementiert | library.py notify, store.py tell_servers | – | – |
| Mehrere Rechner | Nicht implementiert | – | Viel Aufwand, ein Film dauert etwa 6 bis 10 Minuten | nein |

### 10. Weitere 25 Ideen

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Smart Audio Track Ranking | Implementiert | quality.py rate | – | – |
| Language Confidence | Implementiert | quality.py language, pipeline.py _check_language | – | – |
| Audio Version Detection | Implementiert | dubs.py same_voices, kind; compare.py | – | – |
| Commentary Track Detection | Implementiert | dubs.py kind, quality.py label, output.py FLAG_NAMES | Nur an künstlichen Spuren geprüft | – |
| Trailer Detection | Implementiert | pipeline.py _foreign_ends, check_pair; diagnose.py; output.py trim | Trailer vor oder nach dem Film | – |
| Sample Rate Checker | Implementiert | techinfo.py compare | – | – |
| Audio Bit Depth Checker | Implementiert | techinfo.py read | Bei verlustfreiem Ton, sonst gibt es keine Bittiefe | – |
| True Peak Analyzer, Loudness Range | Implementiert | quality.py _whole, judge | – | – |
| Subtitle Font Inspector, Attachment Comparison | Implementiert | techinfo.py compare | Zahl der Anhänge | – |
| Chapter Name Generator | Nicht implementiert | output.py write_chapters | – | nein |
| Metadata Consistency | Implementiert | techinfo.py compare, pipeline.py _verify_output | Jahr aus den Dateinamen | – |
| Stream Duration Checker | Implementiert | losses.py avi_holes, pipeline.py _close_losses | – | – |
| Timestamp Analyzer | Implementiert | filecheck.py scan, ts_problems | – | – |
| Variable Frame Duration Analyzer | Nicht implementiert | – | – | nein |
| Audio Resampling Warning | Implementiert | techinfo.py compare | – | – |
| Codec Profile Inspector | Implementiert | techinfo.py compare | – | – |
| Container Overhead Analyzer | Nicht implementiert | – | – | nein |
| Source Reliability Score | Implementiert | quality.py judge, losses.py | Nur für den Ton, nicht für das Bild | – |
| Automatic Output Verification | Implementiert | pipeline.py _verify_output | – | – |
| Job Resource Forecast | Implementiert | _disk_check (Platz), store.py pace (Dauer, im Browser) | Dauer aus den letzten Aufträgen | – |
| Processing Benchmark | Nicht implementiert | tools/genauigkeit.py misst Genauigkeit, nicht Tempo | – | nein |
| Preset Import/Export | Implementiert | store.py export_profiles, import_profiles | – | – |
| Diagnostic Bundle Export | Implementiert | bugreport.py make_zip | – | – |

## Teil C: Ideen für Synchronisation und Klang

Neu aufgenommen am 24.12.2026. Aufgeführt ist, was fehlt oder nur teilweise da ist. **Schon vorhanden** sind: Dialoge und Sprechpausen vergleichen, Szenen nach Bild und Ton zuordnen, fehlende und doppelt verwendete Szenen erkennen, Rauschen, Übersteuerung und Kanalfehler der ganzen Spur bewerten, Rauschen und Knackser mindern, Lautstärkesprünge an Schnitten melden, Übergänge einzeln anhören, fehlende Szenen aus einer zweiten Fassung nehmen.

### Dialoge zuordnen und prüfen

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Sätze über Übersetzung zuordnen (Speech-to-Speech Matching) | Implementiert | meaning.py find, offsets; anchor.py suggest; pipeline.py _by_meaning; doctor.py _meant; Test: tests/test_bedeutung.py | Als Vorschlag beim Zuordnen und als Gegenprobe. Verschiebt nichts von selbst | – |
| Satzanfang und Satzende genau prüfen | Teilweise | control.py dialogs, dubs.py timing; Test: tests/test_fassungen.py | Einsatzzeiten im Mittel und Anteil auf 0,3 s genau, einzelne Sätze nicht aufgelistet | tief |
| Fehlende Sätze und Wörter finden | Teilweise | control.py sentences, missing; doctor.py check; Test: tests/test_kleinteile.py Saetze | Sätze ab 1 s ja, einzelne kurze Wörter und Ausrufe nein | tief |
| Abgeschnittene Wörter an Schnitten | Implementiert | control.py whole_words, chopped; pipeline.py _speech_transitions, _keep_sentences; Test: tests/test_kleinteile.py Saetze | Nicht bei Aufnahmen mit verlorenem Ton und nicht im Dub Doctor: Er sieht nur die fertige Spur | – |
| Sicherheit der Dialog-Zuordnung anzeigen | Teilweise | control.py text, pipeline.py _by_meaning | Nennt, ob Geräusche oder Bedeutung es bestätigen, keine Zahl | tief |
| Sprachwechsel mitten im Film | Implementiert | dubs.py language_map, foreign_spans; doctor.py; Test: tests/test_fassungen.py | Stichprobe alle zwei Minuten | – |
| Lippen-Synchronität am Bild | Nicht implementiert | – | Bei Synchronfassungen passen die Lippen nie ganz, die Messung wäre unzuverlässig | nein |

### Klang je Szene bewerten

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Dialogverständlichkeit, Stimme gegen Musik | Implementiert | scenes.py unclear; Test: tests/test_dynamik.py Stellen | Gemeldet wird nur, was im Original deutlich besser zu verstehen ist | – |
| Zu leise, zu laute oder verzerrte Sprachstellen | Implementiert | doctor.py check, scenes.py distorted | – | – |
| Bewertung je Szene | Implementiert | scenes.py measure, points; doctor.py _strip; web/app.js drStrip | Fenster von zehn Sekunden statt Szenen | – |
| Bessere Quelle je Szene wählen (Smart Replacement) | Implementiert | pipeline.py _take_better; Test: tests/test_dynamik.py Auftrag | Abschaltbar, ab 30 s Länge. Bisher nur an künstlichen Filmen geprüft | – |
| Wechsel der Stimmqualität erkennen | Implementiert | scenes.py timbre_changes | Braucht den Originalton zum Vergleich | – |

### Übergänge

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Knackser an Schnittstellen im Ergebnis | Implementiert | doctor.py _scan, check; transitions.py | – | – |
| Rauschen, Raumklang und Hall vor und nach dem Schnitt | Teilweise | match.py learn, Tone; scenes.py timbre_changes; Tests: test_klang.py, test_dynamik.py | Klangfarbe und Rauschen ja, Hall nicht | tief |
| Stereo- und Surround-Wechsel | Implementiert | scenes.py width_changes | Mono und Stereo, nicht einzelne Raumklang-Kanäle | – |
| Länge der Überblendung passend wählen | Teilweise | pipeline.py _xf_for | Richtet sich nach Sprechpausen, nicht nach dem Klang | tief |

### Musik und Geräusche

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Musik- und Geräuschwechsel zwischen Quellen erkennen | Implementiert | scenes.py other_music | Im Dub Doctor, ab 30 s ohne Stimmen | – |
| Dialog und Musik getrennt mischen | Nicht implementiert | – | Trennung per KI hinterlässt hörbare Reste und braucht ein großes Modell | nein |

### Reparatur

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Kurze Aussetzer reparieren | Teilweise | losses.py fill_holes, pipeline.py _detect_errors | Verlorene Pakete ja, kurze Einbrüche nur bei TV-Aufnahmen | mittel |
| Übersteuerung mindern | Implementiert | restore.py declip; Test: tests/test_dynamik.py | – | – |
| Leise Dialoge gezielt anheben, Pegel über den Film angleichen | Implementiert | dynamics.py lift, limit; pipeline.py _level_plan; Test: tests/test_dynamik.py Kurve | Ohne eigene Hörprobe vorab, dafür gibt es den Testclip | – |
| Hall mindern | Nicht implementiert | – | Klingt schnell künstlich | nein |

### Gesamturteil

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Dub Quality Report mit Teilnoten | Implementiert | doctor.py check; tests/test_doctor.py | – | – |
| Dub Doctor: fertigen Film von irgendwoher prüfen | Implementiert | doctor.py; Browser, App, --doctor | Braucht den Originalton in derselben Datei | – |
| Problemstellen direkt abspielen | Implementiert | web/app.js clipBox, webapp.py _history_clip, doctor.py clip | Im Browser | – |
| Vorher-/Nachher-Note | Teilweise | doctor.py, quality.py | Beide Noten gibt es, nebeneinander gestellt werden sie nicht | tief |
| Drift vorhersagen | Nicht implementiert | – | Unnötig: Der ganze Film wird ohnehin gemessen | nein |

## Teil D: Restaurierung und Technik

Neu aufgenommen am 25.12.2026 aus einer Durchsicht des Codes. **Schon vorhanden** sind daraus: schlechte Stellen aus einer zweiten Fassung ersetzen, Rauschen, Verständlichkeit, Übersteuerung und Klangfarbe je Stelle messen, fehlende Sätze und zerteilte Wörter, leise Dialoge anheben mit Limiter, Mono/Stereo- und Klangwechsel, Verlauf der Klangnote im Dub Doctor, Medienserver, Bildstörungen.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Austausch besserer Stellen vorher freigeben | Implementiert | pipeline.py _take_better; Test: tests/test_dynamik.py | Mit eingeschalteter Kontrolle | – |
| Mehr als zwei Tonquellen (Multi-Source Timeline) | Implementiert | pipeline.py _versions, _splice_second; Test: tests/test_dynamik.py | Der Reihe nach, keine eigene Zeile je Quelle | – |
| Note für jeden Übergang | Implementiert | transitions.py, pipeline.py, report.py; Test: tests/test_pruefen.py | Hintergrund und Klangfarbe, verglichen mit dem Original | – |
| Raumklang (Hall) am Schnitt vergleichen | Nicht implementiert | – | Nachklang in Sprechpausen vor und nach dem Schnitt | mittel |
| Länge der Überblendung nach dem Klang | Nicht implementiert | pipeline.py _xf_for | Richtet sich nur nach Sprechpausen | mittel |
| Spektrogramm im Kontrollfenster | Implementiert | spectrum.py, editor.py _spectrum; Test: tests/test_pruefen.py | Im Browser beim Abspielen einer Stelle | – |
| Messungen wiederverwenden (Fingerprint-Cache) | Implementiert | cache.py, video.py fingerprints; Test: tests/test_pruefen.py | Die Bilder, das ist der längste Teil. Ton wird neu gelesen | – |
| Abgebrochene Analyse fortsetzen | Teilweise | cache.py, store.py load_queue | Gelesene Bilder bleiben erhalten, der Rest beginnt neu | tief |
| Tempo messen (Benchmark, Apple Silicon) | Nicht implementiert | tools/genauigkeit.py | Misst nur die Genauigkeit | tief |
| Einheitliches Protokoll mit Ereignissen | Teilweise | pipeline.py log, ff.py dbg | Text mit Kennzeichen, nicht maschinenlesbar | tief |
| pipeline.py in Bausteine aufteilen | Nicht implementiert | pipeline.py (über 4000 Zeilen) | Schrittweise, run_job bleibt unverändert | mittel |
| Tests mit echten Problemfilmen | Teilweise | tests/, Handprüfung an zehn Filmen | Filme dürfen nicht beiliegen, deshalb nur auf dem eigenen Rechner | mittel |

## Teil E: Synchronfassungen verstehen und vergleichen

Neu aufgenommen am 25.12.2026. **Schon vorhanden** sind daraus: fehlende Sätze, zerteilte Wörter, Raumgeräusch und Klangfarbe angleichen, Knackser, Rauschen und Übersteuerung mindern, verzerrte Stellen, Sprache einer Spur erkennen, Dub Doctor mit Teilnoten, Original gegen Synchronfassung, zwei fertige Fassungen vergleichen, ganze Staffeln und Filmordner.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Dieselbe Synchronfassung oder eine neue Aufnahme? (Alternate Take, Dub Version) | Implementiert | dubs.py same_voices, compare.py; Test: tests/test_fassungen.py | Beim Vergleich zweier Fassungen | – |
| Fassung bestimmen (Kino, TV, Extended) | Teilweise | checks.py unused_report, namesearch.py find_tags | Fehlende und zusätzliche Szenen stehen im Bericht, werden aber nicht als Fassung benannt | mittel |
| Einsatzzeiten der Dialoge vergleichen (Dialogue Timing Report) | Implementiert | dubs.py timing, doctor.py; Test: tests/test_fassungen.py | Als ein Satz im Dub Doctor | – |
| Fremde Sprache mitten in der Spur | Implementiert | dubs.py language_map, foreign_spans; doctor.py; Test: tests/test_fassungen.py | Stichprobe alle zwei Minuten, kurze Sätze entgehen ihr | – |
| Mehr als zwei Synchronfassungen vergleichen | Implementiert | doctor.py matrix | In einer Datei. Getrennte Dateien weiter zu zweit | – |
| Abweichende Übersetzungen anzeigen (Dialogue Variants) | Nicht implementiert | meaning.py | Mitschrift beider Fassungen nebeneinander | tief |
| Folgen ohne Nummer am Ton zuordnen | Implementiert | library.py pair | Bei Serien mehr Versuche je Folge, dauert entsprechend | – |
| Tonspuren nach Inhalt erkennen (Kommentar, Hörfassung) | Implementiert | dubs.py kind, quality.py label; Test: tests/test_fassungen.py | Beim Bewerten mehrerer Spuren derselben Datei | – |
| Sprecher gruppieren, gleiche Stimme prüfen (Voice Cast, Consistency) | Nicht implementiert | – | Braucht ein eigenes Modell für Stimmen | tief |
| Nachvertonte Dialoge erkennen (ADR) | Nicht implementiert | – | Jede Synchronfassung ist nachvertont, ein Unterschied ist kaum messbar | nein |
| Atemgeräusche, Plosive | Nicht implementiert | – | Gehören zur Aufnahme, ein Eingriff schadet eher | nein |
| Synchronstudio und Fassung speichern (Dub Metadata) | Teilweise | release.py record | Quelle und Art der Fassung ja, Studio nicht | tief |
| Sammlung verwalten, Wissensgraph | Nicht implementiert | store.py history | Aufgabe einer Mediathek, siehe decision.md | nein |

## Teil F: Dubbing-Plattform

Neu aufgenommen am 25.12.2026 aus einer Produkt-Roadmap. **Schon vorhanden** sind daraus: Szenen trotz anderer Schnitte zuordnen und als Projekt speichern, Sätze über Sprachen hinweg zuordnen, gleiche oder andere Sprachaufnahmen erkennen, Sprachwechsel, Rauschen, Brummen, Klicks und Übersteuerung mindern, Raumton erzeugen, Lautheit abschnittsweise, sichere Fehler von möglichen unterscheiden (Diagnose), mehrere Sprachen in einer MKV, Berichte.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Passung vor dem Start in Prozent (Compatibility Score) | Implementiert | pipeline.py check_pair (fit) | Ton und Länge. Das Bild wird im Schnelltest nicht gelesen | – |
| Befunde auf einer Zeitleiste, anklickbar (Quality Timeline) | Implementiert | web/app.js cutLane, clipBox; webapp.py _history_clip | Im Browser | – |
| Alle Sprachen einer Datei vergleichen (Language Matrix) | Implementiert | doctor.py matrix, matrix_lines | Ab drei Tonspuren | – |
| Passen Untertitel und Synchronfassung zusammen? | Nicht implementiert | subsync.py align | Prüft den Zeitpunkt, nicht den Inhalt | mittel |
| Was mit einer Stelle geschah (Dialogue Integrity) | Teilweise | report.py, Projektdatei | Je Stück ja, nicht je Dialog | mittel |
| Quellenkatalog mit früheren Messungen (Dub Database) | Nicht implementiert | store.py history | Hängt am Zwischenspeicher für Messungen | mittel |
| Trailer und fremder Vorspann erkennen und abschneiden | Implementiert | pipeline.py _foreign_ends, output.py trim; Test: tests/test_spuren.py | Ab einer Minute, an echtem Film geprüft | – |
| Lippenbewegung prüfen, Sprecher-Datenbank | Nicht implementiert | – | Bewusst nicht, siehe decision.md | nein |

## Teil G: Serien, Sammlung und Prüfwerkzeuge

Neu aufgenommen am 25.12.2026, ausgewählt aus gut hundert Vorschlägen. **Schon vorhanden** sind daraus unter anderem: umgestellte und gekürzte Szenen, Zuordnung auf das Bild genau, Tempo und Bildrate, doppelt verwendete Stellen, zwei Fassungen mit Zeitleiste vergleichen, Herkunft jedes Stücks im Bericht, Kanalfehler, Rangliste der Tonspuren, Profile für die Ausgabe.
**Bewusst nicht** aufgenommen: Alter und Gefühle einer Stimme, einzelne Laute, Stimmen trennen, Hall entfernen, Lippen. Das braucht große Modelle und bliebe unzuverlässig.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Ganze Staffel oder Sammlung prüfen, Ausreißer nennen (Batch Doctor, Season Consistency) | Implementiert | doctor.py many, outliers; cli.py doctor_folder; Test: tests/test_pruefen.py | Nur Kommandozeile | – |
| Marker für Schnittprogramme ausgeben (Marker Exchange) | Implementiert | markers.py, webapp.py _markers; Test: tests/test_pruefen.py | Audacity, DaVinci Resolve (EDL), CSV. In den Programmen selbst nicht ausprobiert | – |
| Prüfen, ob eine Programmänderung Filme schlechter macht (Quality Regression) | Implementiert | doctor.py many, worse; Test: tests/test_pruefen.py | Merkt sich die Noten je Ordner | – |
| Einen Satz in der Sammlung wiederfinden (Dialogue DNA Search) | Nicht implementiert | dubs.py alike | Ein Tonstück in vielen Filmen suchen | mittel |
| Bekannte Synchronfassung wiedererkennen (Dub DNA) | Nicht implementiert | dubs.py same_voices, cache.py | Baut auf dem Quellenkatalog auf | mittel |
| Blind vergleichen (A/B/X) | Nicht implementiert | compare.py | Zwei Fassungen anhören, ohne zu wissen, welche läuft | tief |
| Woher stammt ein Abschnitt fremder Filme? (Dub Autopsy) | Teilweise | scenes.py timbre_changes, width_changes; doctor.py _foreign | Nennt Wechsel und Originalton, keine Karte | mittel |
| 5.1-Ton prüfen: Dialog in der Mitte, Kanäle vertauscht, Verlust beim Mischen | Implementiert | quality.py _surround, judge; Test: tests/test_pruefen.py | Nur an künstlichen Spuren geprüft, 7.1 nicht | – |
| Netzbrummen erkennen und benennen | Implementiert | quality.py _hum; Test: tests/test_pruefen.py | 50 und 60 Hz | – |
| Eine Stelle in allen Sprachen der Datei abspielen (Multi-Dub Scene Browser) | Implementiert | web/app.js clipBox, doctor.py clip | Im Browser beim Dub Doctor | – |
| Rückblick und Vorspann bei Serien ausnehmen (Recap, Intro) | Nicht implementiert | – | Heute stören sie nur, wenn sie verschieden sind | tief |
| Reparaturplan vorschlagen (Restoration Planner) | Teilweise | diagnose.py findings, doctor.py | Jeder Befund nennt, was zu tun ist, kein Gesamtplan | mittel |

## Teil B: Bisheriger Katalog


### Import und Dateiverwaltung

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| IMP-01 | Zwei Filmdateien importieren | Implementiert | pipeline.py Job, gui.py _pick, webapp.py inspect | – |
| IMP-02 | Mehrere Filmdateien importieren | Implementiert | pipeline.py _versions, _splice_second; Test: tests/test_dynamik.py | – |
| IMP-03 | Drag & Drop | Implementiert | web/app.js drop | Im Browser. Er verrät nur den Namen, DubSync sucht die Datei in den üblichen Ordnern. In der App nicht, das bräuchte eine weitere Bibliothek |
| IMP-04 | Ordnerimport | Implementiert | library.py films, pair; season.py pair; dvd.py convert; Test: tests/test_ordner.py | – |
| IMP-05 | Watch Folder | Implementiert | library.py Watch, webapp.py _watch_loop; Test: tests/test_ordner.py | Im Browser. DubSync muss dafür laufen |
| IMP-06 | Automatisches Pairing | Implementiert | library.py pair, likely; season.py pair; Test: tests/test_ordner.py | Jahr und Länge grenzen ein, der Ton entscheidet |
| IMP-07 | Dateiinformationen | Implementiert | ff.py probe, ff.py describe_audio, webapp.py inspect | – |
| IMP-08 | Datei-Validierung | Implementiert | ff.py read_note, webapp.py inspect, filecheck.py check_file, Test: tests/test_lesen.py Lesefehler | Beschädigter oder unvollständiger Ton wird gemeldet; Bildfehler in Quellen nicht |
| IMP-09 | Projekt speichern | Implementiert | store.py save_queue, pipeline.py save_project, Test: tests/test_merken.py Merken | – |
| IMP-10 | Projekt wieder öffnen | Implementiert | pipeline.py load_project, gui.py _load_project, webapp.py project | – |

### Film- und Release-Erkennung

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| MOV-01 | Movie Matching | Implementiert | analysis.py pair_score, pipeline.py check_pair, Test: tests/test_sync.py test_gleicher_film | – |
| MOV-02 | Metadatenvergleich | Implementiert | techinfo.py compare | Titel heißen je Sprache anders, verglichen wird das Jahr |
| MOV-03 | Release-Erkennung | Implementiert | namesearch.py parse_release, release.py video_source, pipeline.py guess_tv | – |
| MOV-04 | Edition Detection | Teilweise | namesearch.py find_tags, checks.py very_different | Editionen nur aus dem Namen; der gemessene Unterschied wird nicht benannt |
| MOV-05 | Laufzeitvergleich | Implementiert | gui.py _update_info, web/app.js drawLanes | – |
| MOV-06 | Filmversionen gruppieren | Nicht implementiert | keine Fundstelle | – |
| MOV-07 | Quellenbewertung | Implementiert | quality.py judge, picture.py findings, techinfo.py compare | Ton mit Note, Bild mit benannten Mängeln |

### Medienanalyse

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| ANA-01 | Containeranalyse | Implementiert | ff.py probe | – |
| ANA-02 | Video-Codec-Erkennung | Implementiert | ff.py probe, namesearch.py video_tags_from_stream | – |
| ANA-03 | Audio-Codec-Erkennung | Implementiert | ff.py probe, ff.py describe_audio | – |
| ANA-04 | Framerate-Erkennung | Implementiert | techinfo.py read, pipeline.py _fps_ratio, video.py fingerprints, Test: tests/test_spuren.py Technik | – |
| ANA-05 | Auflösungsvergleich | Implementiert | techinfo.py compare, Test: tests/test_spuren.py Technik | – |
| ANA-06 | Aspect-Ratio-Erkennung | Implementiert | ff.py probe, video.py detect_crop, checks.py _ar | – |
| ANA-07 | HDR-Erkennung | Implementiert | techinfo.py read, namesearch.py video_tags_from_stream, Test: tests/test_spuren.py test_hdr_verlust_faellt_auf | Dolby Vision mangels Datei ungetestet |
| ANA-08 | Bitrate-Analyse | Implementiert | techinfo.py read | Fehlt die Angabe beim Bild, wird sie geschätzt und so bezeichnet |
| ANA-09 | Kanal-Erkennung | Implementiert | ff.py probe, output.py resolve_channels | – |
| ANA-10 | Sprach-Erkennung | Implementiert | quality.py language, pipeline.py _check_language, Test: tests/test_bewerten.py | Braucht die installierte Spracherkennung |
| ANA-11 | Technischer Vergleichsbericht | Implementiert | techinfo.py compare, report.py write, webapp.py tech | – |

### Synchronisation

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| SYN-01 | Automatischer Audio-Sync | Implementiert | pipeline.py _analyze, pipeline.py _fine, Test: selftest.py run | – |
| SYN-02 | Audio-Fingerprinting | Implementiert | analysis.py features, analysis.py coarse_feat, analysis.py ncc_search | – |
| SYN-03 | Cross-Correlation | Implementiert | analysis.py gcc_lag, track.py measure | – |
| SYN-04 | Video-Frame-Matching | Implementiert | video.py fingerprints, video.py verify_segment, video.py align_shots | – |
| SYN-05 | Mehrere Referenzpunkte | Implementiert | pipeline.py _fine | – |
| SYN-06 | Drift Detection | Implementiert | analysis.py estimate_drift, track.py find_slope | – |
| SYN-07 | Drift Correction | Implementiert | pipeline.py _follow_sound, pipeline.py _run_job | – |
| SYN-08 | Lokale Synchronisation | Implementiert | analysis.py build_runs, pipeline.py _confirm_by_sound | – |
| SYN-09 | Scene Matching | Implementiert | analysis.py coarse_offsets, video.py align_shots, pipeline.py _fill_from_shots | – |
| SYN-10 | Zusätzliche Szenen erkennen | Implementiert | checks.py unused_de, checks.py unused_report | – |
| SYN-11 | Fehlende Szenen erkennen | Implementiert | pipeline.py _inserts_from_plan, control.py reasons, Test: selftest.py run | – |
| SYN-12 | Intro-/Outro-Abgleich | Implementiert | analysis.py edge_trim, checks.py find_checks | – |
| SYN-13 | PAL-Speedup-Erkennung | Implementiert | analysis.py detect_tempo, pipeline.py _fps_ratio, Test: selftest.py run | – |
| SYN-14 | Geschwindigkeitskorrektur | Implementiert | analysis.py tempo_filters | – |
| SYN-15 | Sync Confidence | Implementiert | report.py _conf, checks.py traffic_light | – |
| SYN-16 | Sync Confidence Map | Teilweise | editor.py EditorDialog._conf, transitions.py, web/app.js cutLane | Sicherheit je Stück und Note je Übergang |
| SYN-17 | Manuelle Sync-Punkte | Implementiert | anchor.py suggest, anchordialog.py, webapp.py anchor_set, webapp.py move, editor.py roll, Test: tests/test_kleinteile.py Anker | – |
| SYN-18 | Offset-Einstellung | Implementiert | pipeline.py shifted, Test: tests/test_sync.py test_ganze_spur_verschieben | – |
| SYN-19 | Sync-Vorschau | Implementiert | pipeline.py render_at, editor.py EditorDialog.tour_start, webapp.py sound | – |
| SYN-20 | Sync-Bericht | Implementiert | report.py write | – |

### Audio

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| AUD-01 | Stille-Erkennung | Implementiert | pipeline.py ref_quiet, checks.py find_checks, control.py silent | – |
| AUD-02 | Audio-Gap-Detection | Implementiert | losses.py avi_holes, trace; pipeline.py _control | – |
| AUD-03 | Sprach-Erkennung (Anteile) | Implementiert | speech.py vad_intervals, control.py voice | – |
| AUD-04 | Musik-Erkennung | Teilweise | scenes.py other_music | Nur im Vergleich mit dem Original, keine eigene Erkennung |
| AUD-05 | Soundeffekt-Erkennung | Nicht implementiert | keine Fundstelle | – |
| AUD-06 | Clipping-Erkennung | Implementiert | quality.py measure, judge; scenes.py distorted | – |
| AUD-07 | Audio-Korruptionsprüfung | Implementiert | ff.py read_note, pipeline.py _detect_errors, Test: tests/test_lesen.py Lesefehler | – |
| AUD-08 | Loudness-Analyse | Implementiert | loudness.py track_loudness | – |
| AUD-09 | Loudness-Normalisierung | Implementiert | pipeline.py _level_plan, dynamics.py limit | – |
| AUD-10 | Audio-Gain | Teilweise | pipeline.py _level_plan, editor.py EditorDialog.change_gain | Nur die neue Spur. Der Originalton bleibt bewusst unverändert |
| AUD-11 | Audio-Fade | Teilweise | pipeline.py _assemble | Überblendung an Schnitten, keine frei gesetzten Blenden |
| AUD-12 | Pitch-Korrektur | Implementiert | analysis.py tempo_filters | – |
| AUD-13 | Kanal-Mapping | Implementiert | output.py resolve_channels, ff.py decode_cmd, output.py writer_cmd, Test: tests/test_lesen.py Kanaele | Keine Handzuordnung einzelner Kanäle |
| AUD-14 | Audio-Delay pro Track | Teilweise | pipeline.py shifted | Nur für den Ton der anzupassenden Fassung, nicht je Originalspur |
| AUD-15 | Originalqualität erhalten | Implementiert | output.py copy_packets, pipeline.py _copy_offset | Nur AC3, E-AC3, DTS und nur, wenn nichts geschnitten wird |

### Track Manager

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| TRK-01 | Alle Tracks anzeigen | Implementiert | output.py track_list, techinfo.py compare | – |
| TRK-02 | Track-Auswahl | Implementiert | output.py clean_tracks, output.py plan_tracks, Test: tests/test_spuren.py Spuren | – |
| TRK-03 | Tracks umbenennen | Implementiert | output.py plan_tracks, Test: tests/test_spuren.py Spuren | – |
| TRK-04 | Sprach-Tags | Implementiert | output.py clean_tracks | – |
| TRK-05 | Default-Track | Implementiert | output.py plan_tracks, Test: tests/test_spuren.py Spuren | – |
| TRK-06 | Forced-Subtitles | Implementiert | output.py plan_tracks, output.py _flags, Test: tests/test_spuren.py Spuren | – |
| TRK-07 | Kommentarspuren | Implementiert | output.py _flags, dvd.py convert, Test: tests/test_spuren.py Spuren | – |
| TRK-08 | Track-Reihenfolge | Implementiert | output.py plan_tracks, gui.py TracksDialog, Test: tests/test_spuren.py Spuren | Ton steht immer vor den Untertiteln |
| TRK-09 | Tracks aus mehreren Quellen | Implementiert | output.py mux_mkv | – |
| TRK-10 | Track-Metadaten | Implementiert | output.py _mux, output.py plan_tracks, gui.py _name_search | – |
| TRK-11 | Track-Vergleich | Implementiert | techinfo.py compare, doctor.py matrix | – |
| TRK-12 | Track-Backup | Nicht implementiert | keine Fundstelle | Quelldateien werden allerdings nie verändert |

### Untertitel und Kapitel

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| SUB-01 | Untertitel-Tracks erkennen | Implementiert | ff.py probe, ff.py describe_sub | – |
| SUB-02 | Untertitel übernehmen | Implementiert | output.py mux_mkv, pipeline.py map_adj_cues, subsync.py move_images, dvd.py _subs; Test: tests/test_untertitel.py | Text und Bild (Blu-ray, DVD) |
| SUB-03 | Subtitle Matching | Implementiert | subsync.py align, cli.py sync_subs; Test: tests/test_untertitel.py | Am Sprechrhythmus: Welche von mehreren Dateien passt zum Film? Nur Kommandozeile |
| SUB-04 | Untertitel-Synchronisation | Implementiert | subsync.py align, corrected; pipeline.py; Test: tests/test_untertitel.py | Versatz und Tempo, nicht einzelne Szenen |
| SUB-05 | Forced-Flags | Implementiert | output.py plan_tracks, output.py forced_cues, Test: tests/test_spuren.py Spuren | – |
| SUB-06 | Kapitel übernehmen | Implementiert | output.py write_chapters, subsync.py move_chapters, dvd.py convert; Test: tests/test_untertitel.py | Hat die Referenz keine Kapitel, kommen sie aus der anzupassenden Fassung |
| SUB-07 | Kapitelvergleich | Implementiert | subsync.py same_chapters; Test: tests/test_untertitel.py | Zahl der übereinstimmenden Kapitel im Protokoll |

### Videoanalyse

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| VID-01 | Scene Detection | Implementiert | video.py shot_cuts | – |
| VID-02 | Frame Difference | Teilweise | webapp.py frame, review.py FrameGrabber | Standbilder nebeneinander an Prüfpunkten, keine Differenzansicht |
| VID-03 | Black Frame Detection | Implementiert | picture.py faults | – |
| VID-04 | Cut Detection | Implementiert | video.py locate_cut, video.py align_shots | – |
| VID-05 | Duplicate Scene Detection | Teilweise | checks.py find_checks | Doppelt verwendetes Material ja, Wiederholungen im Film nicht |
| VID-06 | Auflösungsvergleich | Implementiert | techinfo.py compare | Bildqualität nur über Auflösung, Bitrate und HDR |
| VID-07 | Video-Stream-Auswahl | Teilweise | pipeline.py Job, output.py _mux | Datei wählbar, nicht der einzelne Videostream |
| VID-08 | HDR-Kompatibilitätsprüfung | Implementiert | techinfo.py lost_hdr, pipeline.py _verify_output, Test: tests/test_spuren.py test_hdr_verlust_faellt_auf | Dolby Vision mangels Datei ungetestet |

### Export und Muxing

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| EXP-01 | MKV-Export | Implementiert | output.py mux_mkv | – |
| EXP-02 | MP4-Export | Implementiert | library.py to_mp4; Test: tests/test_ordner.py | Ohne Neukodieren. Was MP4 nicht aufnehmen kann, wird genannt |
| EXP-03 | Direct Remux | Implementiert | output.py _mux | – |
| EXP-04 | Audio-Re-Encoding | Implementiert | output.py writer_cmd | Lässt sich nicht vermeiden, siehe AUD-15 |
| EXP-05 | Videoquelle auswählen | Implementiert | pipeline.py Job, gui.py _pick | Andere Videodatei nur in der Desktop-App |
| EXP-06 | Audioquellen auswählen | Implementiert | pipeline.py Job, output.py plan_tracks | – |
| EXP-07 | Untertitelquellen auswählen | Implementiert | gui.py _update_subs, _update_adj_subs; webapp.py make_job adj_subs, adj_srt | – |
| EXP-08 | Kapitel und Metadaten übernehmen | Implementiert | output.py _mux, output.py write_chapters, Test: tests/test_spuren.py Spuren | – |
| EXP-09 | Cover übernehmen | Teilweise | output.py _mux | Anhänge wie Schriften bleiben (gemessen), Cover werden bewusst weggelassen |
| EXP-10 | Dateinamen-Vorlagen | Implementiert | release.py suggest, pipeline.py default_name, namesearch.py build_name, Test: tests/test_release.py Namen | – |
| EXP-11 | Export-Presets | Implementiert | store.py profiles, save_profile | – |
| EXP-12 | Zielordner-Regeln | Implementiert | library.py folder_for; Test: tests/test_ordner.py | Eine Regel: eigener Ordner „Titel (Jahr)“ |
| EXP-13 | Export-Fortschritt | Implementiert | pipeline.py Tracker | – |
| EXP-14 | Geschätzte Dauer | Implementiert | pipeline.py Tracker | – |

### Qualitätskontrolle

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| QC-01 | Container-Validierung | Implementiert | pipeline.py _verify_output, filecheck.py scan | – |
| QC-02 | Stream-Validierung | Implementiert | pipeline.py _verify_output | – |
| QC-03 | Audio-Sync-Prüfung | Implementiert | pipeline.py _verify_output, control.py dialogs | – |
| QC-04 | Audio-Integrität | Implementiert | pipeline.py _verify_output, filecheck.py ts_problems | – |
| QC-05 | Video-Integrität | Implementiert | filecheck.py scan, video.py fingerprints (faulty), doctor.py _picture | Alle Bilder nur mit eingeschalteter Bildprüfung |
| QC-06 | Untertitel-Prüfung | Implementiert | pipeline.py _verify_output | Prüft die Anzahl, nicht den Inhalt |
| QC-07 | Metadaten-Prüfung | Implementiert | pipeline.py _verify_output, Test: tests/test_auftrag.py test_kontrolle_findet_fehler | – |
| QC-08 | Prüfsummen | Implementiert | library.py checksum; Test: tests/test_ordner.py | SHA-256 |
| QC-09 | Qualitätsbericht | Implementiert | report.py write, checks.py traffic_light | – |
| QC-10 | Automatischer Retry | Implementiert | filecheck.py remux, webapp.py _run, library.py transient; Test: tests/test_ordner.py | Von selbst nur bei kurzen Störungen (Netzlaufwerk), sonst per Knopf |

### Benutzeroberfläche

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| UI-01 | Dashboard | Implementiert | webapp.py _history, store.py history, gui.py _history | – |
| UI-02 | Import-Ansicht | Implementiert | gui.py _pick, webapp.py browse | – |
| UI-03 | Analyse-Ansicht | Implementiert | review.py ReviewDialog, report.py write | – |
| UI-04 | Synchronisationsansicht | Teilweise | editor.py EditorDialog | Schnitte und Versatz ja, Drift nicht bearbeitbar |
| UI-05 | Timeline | Implementiert | editor.py EditorDialog | Nur Desktop; Browser zeigt den Ausschnitt um jeden Schnitt |
| UI-06 | Track-Manager-Ansicht | Implementiert | gui.py TracksDialog, web/app.js drawTracks | – |
| UI-07 | Export-Ansicht | Implementiert | gui.py _fmt_changed, web/app.js SELECTS | – |
| UI-08 | Job-Queue | Implementiert | gui.py _work, webapp.py Queue, store.py load_queue, Test: tests/test_merken.py Merken | – |
| UI-09 | Job-History | Implementiert | store.py add_history, store.py history, Test: tests/test_merken.py Merken | – |
| UI-10 | Dark Mode | Implementiert | theme.py register, web/app.css | – |
| UI-11 | Light Mode | Implementiert | theme.py register, web/app.css | – |
| UI-12 | Undo/Redo | Implementiert | editor.py EditorDialog.do_undo, editor.py EditorDialog.do_redo | Nur Desktop |
| UI-13 | Tooltips und Hilfen | Implementiert | web/app.js (Kurzhilfen), LIESMICH.txt | In der App kurze Hinweise statt Kurzhilfen |
| UI-14 | Vorher-/Nachher-Vergleich | Implementiert | compare.py compare, restore.py sample | – |

### Batch und Automatisierung

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| BAT-01 | Processing Queue | Implementiert | gui.py _work, webapp.py Queue, store.py load_queue | – |
| BAT-02 | Batch Processing | Implementiert | gui.py _add_films, _enqueue_pairs; webapp.py pairs_add; Test: tests/test_ordner.py | – |
| BAT-03 | Parallel Processing | Nicht implementiert | analysis.py _workers | Ein Auftrag nach dem anderen, darin aber parallel |
| BAT-04 | Pause/Resume | Implementiert | ff.py _Cancel.pause; Test: tests/test_ordner.py | Hält den laufenden Auftrag an. Das Zusammenfügen der MKV läuft zu Ende |
| BAT-05 | Job Priority | Implementiert | webapp.py shift, gui.py _shift; Test: tests/test_ordner.py | Reihenfolge ändern |
| BAT-06 | Auto Retry | Implementiert | webapp.py _run, library.py transient; Test: tests/test_ordner.py | Einmal, und nur bei kurzen Störungen |
| BAT-07 | Workflow-Regeln | Teilweise | library.py Watch, notify; Profile | Ordner überwachen, anpassen, Medienserver Bescheid geben. Keine frei baubaren Regeln |
| BAT-08 | CLI Mode | Implementiert | cli.py main | – |
| BAT-09 | Watch Folder Automation | Implementiert | webapp.py _watch_loop, _watch_pair; Test: tests/test_ordner.py | – |
| BAT-10 | Benachrichtigungen | Implementiert | gui.py _notify_done, mac.py notify | Fehlt in der Browser-Version |

### Projekte und Berichte

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| PRJ-01 | Projektdatei | Implementiert | pipeline.py save_project, pipeline.py load_project | – |
| PRJ-02 | Projekt-Datenbank | Nicht implementiert | keine Fundstelle | – |
| PRJ-03 | Verarbeitungshistorie | Implementiert | store.py history, report.py write | – |
| PRJ-04 | Analysebericht | Implementiert | techinfo.py compare, report.py write | – |
| PRJ-05 | Sync-Bericht | Implementiert | report.py write | – |
| PRJ-06 | JSON-Export | Implementiert | pipeline.py save_project | – |
| PRJ-07 | Logs | Implementiert | pipeline.py run_job, bugreport.py make_zip | – |
| PRJ-08 | Wiederherstellung | Teilweise | store.py load_queue, webapp.py retry, Test: tests/test_merken.py Merken | Aufträge und fertige Analysen überstehen einen Absturz, eine halbe Analyse beginnt neu |

### Technik

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| TEC-01 | FFmpeg-Integration | Implementiert | ff.py check_tools, ff.py run_progress, ff.py PCMStream | – |
| TEC-02 | MKVToolNix-Integration | Nicht relevant | keine Fundstelle | ffmpeg samt eigener Verzahnungsprüfung deckt das ab |
| TEC-03 | GPU-Beschleunigung | Implementiert | video.py hw_pays, speech.py get_model | Whisper auf NVIDIA, Vulkan und Apple-Chips. Bilder liest, was schneller ist |
| TEC-04 | Multi-Core | Implementiert | analysis.py _workers | – |
| TEC-05 | Ressourcenlimits | Implementiert | ff.py set_gentle, cores; Test: tests/test_pruefen.py | Halbe Kerne, niedrige Priorität. Keine Grenze für Speicher |
| TEC-06 | Portable Mode | Implementiert | branding.py portable_dir; Test: tests/test_pruefen.py | Ordner „DubSync-Daten“ neben dem Programm anlegen |
| TEC-07 | Fehlerbehandlung | Implementiert | ff.py run_progress, ff.py read_note, bugreport.py make_zip | – |
| TEC-08 | Abbruch-Sicherheit | Implementiert | pipeline.py _deliver, pipeline.py run_job, Test: tests/test_auftrag.py test_abbruch_laesst_alles_wie_es_war | – |
| TEC-09 | Cross-Platform | Teilweise | mac.py support_dir, player.py MediaPlayer | Windows und macOS; Linux hat Codezweige, ist aber ungetestet |
| TEC-10 | Plugin-System | Nicht implementiert | keine Fundstelle | – |

### Integrationen

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| INT-01 | Plex-Integration | Implementiert | library.py notify; Test: tests/test_ordner.py | Gegen einen nachgebauten Server geprüft, nicht gegen ein echtes Plex |
| INT-02 | Jellyfin-Integration | Implementiert | library.py notify; Test: tests/test_ordner.py | Gegen einen nachgebauten Server geprüft, nicht gegen ein echtes Jellyfin |
| INT-03 | Emby-Integration | Implementiert | library.py notify; Test: tests/test_ordner.py | Gegen einen nachgebauten Server geprüft, nicht gegen ein echtes Emby |
| INT-04 | Metadata Provider | Implementiert | namesearch.py tmdb_search, namesearch.py wiki_search, namesearch.py tvmaze_search | Nur Desktop |
| INT-05 | API | Implementiert | API.md, webapp.py ROUTES | – |
