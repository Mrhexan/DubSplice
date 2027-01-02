# Movie Dub Tool: Feature-Ideen und Bestandsaufnahme

**Status:** *Implementiert* = mit der Bedienung verbunden und gelaufen. *Teilweise* = ein Teil geht, das Fehlende steht dabei. *Nicht implementiert* = im Code nichts Passendes gefunden.
Die neuen Ideen (Teil A und C bis M) sind am Code nachgesehen und, wo sie dasselbe meinen, zusammengefasst. Teil B ist der ursprüngliche Katalog.

## Übersicht

| | Implementiert | Teilweise | Nicht implementiert | Nicht relevant |
|---|---|---|---|---|
| Teil A, neue Ideen (82) | 80 | 0 | 2 | – |
| Teil C, Ideen für Synchronisation und Klang (27) | 24 | 0 | 3 | – |
| Teil D, Restaurierung und Technik (12) | 11 | 0 | 1 | – |
| Teil E, Synchronfassungen verstehen (13) | 10 | 0 | 3 | – |
| Teil F, Dubbing-Plattform (8) | 7 | 0 | 1 | – |
| Teil G, Serien, Sammlung und Prüfwerkzeuge (12) | 11 | 0 | 1 | – |
| Teil H, kontrollierter Arbeitsablauf (27) | 26 | 0 | 1 | – |
| Teil I, eigene Sammlung prüfen (8) | 7 | 0 | 1 | – |
| Teil J, Werkzeuge für Erfahrene (16) | 14 | 0 | 2 | – |
| Teil K, beheben statt nur finden (5) | 5 | 0 | 0 | – |
| Teil L, alte Aufnahmen und Alltag (14) | 14 | 0 | 0 | – |
| Teil M, als Nächstes (532) | 518 | 10 | 4 | – |
| Teil B, bisheriger Katalog (161) | 151 | 0 | 0 | 10 |

## Empfohlene Reihenfolge

Bis auf 14 Punkte in Teil M ist der Katalog abgearbeitet (26.12.2026). 15 Punkte bleiben bewusst weg, der Grund steht jeweils dabei. Was weitergeht:

1. **Neue Funktionen an echten Filmen erproben:** Tempo begradigen, Schilder ablesen, neue Referenz, mehrere Sprachen.
2. **Mit weiteren echten Filmen prüfen.** Fast jeder neue Film hat bisher einen Mangel gezeigt.
3. **Unter Windows von Hand ausprobieren.** Die Tests laufen dort bei jeder Änderung, die Fenster hat aber noch niemand bedient.

**Eher nicht:** Lippenvergleich am Bild, Hall entfernen, mehrere Rechner, Codec-Artefakte, Sprecher erkennen. Viel Aufwand oder unzuverlässig.

**Zur Architektur:** App, Browser und Kommandozeile benutzen dieselbe Verarbeitung (`pipeline.run_job`), die Warteschlange übersteht einen Neustart (`store.py`). Der Filmbestand liegt in einer SQLite-Datei (`stock.py`).

## Teil A: Neue Ideen

### 1. Movie Intelligence

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Movie Fingerprint | Implementiert | video.py fingerprints, cache.py; Test: tests/test_pruefen.py | Gespeichert und am Inhalt wiedererkannt | – |
| Release Similarity Score | Implementiert | pipeline.py check_pair (fit) | Passung in Prozent aus Ton und Länge | – |
| Scene Timeline Mapping | Implementiert | pipeline.py _analyze, _fill_from_shots | – | – |
| Audio Scene Classification | Implementiert | control.py shared, voice | Teilweise das Ziel: Stimme, Musik ohne Stimme und Lieder werden unterschieden. Mehr bräuchte ein eigenes Modell | – |
| Version Confidence | Implementiert | pipeline.py check_pair (fit), checks.py traffic_light | – | – |
| Opening / Ending Sequence Matcher | Implementiert | checks.py find_checks (head, tail) | – | – |
| Credits Matcher | Implementiert | checks.py find_checks (tail), pipeline.py _foreign_ends | Abspann als eigener Prüfpunkt | – |
| Aspect Ratio Change Detection | Implementiert | picture.py look, findings; Test: tests/test_bild.py | Stichproben über den Film, nicht jedes Bild | – |
| Source Anomaly Detection | Implementiert | losses.py, picture.py findings, ff.py read_note, techinfo.py notes | – | – |

### 2. Intelligent Audio Replacement

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Segmentweise Komposition aus mehreren Quellen | Implementiert | pipeline.py _second_source, _splice_second | Höchstens zwei anzupassende Fassungen | – |
| Fehlende Abschnitte finden und füllen | Implementiert | control.py refill, settle, through, losses.py fill_holes; Test: tests/test_kleinteile.py | – | – |
| Übergänge prüfen, überblenden, markieren | Implementiert | pipeline.py _transition_check, checks.py level_jumps | – | – |
| Freigabe vor dem Einsetzen | Implementiert | webapp.py _review, edits.py, web/app.js | – | – |
| Originalton als Backup | Implementiert | output.py plan_tracks | – | – |

### 3. Audio Forensics

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Wellenform-Vergleich | Implementiert | web/app.js timeline, drStrip | Im Dub Doctor Lautstärke beider Spuren übereinander | – |
| Spektrogramm, Frequenzanalyse | Implementiert | spectrum.py, webapp.py _spectrum; Test: tests/test_pruefen.py | – | – |
| Phase, vertauschte Kanäle | Implementiert | quality.py measure, _surround; doctor.py _swapped; Test: tests/test_pruefen.py | Links und rechts vertauscht nur mit Originalton | – |
| Clipping-Verteilung | Implementiert | scenes.py distorted, doctor.py check | – | – |
| Lautheits-Verteilung, Dynamik, LRA | Implementiert | scenes.py measure, web/app.js drStrip, quality.py _whole | – | – |
| Stille-Verteilung | Implementiert | checks.py silent, control.py missing, doctor.py matrix | – | – |
| Transienten, Codec-Artefakte | Nicht implementiert | – | Schwer zuverlässig, wenig Nutzen | nein |
| Audio Source Quality Score | Implementiert | quality.py measure, judge; tests/test_bewerten.py | – | – |

### 4. Video Forensics

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Defekte Bilder, Blockbildung, Banding | Implementiert | picture.py blocks, findings (faulty) | Farbabstufungen bewusst nicht: Sie stören den Ton nicht, und das Bild wird nicht verändert | – |
| Standbild, schwarze Bilder | Implementiert | picture.py faults; Test: tests/test_bild.py | Ab 8 s mitten im Film | – |
| Doppelte / fehlende Bilder | Implementiert | picture.py zero_frames, faults (Standbild) | Einzelne doppelte Bilder nur bei AVI-Aufnahmen | – |
| Bildstörung (durchlaufendes VHS-Bild) | Implementiert | picture.py _rolling; checks.py runs_on; Test: tests/test_bild.py | – | – |
| Hochskaliertes 4K erkennen | Implementiert | picture.py detail | Gemessen wird ab 700 Zeilen. Weiche alte Filme können ebenso aussehen, deshalb nur ein Hinweis | – |
| Variable Bildrate | Implementiert | techinfo.py compare | – | – |
| Farbraum und Farbbereich vergleichen | Implementiert | techinfo.py compare | – | – |
| HDR-Metadaten prüfen | Implementiert | techinfo.py lost_hdr, tests/ | Dolby Vision nur Vorhandensein | – |
| Bitraten-Verteilung | Implementiert | packets.py; --inside; Test: tests/test_rest.py VonInnen | Als Kurve im Dub Doctor unter „Datei von innen“ | – |

### 5. Dub Project Templates

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Eigene Vorlagen | Implementiert | store.py profiles; App, Browser, --profile | – | – |
| Format, Namen, Untertitel, Release-Regeln | Implementiert | store.py PROFILE | – | – |
| Zielordner, Sprachprioritäten, Spurauswahl | Implementiert | store.py PROFILE, output.py only_langs; Test: tests/test_pruefen.py | Der Zielordner gehört bewusst zum Film, nicht zum Profil | – |
| Mitgelieferte Vorlagen | Implementiert | store.py TEMPLATES | Archiv, Fernseher, VHS | – |
| Vorlagen austauschen | Implementiert | store.py export_profiles, import_profiles | – | – |

### 6. Automatische Fehlerdiagnose

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Ursache und Folge erklären | Implementiert | diagnose.py findings; tests/test_diagnose.py | – | – |
| FFmpeg-Fehler verständlich | Implementiert | diagnose.py explain | Die häufigsten Ursachen, Unbekanntes bleibt im Wortlaut | – |
| Fehlende Spur, defekte Quelle | Implementiert | pipeline.py _verify_output, ff.py read_note, read_all_mono | Liest ffmpeg fast nichts, bricht DubSplice mit klarer Meldung ab | – |
| Speicherplatz-Warnung | Implementiert | pipeline.py _disk_check | – | – |
| Metadaten-Verlust | Implementiert | techinfo.py lost_hdr, _verify_output | – | – |
| Engpass-Erkennung | Implementiert | jobs.py Tracker.spent; pipeline.py | Das Protokoll nennt nach jedem Film die vier längsten Schritte | – |

### 7. Smart File Management

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Dateinamen, Release-Gruppe | Implementiert | namesearch.py, release.py | – | – |
| Ordnerstruktur anlegen | Implementiert | library.py folder_for | – | – |
| Gleiche / ähnliche Dateien finden | Implementiert | archive.py duplicates; stock.py; --same-films | – | – |
| Temporäre Dateien, Quellen geschützt | Implementiert | pipeline.py _deliver, _tmp | – | – |
| Verlauf der Aufträge | Implementiert | store.py | – | – |

### 8. Professional Preview Studio

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Abspielen, Quelle wechseln, Stellen markieren | Implementiert | web/app.js timeline, cutTour; webapp.py edit | – | – |
| A/B-Vergleich zweier fertiger Dateien | Implementiert | compare.py | – | – |
| Vorher-/Nachher bei der Auffrischung | Implementiert | web/app.js, restore.py | – | – |
| Synchronpunkte setzen | Implementiert | anchor.py, web/app.js anchorBox | – | – |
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
| Chapter Name Generator | Implementiert | video.py chapters; webapp.py _chapters | Setzt Kapitel an Szenenwechseln und lässt sie in der Kontrolle benennen. Namen erfindet es keine | – |
| Metadata Consistency | Implementiert | techinfo.py compare, pipeline.py _verify_output | Jahr aus den Dateinamen | – |
| Stream Duration Checker | Implementiert | losses.py avi_holes, pipeline.py _close_losses | – | – |
| Timestamp Analyzer | Implementiert | filecheck.py scan, ts_problems | – | – |
| Variable Frame Duration Analyzer | Implementiert | packets.py; --inside; Test: tests/test_rest.py VonInnen | – | – |
| Audio Resampling Warning | Implementiert | techinfo.py compare | – | – |
| Codec Profile Inspector | Implementiert | techinfo.py compare | – | – |
| Container Overhead Analyzer | Implementiert | packets.py; --inside; Test: tests/test_rest.py VonInnen | – | – |
| Source Reliability Score | Implementiert | quality.py judge, losses.py | Nur für den Ton, nicht für das Bild | – |
| Automatic Output Verification | Implementiert | pipeline.py _verify_output | – | – |
| Job Resource Forecast | Implementiert | _disk_check (Platz), store.py pace (Dauer, im Browser) | Dauer aus den letzten Aufträgen | – |
| Processing Benchmark | Implementiert | tools/tempo.py | – | – |
| Preset Import/Export | Implementiert | store.py export_profiles, import_profiles | – | – |
| Diagnostic Bundle Export | Implementiert | bugreport.py make_zip | – | – |

## Teil C: Ideen für Synchronisation und Klang

Neu aufgenommen am 24.12.2026. Aufgeführt ist, was fehlt oder nur teilweise da ist. **Schon vorhanden** sind: Dialoge und Sprechpausen vergleichen, Szenen nach Bild und Ton zuordnen, fehlende und doppelt verwendete Szenen erkennen, Rauschen, Übersteuerung und Kanalfehler der ganzen Spur bewerten, Rauschen und Knackser mindern, Lautstärkesprünge an Schnitten melden, Übergänge einzeln anhören, fehlende Szenen aus einer zweiten Fassung nehmen.

### Dialoge zuordnen und prüfen

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Sätze über Übersetzung zuordnen (Speech-to-Speech Matching) | Implementiert | meaning.py find, offsets; anchor.py suggest; pipeline.py _by_meaning; doctor.py _meant; Test: tests/test_bedeutung.py | Als Vorschlag beim Zuordnen und als Gegenprobe. Verschiebt nichts von selbst | – |
| Satzanfang und Satzende genau prüfen | Implementiert | control.py dialogs, dubs.py timing, meaning.py; Test: tests/test_fassungen.py | Als Mittelwert und als Stellen mit deutlichem Versatz | – |
| Fehlende Sätze und Wörter finden | Implementiert | control.py sentences, missing; doctor.py check; Test: tests/test_kleinteile.py Saetze | Ab 1 s. Kürzere Ausrufe überhört die Spracherkennung zu oft | – |
| Abgeschnittene Wörter an Schnitten | Implementiert | control.py whole_words, chopped; pipeline.py _speech_transitions, _keep_sentences; Test: tests/test_kleinteile.py Saetze | Nicht bei Aufnahmen mit verlorenem Ton und nicht im Dub Doctor: Er sieht nur die fertige Spur | – |
| Sicherheit der Dialog-Zuordnung anzeigen | Implementiert | control.py text, pipeline.py _by_meaning | Nennt, was es bestätigt: Geräusche oder Zahl der Sätze | – |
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
| Rauschen, Raumklang und Hall vor und nach dem Schnitt | Implementiert | match.py, transitions.py, scenes.py timbre_changes; Tests: test_klang.py, test_pruefen.py | Hall wird bewusst nicht angeglichen, siehe decision.md | – |
| Stereo- und Surround-Wechsel | Implementiert | scenes.py width_changes | Mono und Stereo, nicht einzelne Raumklang-Kanäle | – |
| Länge der Überblendung passend wählen | Implementiert | pipeline.py _xf_for, _soft_cuts; Test: tests/test_suche.py | – | – |

### Musik und Geräusche

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Musik- und Geräuschwechsel zwischen Quellen erkennen | Implementiert | scenes.py other_music | Im Dub Doctor, ab 30 s ohne Stimmen | – |
| Dialog und Musik getrennt mischen | Implementiert | surround.py; --surround --voices | Ohne KI: Aus dem Original in 5.1 entsteht ein eigener Kanal für die Stimmen, der sich anheben lässt. Nur mit 5.1 im Original | – |

### Reparatur

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Kurze Aussetzer reparieren | Implementiert | losses.py dropouts, fill_holes; pipeline.py _detect_errors; Test: tests/test_suche.py | 0,04 bis 2 s. An fünf echten Aufnahmen kein Fehlalarm, aber auch keiner gefunden | – |
| Übersteuerung mindern | Implementiert | restore.py declip; Test: tests/test_dynamik.py | – | – |
| Leise Dialoge gezielt anheben, Pegel über den Film angleichen | Implementiert | dynamics.py lift, limit; pipeline.py _level_plan; Test: tests/test_dynamik.py Kurve | Ohne eigene Hörprobe vorab, dafür gibt es den Testclip | – |
| Hall mindern | Nicht implementiert | – | Klingt schnell künstlich | nein |

### Gesamturteil

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Dub Quality Report mit Teilnoten | Implementiert | doctor.py check; tests/test_doctor.py | – | – |
| Dub Doctor: fertigen Film von irgendwoher prüfen | Implementiert | doctor.py; Browser, App, --doctor | Braucht den Originalton in derselben Datei | – |
| Problemstellen direkt abspielen | Implementiert | web/app.js clipBox, webapp.py _history_clip, doctor.py clip | Im Browser | – |
| Vorher-/Nachher-Note | Implementiert | pipeline.py (grades), diagnose.py; Test: tests/test_suche.py | Wenn der Ton bearbeitet wurde | – |
| Drift vorhersagen | Nicht implementiert | – | Unnötig: Der ganze Film wird ohnehin gemessen | nein |

## Teil D: Restaurierung und Technik

Neu aufgenommen am 25.12.2026 aus einer Durchsicht des Codes. **Schon vorhanden** sind daraus: schlechte Stellen aus einer zweiten Fassung ersetzen, Rauschen, Verständlichkeit, Übersteuerung und Klangfarbe je Stelle messen, fehlende Sätze und zerteilte Wörter, leise Dialoge anheben mit Limiter, Mono/Stereo- und Klangwechsel, Verlauf der Klangnote im Dub Doctor, Medienserver, Bildstörungen.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Austausch besserer Stellen vorher freigeben | Implementiert | pipeline.py _take_better; Test: tests/test_dynamik.py | Mit eingeschalteter Kontrolle | – |
| Mehr als zwei Tonquellen (Multi-Source Timeline) | Implementiert | pipeline.py _versions, _splice_second; Test: tests/test_dynamik.py | Der Reihe nach, keine eigene Zeile je Quelle | – |
| Note für jeden Übergang | Implementiert | transitions.py, pipeline.py, report.py; Test: tests/test_pruefen.py | Hintergrund und Klangfarbe, verglichen mit dem Original | – |
| Raumklang (Hall) am Schnitt vergleichen | Nicht implementiert | transitions.py | Bewusst nicht: In wenigen Sekunden mit Stimmen und Musik ist Nachhall nicht verlässlich messbar. Hintergrund und Klangfarbe decken das meiste ab | nein |
| Länge der Überblendung nach dem Klang | Implementiert | pipeline.py _soft_cuts; Test: tests/test_suche.py | Bis 0,4 s, nur in Sprechpausen | – |
| Spektrogramm beim Abspielen | Implementiert | spectrum.py, webapp.py _spectrum; Test: tests/test_pruefen.py | Im Browser beim Abspielen einer Stelle | – |
| Messungen wiederverwenden (Fingerprint-Cache) | Implementiert | cache.py, video.py fingerprints; Test: tests/test_pruefen.py | Die Bilder, das ist der längste Teil. Ton wird neu gelesen | – |
| Abgebrochene Analyse fortsetzen | Implementiert | cache.py, store.py load_queue | Bilder und fertige Analysen bleiben erhalten, nur kurze Schritte laufen neu | – |
| Tempo messen (Benchmark, Apple Silicon) | Implementiert | tools/tempo.py | An einem künstlichen Film, mit Vergleich zu früheren Messungen | – |
| Einheitliches Protokoll mit Ereignissen | Implementiert | cli.py --events; Test: tests/test_rest.py Kleines | Eine Zeile JSON je Ereignis | – |
| pipeline.py in Bausteine aufteilen | Implementiert | jobs.py, align.py, refine.py, cutlist.py, assemble.py, listening.py, verify.py, project.py, versions.py, picture.py | Von über 4000 auf unter 800 Zeilen, Aufbau in agent.md | – |
| Tests mit echten Problemfilmen | Implementiert | tests/, doctor.py many, worse | Filme dürfen nicht beiliegen. Auf dem eigenen Rechner prüft --doctor-folder acht fertige Filme gegen ihre letzten Noten | – |

## Teil E: Synchronfassungen verstehen und vergleichen

Neu aufgenommen am 25.12.2026. **Schon vorhanden** sind daraus: fehlende Sätze, zerteilte Wörter, Raumgeräusch und Klangfarbe angleichen, Knackser, Rauschen und Übersteuerung mindern, verzerrte Stellen, Sprache einer Spur erkennen, Dub Doctor mit Teilnoten, Original gegen Synchronfassung, zwei fertige Fassungen vergleichen, ganze Staffeln und Filmordner.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Dieselbe Synchronfassung oder eine neue Aufnahme? (Alternate Take, Dub Version) | Implementiert | dubs.py same_voices, compare.py; Test: tests/test_fassungen.py | Beim Vergleich zweier Fassungen | – |
| Fassung bestimmen (Kino, TV, Extended) | Implementiert | diagnose.py _edition; Test: tests/test_suche.py | Gekürzt, länger oder anders geschnitten. Einen Namen wie Director’s Cut kann es nicht wissen | – |
| Einsatzzeiten der Dialoge vergleichen (Dialogue Timing Report) | Implementiert | dubs.py timing, doctor.py; Test: tests/test_fassungen.py | Als ein Satz im Dub Doctor | – |
| Fremde Sprache mitten in der Spur | Implementiert | dubs.py language_map, foreign_spans; doctor.py; Test: tests/test_fassungen.py | Stichprobe alle zwei Minuten, kurze Sätze entgehen ihr | – |
| Mehr als zwei Synchronfassungen vergleichen | Implementiert | doctor.py matrix | In einer Datei. Getrennte Dateien weiter zu zweit | – |
| Abweichende Übersetzungen anzeigen (Dialogue Variants) | Implementiert | transcript.py report, pair; cli.py --transcript; Test: tests/test_suche.py | Mitschrift nebeneinander, mit Hörfehlern. Kommandozeile | – |
| Folgen ohne Nummer am Ton zuordnen | Implementiert | library.py pair | Bei Serien mehr Versuche je Folge, dauert entsprechend | – |
| Tonspuren nach Inhalt erkennen (Kommentar, Hörfassung) | Implementiert | dubs.py kind, quality.py label; Test: tests/test_fassungen.py | Beim Bewerten mehrerer Spuren derselben Datei | – |
| Sprecher gruppieren, gleiche Stimme prüfen (Voice Cast, Consistency) | Nicht implementiert | dna.py | Bewusst nicht: Braucht ein eigenes Stimmenmodell. Ob es dieselbe Aufnahme ist, erkennt dna.py | nein |
| Nachvertonte Dialoge erkennen (ADR) | Nicht implementiert | – | Jede Synchronfassung ist nachvertont, ein Unterschied ist kaum messbar | nein |
| Atemgeräusche, Plosive | Nicht implementiert | – | Gehören zur Aufnahme, ein Eingriff schadet eher | nein |
| Synchronstudio und Fassung speichern (Dub Metadata) | Implementiert | issues.py memo; --note | Als freie Notiz zum Film, durchsuchbar. Messen lässt sich das Studio nicht | – |
| Sammlung verwalten, Wissensgraph | Implementiert | stock.py; advice.py | Filmbestand mit Auswertungen, siehe Teil M. Ein Wissensgraph ist es nicht | – |

## Teil F: Dubbing-Plattform

Neu aufgenommen am 25.12.2026 aus einer Produkt-Roadmap. **Schon vorhanden** sind daraus: Szenen trotz anderer Schnitte zuordnen und als Projekt speichern, Sätze über Sprachen hinweg zuordnen, gleiche oder andere Sprachaufnahmen erkennen, Sprachwechsel, Rauschen, Brummen, Klicks und Übersteuerung mindern, Raumton erzeugen, Lautheit abschnittsweise, sichere Fehler von möglichen unterscheiden (Diagnose), mehrere Sprachen in einer MKV, Berichte.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Passung vor dem Start in Prozent (Compatibility Score) | Implementiert | pipeline.py check_pair (fit) | Ton und Länge. Das Bild wird im Schnelltest nicht gelesen | – |
| Befunde auf einer Zeitleiste, anklickbar (Quality Timeline) | Implementiert | web/app.js cutLane, clipBox; webapp.py _history_clip | Im Browser | – |
| Alle Sprachen einer Datei vergleichen (Language Matrix) | Implementiert | doctor.py matrix, matrix_lines | Ab drei Tonspuren | – |
| Passen Untertitel und Synchronfassung zusammen? | Implementiert | transcript.py agreement; Test: tests/test_suche.py | Untertitel derselben Sprache in derselben Datei | – |
| Was mit einer Stelle geschah (Dialogue Integrity) | Implementiert | report.py, Projektdatei | Je Stück: Herkunft, Versatz, Pegel, Übergangsnote | – |
| Quellenkatalog mit früheren Messungen (Dub Database) | Implementiert | stock.py | Filmbestand mit gespeichertem Klangverlauf | – |
| Trailer und fremder Vorspann erkennen und abschneiden | Implementiert | pipeline.py _foreign_ends, output.py trim; Test: tests/test_spuren.py | Ab einer Minute, an echtem Film geprüft | – |
| Lippenbewegung prüfen, Sprecher-Datenbank | Nicht implementiert | – | Bewusst nicht, siehe decision.md | nein |

## Teil G: Serien, Sammlung und Prüfwerkzeuge

Neu aufgenommen am 25.12.2026, ausgewählt aus gut hundert Vorschlägen. **Schon vorhanden** sind daraus unter anderem: umgestellte und gekürzte Szenen, Zuordnung auf das Bild genau, Tempo und Bildrate, doppelt verwendete Stellen, zwei Fassungen mit Zeitleiste vergleichen, Herkunft jedes Stücks im Bericht, Kanalfehler, Rangliste der Tonspuren, Profile für die Ausgabe.
**Bewusst nicht** aufgenommen: Alter und Gefühle einer Stimme, einzelne Laute, Hall entfernen, Lippen. Das braucht große Modelle und bliebe unzuverlässig.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Ganze Staffel oder Sammlung prüfen, Ausreißer nennen (Batch Doctor, Season Consistency) | Implementiert | doctor.py many, outliers; cli.py doctor_folder; Test: tests/test_pruefen.py | Nur Kommandozeile | – |
| Marker für Schnittprogramme ausgeben (Marker Exchange) | Implementiert | markers.py, webapp.py _markers; Test: tests/test_pruefen.py | Audacity, DaVinci Resolve (EDL), CSV. In den Programmen selbst nicht ausprobiert | – |
| Prüfen, ob eine Programmänderung Filme schlechter macht (Quality Regression) | Implementiert | doctor.py many, worse; Test: tests/test_pruefen.py | Merkt sich die Noten je Ordner | – |
| Einen Satz in der Sammlung wiederfinden (Dialogue DNA Search) | Implementiert | dna.py search, transcript.py search; cli.py --find-sound, --find-text; Test: tests/test_suche.py | Als Tonstück oder als Text. Kommandozeile | – |
| Bekannte Synchronfassung wiedererkennen (Dub DNA) | Implementiert | dna.py same_dub; cli.py --same-dub; Test: tests/test_suche.py | Auch bei anderem Schnitt und PAL-Tempo. An echten Filmen 100 % gegen 0 % | – |
| Blind vergleichen (A/B/X) | Implementiert | compare.py _blind; Test: tests/test_rest.py Kleines | Im Vergleichsbericht, mit Aussage, ob das Ergebnis Zufall sein kann | – |
| Woher stammt ein Abschnitt fremder Filme? (Dub Autopsy) | Implementiert | scenes.py timbre_changes, width_changes; doctor.py _foreign; dna.py search | Klangwechsel, Mono/Stereo-Wechsel, Originalton. Die Quelle selbst findet dna.py, wenn sie vorliegt | – |
| 5.1-Ton prüfen: Dialog in der Mitte, Kanäle vertauscht, Verlust beim Mischen | Implementiert | quality.py _surround, judge; Test: tests/test_pruefen.py | Nur an künstlichen Spuren geprüft, 7.1 nicht | – |
| Netzbrummen erkennen und benennen | Implementiert | quality.py _hum; Test: tests/test_pruefen.py | 50 und 60 Hz | – |
| Eine Stelle in allen Sprachen der Datei abspielen (Multi-Dub Scene Browser) | Implementiert | web/app.js clipBox, doctor.py clip | Im Browser beim Dub Doctor | – |
| Rückblick und Vorspann bei Serien ausnehmen (Recap, Intro) | Nicht implementiert | checks.py find_checks | Bewusst nicht: Sie stören nur, wenn sie verschieden sind, und dann erscheinen sie als Prüfpunkt | nein |
| Reparaturplan vorschlagen (Restoration Planner) | Implementiert | diagnose.py findings, summary; doctor.py | Jeder Befund nennt Ursache und Abhilfe, das Wichtigste zuerst | – |

## Teil H: Kontrollierter Arbeitsablauf

Neu aufgenommen am 25.12.2026. Leitidee: Jede Änderung nachvollziehbar vorschlagen, überprüfbar ausführen und zurücknehmen können.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Reparatur vor dem Anwenden ansehen und hören (Repair Preview) | Implementiert | anchor.py clip; webapp.py restore_sample, sound | Vorschau mit Bild beim Zuordnen, vorher und nachher beim Auffrischen | – |
| Welche Nachbarstellen eine Änderung berührt (Impact Map) | Implementiert | webapp.py _mine; web/app.js timeline | Jede Änderung wirkt nur in ihrem Bereich, die Liste nennt ihn | – |
| Mehrere Vorschläge für eine Problemstelle, mit Begründung | Implementiert | anchor.py suggest; Test: tests/test_kleinteile.py | Sprechrhythmus, Bild, Bedeutung | – |
| Eigene Regeln je Stelle: hier immer Original, nichts ersetzen (Constraints) | Implementiert | webapp.py force, anchor.py apply; Test: tests/test_begutachten.py | In der Kontrolle vor dem Schreiben. Was von Hand gesetzt ist, ändert auch eine zweite Fassung nicht | – |
| Einzelne Eingriffe zurücknehmen | Implementiert | webapp.py anchor_drop, move, choose; Test: tests/test_begutachten.py | Bis zum Schreiben, danach über das Projekt | – |
| Vorsichtig, ausgewogen oder möglichst vollständig (Presets) | Implementiert | store.py TEMPLATES | Als Vorlagen bei den Profilen | – |
| Unsichere Stellen an einem Ort sammeln (Uncertainty Queue) | Implementiert | webapp.py _review_view, web/app.js drawReview | Prüfpunkte und auffällige Stellen vor dem Schreiben | – |
| Fertige Filme nachrechnen: kommt dasselbe heraus? (Golden Output, Test Corpus) | Implementiert | golden.py; cli.py --golden; Test: tests/test_begutachten.py | Mit den Projektdateien auf dem eigenen Rechner. Filme liegen nicht bei | – |
| Stimmt die angegebene Sicherheit? (Confidence Calibration) | Implementiert | golden.py sure | Läuft beim Nachrechnen mit | – |
| Problemstellen als Testfall ausgeben | Implementiert | handoff.py pack; Test: tests/test_begutachten.py | Ton beider Quellen an der Stelle, mit Zeiten und Versatz | – |
| Fehlalarme markieren und auswerten | Implementiert | issues.py mark, mistaken; cli.py --mistakes; Test: tests/test_begutachten.py | Die Tests daraus schreibt weiterhin ein Mensch | – |
| Befunde mit Stand und Notiz, bleibt je Film erhalten (Review Session, Known Issues) | Implementiert | issues.py; web/app.js issueBox; Test: tests/test_begutachten.py | Offen, erledigt, später, kein Fehler. Im Browser | – |
| Was ist seit der letzten Prüfung neu oder weg? (Review Diff) | Implementiert | issues.py changes; Test: tests/test_begutachten.py | Beim Dub Doctor | – |
| Erst schreiben, wenn alles bestätigt ist (Approval Gate) | Implementiert | pipeline.py review, _deliver | Mit eingeschalteter Kontrolle. Eine Datei mit Mängeln ersetzt nie eine gute | – |
| Paket zum Weitergeben (Review Handoff) | Implementiert | handoff.py; Test: tests/test_begutachten.py | Befunde, Bericht, Marker, kurze Ausschnitte. Ohne Benutzername und Ordner | – |
| Warum liegt hier dieser Ton? (Decision History) | Implementiert | manifest.py why; Test: tests/test_begutachten.py | Je Stück ein Satz, im Manifest | – |
| Spuren gegen Regeln prüfen, Hinweise für Fernseher | Implementiert | trackrules.py; doctor.py; Test: tests/test_begutachten.py | Standardspur, Sprache, Forced, gleiche Namen, heikle Formate. Keine Profile je Gerät | – |
| Was hat sich an Spuren und Angaben geändert? (Metadata Diff) | Implementiert | manifest.py diff; cli.py --meta-diff; Test: tests/test_begutachten.py | – | – |
| Herkunft, Einstellungen und Werkzeuge festhalten (Output Manifest) | Implementiert | manifest.py; Test: tests/test_begutachten.py | Auf Wunsch neben der Datei, ohne Ordnernamen | – |
| Nur Geändertes neu schreiben (Partial Export) | Implementiert | pipeline.py project_file | Mit dem Projekt entfällt die Analyse. Bild und übrige Spuren werden immer nur kopiert | – |
| Zeitleiste im Browser mit Zoom, zwei Spuren und Bearbeitung | Implementiert | web/app.js timeline; webapp.py lane; Test: tests/test_begutachten.py | Von Hand im Browser geprüft. Feineres Bearbeiten weiter in der App | – |
| Untertitel inhaltlich prüfen (Subtitle QC) | Implementiert | subcheck.py check; doctor.py; Test: tests/test_begutachten.py | Zeichensatz, Sprache, Lücken, Überlappung, Lesetempo. Nur Text, keine Bild-Untertitel | – |
| Kanäle von Hand zuordnen (Channel Mapping) | Implementiert | jobs.py channel_filter; Test: tests/test_begutachten.py | Links und rechts, Kino-Reihenfolge. Beliebig mit --channel-map | – |
| Bildfehler der Quellen vor dem Schreiben melden | Implementiert | pipeline.py, webapp.py _review_view; Test: tests/test_begutachten.py | In der Kontrolle. Beim Wählen der Datei selbst noch nicht | – |
| Meldungen im Browser | Implementiert | web/app.js tell, watchJobs | Solange die Seite offen ist. Die Meldung selbst nicht automatisch getestet | – |
| Untertitel in der Oberfläche ausrichten | Implementiert | subcheck.py fit_files; webapp.py subs_start; Test: tests/test_befehle.py | – | – |
| Mit echten Medienservern testen | Nicht implementiert | library.py notify | Bewusst nicht: Dafür müssten Jellyfin, Emby und Plex laufen. Geprüft ist gegen eine Nachbildung | nein |

## Teil I: Eigene Sammlung prüfen

Neu aufgenommen am 25.12.2026. **Schon vorhanden** sind daraus: Namen auswerten, Rangliste der Tonspuren, dieselbe Fassung wiedererkennen, falsch benannte Sprachen, Ordner überwachen, Projekte und Warteschlange nach einem Abbruch fortsetzen, fertige Datei noch einmal einlesen, Verlauf, Staffeln auf Ausreißer prüfen, Profile austauschen.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Welche Tonquelle passt zu welchem Film? (Compatibility Matrix) | Implementiert | archive.py matrix; cli.py --fit-matrix; Test: tests/test_begutachten.py | Höchstens 40 Vergleiche auf einmal. Kommandozeile | – |
| Ordner prüfen: beschädigt, verändert, verschwunden, doppelt (Archive Inspector) | Implementiert | archive.py inspect; cli.py --archive; Test: tests/test_begutachten.py | Mit Prüfsummen und Vergleich zum letzten Mal. Liest jede Datei ganz. Kommandozeile | – |
| Hält der Dateiname, was er verspricht? (Name Validator) | Implementiert | archive.py contradictions; Test: tests/test_begutachten.py | Auflösung, Codec, HDR, 5.1, Anzahl der Sprachen | – |
| Verlauf, Profile und Befunde sichern und zurückspielen | Implementiert | archive.py backup, restore; Test: tests/test_begutachten.py | Ohne Schlüssel der Medienserver. Kommandozeile | – |
| Austausch ohne Filme: Zeiten, Versatz, Befunde (Exchange, Sidecar) | Implementiert | manifest.py, handoff.py | Manifest und Weitergabe-Paket | – |
| Versatz über die ganze Laufzeit festhalten (Drift Profile) | Implementiert | project.py save_project, manifest.py pieces | Versatz je Stück in Projekt und Manifest | – |
| Datenbank aller Fassungen, Beziehungen, Vorschläge daraus (Release Library, Version Graph) | Implementiert | stock.py versions, pairs; advice.py | – | – |
| Werkzeuge zum Verpacken und Verbreiten von Releases | Nicht implementiert | – | Bewusst nicht: DubSplice ist für die eigene Sammlung gedacht | nein |

## Teil J: Werkzeuge für Erfahrene

Neu aufgenommen am 25.12.2026. **Schon vorhanden** sind daraus: PAL-Tempo und Bildrate, wandernder Ton (Drift), Stille und Aussetzer, fehlende Höhen durch frühere Umwandlung, unterschiedlicher Vor- und Abspann, regionale Schnitte, Länge und Lücken der Dialoge, Übergangsnoten, Kanäle bei 5.1, wiederverwendete Tonstücke, Größe der gespeicherten Messungen, Fehlerbericht als ZIP.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| DVD-Abbilder (ISO) direkt lesen | Implementiert | dvd.py iso_files, files; Test: tests/test_kleinteile.py | Ohne Einhängen, auf allen Systemen. An einer echten DVD Byte für Byte verglichen. Kopiergeschützte nicht | – |
| Doppelte Filme unter verschiedenen Namen (Duplicate Edition) | Implementiert | archive.py duplicates; cli.py --same-films; Test: tests/test_begutachten.py | Länge und Jahr grenzen ein, der Ton entscheidet | – |
| Welchen Filmen fehlt eine Sprache? (Missing Track Finder) | Implementiert | archive.py inspect; cli.py --archive ORDNER de,en; Test: tests/test_begutachten.py | – | – |
| Bestand durchsuchen, ohne die Filme zu lesen (Offline Catalog) | Implementiert | archive.py catalog; cli.py --catalog; Test: tests/test_begutachten.py | Auch ohne das Laufwerk, wenn die Liste da ist | – |
| Widersprüche zwischen Name und Inhalt (Metadata Conflict) | Implementiert | archive.py contradictions, trackrules.py; Test: tests/test_begutachten.py | – | – |
| Zeit je Rechenschritt (Pipeline Profiler) | Implementiert | jobs.py Tracker.spent, manifest.py | Im Protokoll und im Manifest | – |
| Kommt zweimal dasselbe heraus? (Determinism Test) | Implementiert | tests/test_begutachten.py test_zweimal_dasselbe | Gilt für denselben Rechner | – |
| Mit beschädigten Dateien prüfen (Fuzzer) | Implementiert | tests/test_begutachten.py test_beschaedigte_dateien | Fünf Arten von Schäden, keine laufende Suche nach neuen | – |
| Was kann das installierte ffmpeg? (Compatibility Matrix) | Implementiert | archive.py tools; cli.py --check-tools; Test: tests/test_begutachten.py | – | – |
| Zustand der ganzen Sammlung (Collection Health) | Implementiert | doctor.py many; archive.py inspect | Klang und Lage mit --doctor-folder, Dateien mit --archive | – |
| Folgen erkennen, auch bei falschem Namen (Episode Identity) | Implementiert | library.py pair | Am Ton, sobald eine zweite Fassung derselben Staffel da ist | – |
| Alle Dialoge durchsuchbar (Dialogue Segment Browser) | Implementiert | transcript.py report, search | Mitschrift mit Zeiten | – |
| Umzug auf einen anderen Rechner (Migration) | Implementiert | archive.py backup, restore; Test: tests/test_begutachten.py | Projekte liegen ohnehin neben den Filmen. Ihre Quellen müssen am selben Ort sein | – |
| Datenbank für Szenen, Fassungen, Hintergrundgeräusche, Quellen | Implementiert | stock.py | Fassungen und Quellen. Szenen und Hintergrundgeräusche einzeln zu speichern brächte nichts | – |
| Klingt dieselbe Stimme innerhalb einer Szene anders? (Voice Consistency) | Nicht implementiert | scenes.py timbre_changes | Bewusst nicht je Stimme: Dafür bräuchte es ein Stimmenmodell. Klangwechsel der Spur werden gemeldet | nein |
| Aufträge nach freier CPU, GPU und Speicher verteilen (Scheduler) | Nicht implementiert | ff.py set_gentle | Bewusst nicht: Ein Auftrag nutzt den Rechner schon aus. Rücksicht auf andere Programme gibt es | nein |

## Teil K: Beheben statt nur finden

Neu aufgenommen am 25.12.2026.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Fertigen Film reparieren (Dub Doctor → Beheben) | Implementiert | repair.py; webapp.py repair; cli.py --repair; Test: tests/test_begutachten.py | Ein Knopf im Browser. Richtet am Originalton derselben Datei neu aus, das Original bleibt | – |
| Hör-Rundgang durch alle offenen Stellen | Implementiert | web/app.js tour | Je 6 Sekunden mit Bild, Tasten G, S, W. Nur im Browser | – |
| Sammlung im Browser | Implementiert | web/index.html, webapp.py collection_start; Test: tests/test_begutachten.py | Bestand, Suche, Dub Doctor für Ordner, Doppelte, Zuordnung, Satz finden | – |
| Untertitel mit anderem Schnitt abschnittsweise ausrichten | Implementiert | subsync.py pieces, align_cut; Test: tests/test_untertitel.py | Findet Sprünge am Sprechrhythmus. Nur an nachgebildeten Untertiteln geprüft | – |
| Wissen aus früheren Folgen einer Staffel nutzen | Implementiert | store.py season_ratio, align.py _analyze; Test: tests/test_begutachten.py | Das Tempo, mit Gegenprobe am Ton. Versatz und Vorspann bestimmt jede Folge selbst, das kostet kaum Zeit | – |

## Teil L: Alte Aufnahmen und Alltag

Neu aufgenommen am 25.12.2026.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Tonhöhe bei PAL automatisch prüfen | Implementiert | pitch.py compare; pipeline.py _pitch; doctor.py; Test: tests/test_quellen.py | An gemeinsamer Musik. An acht echten Filmen auf 0,1 % genau. Fragt nach, bevor es die Einstellung ändert | – |
| Mehrteilige Quellen verbinden (CD1/CD2, Band 1/2) | Implementiert | parts.py; cli.py --join; Test: tests/test_quellen.py | Ohne Neukodieren, nur bei gleichem Format. Überlappung oder Lücke gleicht die Analyse aus | – |
| Schiefen Tonkopf ausgleichen (Azimut) | Implementiert | azimuth.py; quality.py; Test: tests/test_quellen.py | Nur, wenn beide Kanäle dieselbe Aufnahme sind. Keine der 17 geprüften Aufnahmen hatte das Problem | – |
| Gleichlaufschwankungen melden (Leiern) | Implementiert | pitch.py compare; Test: tests/test_quellen.py | Nur messen und melden, keine Korrektur | – |
| Blu-ray-Ordner (BDMV) lesen | Implementiert | bluray.py; Test: tests/test_quellen.py | Nur ungeschützte. An einer echten Scheibe mit 25 GB geprüft: Ton und Bild gleich wie auf der Scheibe | – |
| Untertitel aus der Synchronspur mitschreiben | Implementiert | pipeline.py (dub_subs), transcript.py write; Test: tests/test_quellen.py | Mit Hörfehlern, die Spur heißt „(automatisch)“ | – |
| Weitere Tonspuren auch im Browser mitnehmen | Implementiert | web/app.js, webapp.py make_job; Test: tests/test_quellen.py | – | – |
| Lautstärke-Angabe in AC3 beachten (Dialnorm) | Implementiert | output.py dialnorm; doctor.py; Test: tests/test_quellen.py | Die neue Spur bekommt die Angabe der Referenz. Unverändert übernommener Ton behält seine | – |
| Rechner wach halten | Implementiert | ff.py awake; Test: tests/test_quellen.py | Auf dem Mac geprüft | – |
| Zeitfenster für die Warteschlange | Implementiert | webapp.py in_hours, set_hours; Test: tests/test_quellen.py | Im Browser. Ein laufender Auftrag wird zu Ende gerechnet | – |
| Deutsche Texttafeln finden | Implementiert | texts.py; cutreport.py; Test: tests/test_quellen.py | Mit beiden Standbildern im Schnittbericht. Liest den Text nicht, einzelne Fehlalarme sind möglich | – |
| Eingebrannte Untertitel erkennen | Implementiert | texts.py find; Test: tests/test_quellen.py | Als Hinweis im selben Bericht. Noch an keinem echten Film mit solchen Untertiteln geprüft | – |
| Schnittbericht mit Bildern | Implementiert | cutreport.py; cli.py --cut-report; Test: tests/test_quellen.py | Aus der Projektdatei, in wenigen Sekunden | – |
| Einfache Ansicht | Implementiert | web/index.html, web/app.js drawView | Zwei Dateien, ein Knopf. Nur im Browser, dort die Vorgabe | – |

## Teil M: Als Nächstes

Neu aufgenommen am 25.12.2026. Lücken, die beim Bauen aufgefallen sind, und Wünsche aus Erfahrungsberichten zum Original.

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Jeden fertigen Film automatisch mit dem Dub Doctor prüfen und die Note zeigen | Implementiert | pipeline.py _grade; Test: tests/test_auftrag.py Note | Etwa eine Minute je Film, abschaltbar (`--no-grade`). Unter 70 Punkten steht das auch bei den Befunden | – |
| Satzliste zum Nachbessern: Original und Synchronfassung nebeneinander, Sätze per Klick verschieben | Implementiert | anchor.py sentences, spoken; webapp.py sentences; web/app.js sentences; Test: tests/test_kleinteile.py Satzliste | In der Kontrolle vor dem Schreiben: jeder Satz mit Zustand, auf Wunsch mit Text beider Fassungen, verschieben per Knopf. Für fertige Filme über „Projekt laden“ | – |
| Bei schwierigen Filmen mehrere Verfahren rechnen und das beste nehmen | Implementiert | takes.py rebuild; warp.py; pipeline.py _one_piece | Satz für Satz tritt gegen die übliche Zuordnung an und gewinnt nur, wenn deutlich mehr Sätze richtig liegen, bisher bei englischer Referenz. Alle Verfahren immer zu rechnen würde jeden Film verlangsamen und ist bewusst nicht gebaut | – |
| Werbung mitten im Referenzfilm herausschneiden | Implementiert | longcut.py ads, shorten; cli.py --cut-ads; Test: tests/test_langfassung.py test_werbung_im_bild | Nennt nur Verdachtsstellen und schneidet erst nach Bestätigung, in eine neue Datei. Erkannt an schnellen Schnitten und Schwarzbild. An echter Fernsehwerbung noch nicht erprobt | – |
| Alle Kerne besser auslasten | Implementiert | ff.py prepare, analysis.py _spread, control.py _locate, track.py _sums, doctor.py _judge | Ein ganzer 88-Minuten-Film in 234 statt 266 s, der Dub Doctor in 48 statt 70 s, bei gleicher Schnittliste und gleichen Befunden. SciPy statt NumPy brachte nichts, siehe decision.md 68 | – |
| Bild-Untertitel von DVD und Blu-ray in Text umwandeln (OCR) | Implementiert | ocr.py; cli.py --read-subs; Browser: Prüfen, Untertitel; Test: tests/test_untertitel.py BildUntertitel | Liest Film, .idx und .sup. An zwei DVDs in Englisch, Spanisch, Portugiesisch und Tschechisch erprobt, fast fehlerfrei, 60 Untertitel in 2,4 s. Blu-ray bisher nur mit einer künstlichen Datei geprüft. Unter Windows und Linux nur mit installiertem tesseract | – |
| Leiernden Ton ausgleichen | Implementiert | flutter.py; --steady; Test: tests/test_rest.py Leiern | Misst den winzigen Versatz zum Original zwanzigmal je Sekunde. An einem echten Film sank er von 0,57 auf 0,16 ms. Wo nur gesprochen wird, bleibt der Ton unverändert | – |
| Browser und Kommandozeile können alles, was das frühere Fenster konnte; danach tkinter löschen | Implementiert | launcher.py main, webapp.py, titles.py, edits.py, cli.py; Test: tests/test_kleinteile.py Gleichstand | Das Fenster ist seit 25.12.2026 gelöscht, rund 7000 Zeilen. Im letzten Stand mit Fenster (bb9b73b) lässt es sich nachsehen | – |
| Betriebsart „Keine Schnitte“: nur Tempo und Beginn angleichen | Implementiert | edits.py line, straight; pipeline.py _one_piece; Test: tests/test_sync.py test_keine_schnitte | Dreimal so schnell. Meldet, wenn die Fassungen doch verschieden geschnitten sind. Bei schwankenden Bändern ungenauer als die normale Zuordnung (78 statt 92 Punkte im Dub Doctor) | – |
| Alle kurzen Einfügungen auf einmal zurücknehmen (zum Beispiel unter 3 Sekunden) | Implementiert | edits.py small_refs_to_de, webapp.py edit; Test: tests/test_sync.py test_kurze_einfuegungen_weglassen | In der Kontrolle per Knopf, vorab als Einstellung, `--min-insert`. Gefüllte Aussetzer bleiben gefüllt | – |
| Stark schwankendes Tempo ausgleichen (Aufnahme läuft mal mit 25, mal mit 27 Bildern) | Implementiert | warp.py; cli.py --straighten; Browser „Schwankt das Tempo?“; Test: tests/test_tempo.py | Eigener Schritt vor dem Anpassen, von 90 bis 112 %. Im Test mit künstlichem Film auf etwa eine Zehntelsekunde genau, danach übernimmt der normale Feinabgleich. Noch an keiner echten Aufnahme erprobt. Braucht gemeinsame Musik und Geräusche. Sehr kurze Schnitte zählt es als Tempo | – |
| Ungeschnittene Fassung zusammensetzen: gutes Bild der geschnittenen Fassung, fehlende Szenen samt Bild und Ton aus der anderen | Implementiert | longcut.py; cli.py --long-cut; webapp.py long_start; Test: tests/test_langfassung.py | Auf Wunsch auch nur die zusätzlichen Szenen als eigene Datei (`--scenes-only`). Schneidet auf das Bild genau, gleicht Ausschnitt, Bildrate und Farben an. Die eingesetzten Szenen sind auf jeder Tonspur in der Sprache der anderen Fassung | – |
| Bild auf die Länge der Synchronfassung kürzen: Film ohne Einfügungen in der anderen Sprache | Implementiert | longcut.py shorten; cli.py --short-cut; Test: tests/test_langfassung.py test_kurze_fassung | Schneidet am nächsten Kamerawechsel und schreibt eine eigene Datei | – |
| Langfassung, Kurzfassung und Werbung schneiden, ohne den ganzen Film neu zu kodieren | Implementiert | smartcut.py write; longcut.py _render; --full; Test: tests/test_langfassung.py test_bild_bleibt_unveraendert | Bei H.264 mit 8 Bit und H.265 mit 8 oder 10 Bit, progressiv und mit fester Bildrate. Sonst, und bei der Datei nur mit den Szenen, wird wie früher alles neu kodiert. Auf Fernsehern und Playern im Wohnzimmer nicht geprüft | – |
| Lang- und Kurzfassung behalten 10 Bit und HDR10, Szenen mit anderem Kontrastumfang werden umgerechnet | Implementiert | depth.py; longcut.py _video, pairs; Test: tests/test_langfassung.py test_hdr_bleibt_hdr | An umgerechnetem Material geprüft. Dolby Vision fällt weg | – |
| Fertige Tonspur behalten, wenn das Zusammenfügen mit dem Bild scheitert | Implementiert | pipeline.py _join; Test: tests/test_spuren.py test_zusammenfuegen_scheitert | Erst zweiter Versuch mit neu verpacktem Bild, sonst liegt die Tonspur im Zielordner | – |
| Je Stück zeigen, was geschah: verschoben um, Lautstärke, von Hand geändert | Implementiert | web/app.js pieceText | Unter der Zeitleiste für das Stück an der gewählten Stelle | – |
| Pegelsprung mitten in einer Szene: besseren Schnittpunkt in der Nähe vorschlagen | Implementiert | checks.py level_move; Test: tests/test_diagnose.py Lautstaerke | Verlegt den Wechsel von selbst um höchstens 2,5 s in das Original hinein, nie mitten in einen Satz. Zwischen zwei Stücken der Synchronfassung geht das nicht | – |
| Fertige App zum Herunterladen | Implementiert | .github/workflows/app.yml, exe.yml; tools/windows_paket.py, probe_app.py; DubSplice_App_bauen.command; Releases | Als Vorabversion für Windows (x64, ARM64), Apple-Prozessoren und Intel. Unter Windows mit beigelegtem, signiertem Python | – |
| Filmbestand über mehrere Ordner und Festplatten merken (SQLite): Pfade, Länge, Spuren, Sprachen, Fingerabdruck des Tons | Implementiert | stock.py read, search; cli.py --stock-read, --stock-list; webapp.py stock_start; Test: tests/test_bestand.py | Nur Neues wird gelesen, Umbenanntes wiedererkannt, abgezogene Platten bleiben durchsuchbar. Auch DVD- und Blu-ray-Ordner, keine ISO-Dateien. Etwa drei Sekunden und 0,4 MB je Film | – |
| Daraus Paare vorschlagen: „Diese Datei (bestes Bild, Englisch) und diese (Deutsch) ergeben Film XY mit beiden Tonspuren“ | Implementiert | stock.py pairs, compare; cli.py --stock-pairs; Test: tests/test_bestand.py | An 36 echten Dateien alle 10 Paare gefunden, keines falsch (echte ab 10 Treffer, fremde höchstens 1). Fassungen ohne gemeinsamen Ton nur mit der langsamen Suche am Bild und nur bei gleichem Jahr im Namen. Titel noch nicht aus der Filmdatenbank | – |
| Titel im Filmbestand über die frei ladbaren IMDb-Listen zuordnen (Originaltitel, Titel je Land, Jahr, Laufzeit), ohne Internet | Implementiert | imdb.py; cli.py --imdb-load; Test: tests/test_bestand.py test_titel_aus_den_imdb_listen | Die Listen lädt jeder selbst, sie sind nur für private Nutzung frei. Mit den echten Listen noch nicht erprobt. Für die OFDb ist weder eine Schnittstelle noch ein Download bekannt | – |
| Synchronität jedes fertigen Films unabhängig nachmessen und Abweichungen von selbst berichtigen | Implementiert | cutlist.py _last_look; doctor.py _over_minutes; pipeline.py _grade; refine.py _pool_sound; Test: tests/test_sync.py TonUeberMinuten, tests/test_doctor.py UeberMinuten | Gemessen und berichtigt wird vor dem Schreiben, am fertigen Film noch einmal gemessen und gemeldet | – |
| Szenen ohne Synchronton automatisch untertiteln | Implementiert | gapsubs.py; cli.py --gap-subs; Test: tests/test_langfassung.py test_untertitel_fuer_stellen_im_original | Für fertige Filme als eigene Datei daneben, beim Rechnen wie bisher als Forced-Spur. Nutzt vorhandene Untertitel, sonst eine Mitschrift. Übersetzt offline (einmaliger Download) oder mit DeepL | – |
| Nachtlauf: alle vorgeschlagenen Paare rechnen, morgens eine Übersicht mit Noten | Implementiert | stock.py night; cli.py --stock-run; web/app.js sk-queue; Test: tests/test_bestand.py test_neues_und_nachtlauf | Nur sichere Paare, hört bei knappem Speicherplatz auf. Im Browser über „Alle sicheren einreihen“ mit Rechenzeit, dort ohne DVD-Ordner | – |
| Fertige Filme von selbst in den Filmbestand aufnehmen und melden, wenn ein passender Ton oder ein besseres Bild auftaucht | Implementiert | stock.py add, news; cli.py --stock-news; Test: tests/test_bestand.py test_neues_und_nachtlauf | Fertige Filme kommen sofort hinein. Neues meldet ein Knopf, nicht von selbst beim Start, denn externe Platten würden sonst ungefragt anlaufen | – |
| Defekte Bildstellen der Referenz aus der anderen Fassung ersetzen | Implementiert | longcut.py broken, mend; cli.py --mend-picture; Test: tests/test_langfassung.py test_gestoertes_bild_ersetzen | Findet Standbild, durchlaufendes Bild und Klötzchen von selbst, wenn die andere Fassung dort heil ist, oder nimmt angegebene Zeiten. Der Originalton bleibt dort defekt | – |
| Tonformat passend zum Abspielgerät wählen | Implementiert | output.py DEVICES; cli.py --device; Test: tests/test_kleinteile.py Tonformat | Fernseher, Computer oder Handy. Ton aus Formaten, die DubSplice nicht schreibt (MP2), wird von selbst Dolby Digital statt FLAC | – |
| Zwischen Referenz, anderer Fassung und fertigem Film an derselben Stelle umschalten | Implementiert | webapp.py _other_clip; web/app.js clipBox | Bei fertigen Filmen: zehn Sekunden aus dem Film, mit Originalton oder aus der anderen Fassung mit ihrem eigenen Bild | – |
| Im Filmbestand vor defekten Dateien warnen und zeigen, wo eine bessere Fassung liegt | Implementiert | stock.py sound_print, versions; Test: tests/test_bestand.py test_fassungen_vergleichen | Erkennt abgeschnittene Dateien und viele Lesefehler im Ton, keine Bildfehler | – |
| Deutsches 5.1 aus englischem 5.1 und deutschem Stereo erzeugen: Musik und Geräusche aus dem Original, Stimmen aus der Synchronfassung | Implementiert | surround.py; cli.py --surround; Test: tests/test_raumklang.py | Ohne KI: Was in den äußeren Kanälen des Originals steckt, wird aus der Stereo-Spur herausgerechnet, der Rest kommt in den Center. Im Versuch mit echter Musik 10 bis 15 dB weniger Musik in der Mitte, die Stimme bleibt zu 98 % erhalten. Setzt voraus, dass beide Mischungen dieselbe Musik nutzen. An einer Serienfolge noch nicht erprobt | – |
| Prognose vor dem Rechnen: Wie viel wird Deutsch, wie viele Wechsel, lohnt es sich? | Implementiert | align.py anchors, forecast; Test: tests/test_sync.py Prognose | Teil des Schnelltests, dauert etwa zehn Sekunden mehr. An sechs fertigen Filmen geprüft: Sekunden im Original auf etwa eine Minute genau, die Zahl der Schnitte ist bei vielen kurzen Änderungen zu niedrig. Ohne gemeinsamen Ton keine Prognose | – |
| Fassungsvergleich im Filmbestand: Welche Datei ist die längste, die schärfste, die mit dem besten Ton? | Implementiert | stock.py versions; cli.py --stock-versions; Test: tests/test_bestand.py test_fassungen_vergleichen | Längste Fassung, bestes Bild, bester Ton, doppelte Dateien. Das Bild wird nach Größe und Datenrate beurteilt, nicht nach wirklicher Schärfe | – |
| Serienfolgen in den Filmbestand aufnehmen | Implementiert | stock.py find, _lengths; Test: tests/test_bestand.py test_folgen_einer_serie | Verglichen wird nur dieselbe Folge. Anders gezählte Staffeln finden sich deshalb nicht | – |
| Eingesetztes Bild alter Bänder entrauschen und nachschärfen | Implementiert | longcut.py _video | Mild und fest eingestellt, für Quellen bis 576 Zeilen | – |
| Kapitel an Szenenwechseln setzen, wenn die Quelle keine hat | Implementiert | video.py chapters; Test: tests/test_bild.py test_kapitel_an_szenenwechseln | Etwa alle acht Minuten, wo ein anderer Schauplatz beginnt, am liebsten nach Schwarzbild oder Stille | – |
| Dumpfen Ton anhand der Originalspur klarer machen | Implementiert | match.py clearer; cli.py --clearer; Test: tests/test_klang.py test_dumpfe_fassung_aufhellen | Hebt nur an, höchstens 9 dB zwischen 1,2 und 12 kHz. Was die Aufnahme oben gar nicht enthält, kommt nicht zurück | – |
| Aus Handkorrekturen lernen und ähnliche Stellen beim nächsten Film besser setzen | Implementiert | store.py learn_answers, habit; Test: tests/test_rest.py Gewohnheit | Wird eine Art von Stelle mindestens fünfmal und zu 80 % gleich beantwortet, ist das beim nächsten Film voreingestellt und steht dabei. Schnittpunkte lernt es nicht | – |
| Lieder, die in beiden Fassungen gleich gesungen werden, in der Kontrolle kennzeichnen statt danach zu fragen | Implementiert | control.py shared, same_voices; cutlist.py; Test: tests/test_nacharbeit.py Lieder | Die Kontrolle nennt die Stellen und fragt dort nicht | – |
| Bild-Untertitel beim Anpassen gleich als Textspur in den Film übernehmen | Implementiert | pipeline.py; ocr.py cues; --subs-to-text; Test: tests/test_untertitel.py test_im_auftrag | Die Bildspur bleibt, der Text kommt dazu | – |
| Schwankendes Tempo schon beim Schnelltest melden | Implementiert | align.py check_pair; warp.py glance; Test: tests/test_tempo.py | Kurzer Blick an 30 Stellen, etwa 1 s bei einem 90-Minuten-Film | – |
| Dub Doctor erkennt Lieder auch ohne Projektdatei | Implementiert | doctor.py _in_source; --doctor --source; Test: tests/test_nacharbeit.py | Mit der Quelle der Synchronfassung. Sonst hilft auch der Verlauf | – |
| Antworten aus der Kontrolle im Projekt speichern und beim erneuten Schreiben wieder zeigen | Implementiert | project.py answers; webapp.py _answers; Test: tests/test_nacharbeit.py | – | – |
| Aus dem Prüfbericht zur Stelle springen und dort den Originalton nehmen, ohne neu zu analysieren | Implementiert | refill.py; Browser: Dub Doctor; --fill; Test: tests/test_nacharbeit.py test_ganzer_weg | Braucht Projektdatei und beide Quellen | – |
| Vorschau nur aus den geänderten Stellen, am Stück | Implementiert | web/app.js playAll | Nach der letzten Antwort in der Kontrolle | – |
| Vor- und Abspannlied einmal je Staffel erkennen und für alle Folgen übernehmen | Implementiert | store.py season_choices; pipeline.py; Test: tests/test_nacharbeit.py | Übernimmt die eigene Antwort zu Filmanfang und -ende aus der letzten Folge | – |
| Zwei Fassungen desselben fertigen Films im Dub Doctor nebeneinander | Implementiert | web/app.js drawDoctor; --doctor --against | Noten nebeneinander, beide Male voll geprüft | – |
| „Lied“-Knopf: eine ganze Liedstelle auf einmal bestätigen | Implementiert | control.py shared | Nicht nötig: Lieder werden erkannt, dort wird gar nicht mehr gefragt | – |
| Gesprochenen Text im fertigen Film suchen und zur Stelle springen | Implementiert | transcript.py; webapp.py _peek; Test: tests/test_letzte.py | Unter „Sammlung“, jeder Treffer lässt sich ansehen | – |
| Vor dem Start warnen, wenn der Platz auf dem Ziel nicht reicht | Implementiert | pipeline.py; stock.py night | – | – |
| Eingesetzten Originalsatz in der Lautstärke an die Umgebung angleichen | Implementiert | edits.py; webapp.py edit levels | Als Knopf in der Kontrolle | – |
| Falsch erkannte Buchstaben umgewandelter Untertitel neben dem Bild korrigieren | Implementiert | webapp.py ocr_list, ocr_fix; web/app.js fixBox; Test: tests/test_letzte.py | Das Unsicherste zuerst | – |
| Gemessenes Tempo beim Begradigen als Kurve zeigen | Implementiert | warp.py; web/app.js tempoCurve | – | – |
| Anzeigen, bei welchen fertigen Filmen sich Neurechnen lohnt | Implementiert | advice.py again; --stock-advice again; Test: tests/test_bestand.py Auswerten | Unter 80 Punkten und älter als die jetzige Zuordnung | – |
| Stellen in der Kontrolle nach Wichtigkeit sortieren | Implementiert | web/app.js upcoming; webapp.py _review_view; Test: tests/test_nacharbeit.py Kontrolle | Schalter „Wichtiges zuerst“ | – |
| Tastenkürzel in der Kontrolle | Implementiert | web/app.js hearing | Leertaste, 1 bis 3, Pfeile, S | – |
| Warnen, wenn eine Quelle schlechter klingt als eine andere Fassung im Filmbestand | Implementiert | advice.py better; Test: tests/test_bestand.py Auswerten | Vor dem Start, wenn im Bestand eine deutlich bessere Fassung liegt (ab 8 Punkten) | – |
| Zusammenfassung nach jedem Nachtlauf | Implementiert | stock.py night | Als HTML-Seite im Zielordner | – |
| Eigene Notizen zu einem Film | Implementiert | issues.py memo; --note; Test: tests/test_verlauf.py Regal | – | – |
| In der Kontrolle zwischen Original und Synchronfassung umschalten | Implementiert | webapp.py sound; Test: tests/test_nacharbeit.py Kontrolle | – | – |
| Fertige Datei gleich in den Filmordner einsortieren | Implementiert | pipeline.py film_folder | Ordner „Titel (Jahr)“ im Zielordner | – |
| Serien: übrige Folgen mit denselben Einstellungen rechnen | Implementiert | library.py pair; webapp.py pairs_add | Ganze Ordner auf einmal | – |
| Probelauf mit zwei Einstellungen zum Vergleichen | Implementiert | web/app.js begin | Dieselbe Stelle, einmal wie eingestellt und einmal mit einem Profil | – |
| Übersicht je Serie: fehlende und schwache Folgen | Implementiert | advice.py series; --stock-advice series; Test: tests/test_bestand.py Auswerten | Folgen werden am Namen erkannt | – |
| Erinnern, wenn zu einem Film mit Lücken eine zweite Fassung auftaucht | Implementiert | advice.py second; --stock-advice second; Test: tests/test_bestand.py Auswerten | Auf Abruf unter „Auswerten“ | – |
| Lautstärke über alle Folgen einer Staffel angleichen | Implementiert | loudness.py; --boost lufs-23 | Gleiche Lautheit für jede Folge, im Profil gespeichert. Ausreißer nennt --doctor-folder | – |
| Zu jeder Stelle sagen, wie sicher sich DubSplice ist | Implementiert | webapp.py _review_view; Test: tests/test_nacharbeit.py Kontrolle | In Worten, mit Grund | – |
| Verschobene Filme im Verlauf wiederfinden | Implementiert | shelf.py relocate; --find-moved; Test: tests/test_verlauf.py Regal | Gleicher Name und gleiche Größe, bei älteren Einträgen gleiche Länge | – |
| Vorschaubild beim Überfahren der Zeitleiste | Implementiert | web/app.js cutLane | Nur mit der Maus | – |
| Zwei deutsche Tonquellen je Szene vergleichen, die bessere nehmen | Implementiert | versions.py; jobs.py de2_better | – | – |
| Hinweisen, wenn eine Quelldatei seit dem letzten Rechnen verändert wurde | Implementiert | shelf.py changed; Test: tests/test_verlauf.py Regal | Im Verlauf und vor dem Start | – |
| Nach dem Schreiben die kritischsten Stellen am Stück anhören | Implementiert | web/app.js tour | Der Dub Doctor prüft jeden fertigen Film und spielt die offenen Stellen im Rundgang nacheinander | – |
| Warteschlange per Ziehen umsortieren | Implementiert | webapp.py shift; web/app.js movable; Test: tests/test_verlauf.py Schlange | Die Knöpfe bleiben | – |
| Kapitelnamen in der Kontrolle vergeben | Implementiert | webapp.py _chapters; pipeline.py; Test: tests/test_letzte.py | – | – |
| Offene Kontrolle beiseitelegen, während der nächste Film rechnet | Implementiert | webapp.py aside; Test: tests/test_letzte.py | Der Stand liegt im Projekt, Fortsetzen öffnet die Kontrolle wieder | – |
| Liste der eigenen Änderungen, jede einzeln zurücknehmbar | Implementiert | webapp.py _mine, drop_edit; Test: tests/test_nacharbeit.py Kontrolle | – | – |
| Hörprobe mit Original links und Synchronfassung rechts | Implementiert | webapp.py _side_by_side; Test: tests/test_nacharbeit.py Kontrolle | – | – |
| Übersetzte Schilder im Bild als Forced-Untertitel vorschlagen | Implementiert | signs.py; --sign-subs; Test: tests/test_letzte.py | Liest den deutschen Text aus dem Bild der Synchronfassung ab, ohne Übersetzung. An einem künstlichen Film geprüft | – |
| Fertigen Film mit neuer Referenz und denselben Entscheidungen aufbauen | Implementiert | refill.py with_ref, carry; --new-ref; Test: tests/test_letzte.py | Rechnet neu und übernimmt die Stellen, an denen von Hand der Originalton gewählt wurde. Verschobene Schnitte wandern nicht mit | – |
| Geschätzte Fertig-Uhrzeit für die Warteschlange | Implementiert | webapp.py _ends; store.py pace; Test: tests/test_verlauf.py Schlange | Aus den letzten Aufträgen, nicht solange etwas auf eine Antwort wartet | – |
| Hörproben mit Untertiteln beider Sprachen | Implementiert | webapp.py lines; web/app.js hearing | Als Text unter den Knöpfen, nicht im Bild | – |
| Warnen, wenn die Referenz gekürzt ist und eine längere Fassung im Filmbestand liegt | Implementiert | advice.py better; Test: tests/test_bestand.py Auswerten | Vor dem Start | – |
| Einstellungen und Verlauf auf einen anderen Rechner übertragen | Implementiert | archive.py backup; cli.py --backup, --restore-backup | – | – |
| Gleichartige Stellen mit einer Antwort erledigen | Implementiert | web/app.js alike | – | – |
| Festhalten, mit welcher Programmfassung ein Film entstand | Implementiert | store.py add_history | Im Verlauf bei jedem neuen Film | – |
| Lesezeichen in der Kontrolle | Implementiert | web/app.js changesOf | In der Zeitleiste setzen | – |
| Dub Doctor für mehrere Filme, nach Note sortiert | Implementiert | doctor.py many; cli.py --doctor-folder; Browser: Sammlung | – | – |
| Abspielgeschwindigkeit beim Anhören | Implementiert | web/app.js hearing | 0,75- bis doppelt | – |
| Meldung aufs Handy, wenn ein Film fertig ist oder wartet | Implementiert | library.py ntfy; store.py tell_waiting; Test: tests/test_letzte.py | Über ntfy oder eine eigene Adresse, nur wenn eingerichtet. Gemeldet wird der Dateiname | – |
| Ton um einen Schnitt in Schleife | Implementiert | web/app.js hearing | – | – |
| Verlauf nach Titel, Note oder Datum filtern | Implementiert | web/app.js filterPast; --history | Suche auch in Quellen und Notizen | – |
| Fertige Filme aus der Liste entfernen, auch mehrere auf einmal | Implementiert | store.py drop_history; webapp.py forget; web/app.js setPicking; --forget; Test: tests/test_verlauf.py Regal | Wunsch aus dem Forum vom 28.12.2026. Protokoll des letzten Auftrags geht mit, alle Dateien bleiben | – |
| Zeigen, welche fertigen Filme eine Quelldatei noch brauchen | Implementiert | shelf.py needed_by; --needed-by; Test: tests/test_verlauf.py Regal | Im Browser über die Suche im Verlauf nach dem Namen der Quelle | – |
| Stelle bildweise früher oder später schieben | Implementiert | web/app.js fillAnchor | Beim Zuordnen von Hand | – |
| Vor ungewöhnlichen Einstellungen warnen | Implementiert | shelf.py odd; Test: tests/test_verlauf.py Regal | Eine Rückfrage vor dem Start, nur wenn etwas auffällt | – |
| Vorher-Nachher-Beispiel als kurzen Clip | Implementiert | webapp.py demo_start | Erst die Quelle, dann der fertige Film, je zehn Sekunden | – |
| Stelle als unsicher markieren und am Schluss noch einmal sehen | Implementiert | web/app.js upcoming | „Später“, kommt am Schluss noch einmal | – |
| Mehrere Sprachen in einem Durchgang anpassen | Implementiert | webapp.py _next_language; Test: tests/test_letzte.py | Nacheinander, jede Zwischenstufe bleibt als eigener Film liegen | – |
| Zusammenfassung in einfachen Worten oben im Bericht | Implementiert | diagnose.py; report.py | – | – |
| Wellenformen von Original und Synchronfassung übereinander | Implementiert | web/app.js timeline | In der Zeitleiste, beliebig vergrößert | – |
| Auftrag nach einer Höchstdauer anhalten | Implementiert | webapp.py _guard; Test: tests/test_verlauf.py Schlange | Unter „Programm“. Pausen und Rückfragen zählen nicht mit | – |
| Fertigen Film samt Bericht und Projekt verschieben | Implementiert | shelf.py move; --move-film; Test: tests/test_verlauf.py Regal | Überschreibt nichts, bei einem Fehler bleibt alles am alten Platz | – |
| Zwei mögliche Schnittpunkte gegeneinander hören | Implementiert | web/app.js trimmer; webapp.py sound | Vorschlag und eigene Lage | – |
| Tonfehler einer Quelle vor dem Rechnen zeigen | Implementiert | quality.py; webapp.py rate | Tonspuren bewerten | – |
| Zwischendateien mit Größe zum Aufräumen anbieten | Implementiert | cache.py; webapp.py cache_clear | – | – |
| Beide Bilder nebeneinander laufen lassen | Implementiert | webapp.py both; Test: tests/test_nacharbeit.py Kontrolle | Sechs Sekunden mit dem neuen Ton | – |
| An frühere Aufträge mit denselben Dateien erinnern | Implementiert | shelf.py earlier, odd; Test: tests/test_verlauf.py Regal | – | – |
| Bericht auf Englisch | Implementiert | english.py; --doctor --english; Test: tests/test_rest.py Englisch | Noten, Befunde und Zeiten des Dub Doctors, zum Kopieren. Ursachen und Ratschläge nur auf Deutsch | – |
| Untertitel der Referenz zur Stelle einblenden | Implementiert | webapp.py lines | Zusammen mit der Mitschrift | – |
| Zu leise oder zu laute Quelle schon bei der Auswahl kennzeichnen | Implementiert | webapp.py levels; web/app.js soundstrip | – | – |
| Ein Profil für mehrere wartende Aufträge | Implementiert | webapp.py use_profile; Test: tests/test_verlauf.py Schlange | – | – |
| Gesprochenen Text beider Fassungen je Stelle zeigen | Implementiert | webapp.py lines | Mit Spracherkennung, auf Knopfdruck | – |
| Filmbestand: Filme ohne deutsche Tonspur auflisten | Implementiert | advice.py missing; --stock-advice missing; Test: tests/test_bestand.py Auswerten | Für jede Sprache | – |
| Fertige Filme regelmäßig auf Dateischäden prüfen | Implementiert | advice.py spot_check; --spot-check; Test: tests/test_bestand.py Auswerten | Einmal am Tag drei Filme, abgeschaltet, bis man es einschaltet | – |
| Nach dem Anhören von selbst zur nächsten Stelle | Implementiert | web/app.js listen | Abschaltbar, antwortet nicht von selbst | – |
| Eigene Schwellen für die Noten des Dub Doctors | Implementiert | doctor.py limits; webapp.py _marks; Test: tests/test_letzte.py | Unter „Programm“ | – |
| Filme im Filmbestand als erledigt oder unerwünscht ausblenden | Implementiert | advice.py hide; --stock-hide; Test: tests/test_bestand.py Auswerten | – | – |
| Profile nebeneinander zeigen: Was ist wo hinterlegt? | Implementiert | web/app.js drawMatrix; cli.py --profiles | Mit dem heutigen Stand der Seite als Vergleich, anwenden mit einem Klick | – |
| ffmpeg per Knopf in DubSplice laden, statt es selbst zu installieren | Implementiert | getff.py; Browser: Hinweis oben auf der Seite; cli.py --get-ffmpeg; Test: tests/test_einstieg.py Laden | Feste Version mit Prüfsumme, landet nur im Ordner von DubSplice | hoch |
| Kurzer Einstieg mit einem künstlichen Beispielfilm beim ersten Start | Implementiert | selftest.py sample; web/app.js drawGuide; Test: tests/test_einstieg.py Beispiel | Eine Minute künstlicher Film, führt durch Start, Kontrolle und Ergebnis, danach löschbar | mittel |
| Ganze Oberfläche wahlweise auf Englisch | Implementiert | web/lang.js, web/en.json; tools/texte.py; Test: tests/test_einstieg.py Englisch | Knopf oben rechts, sonst nach der Sprache des Browsers. Tests verlangen für jeden Text und jede Meldung eine Übersetzung. Protokoll, HTML-Bericht und Kommandozeile bleiben deutsch | mittel |
| KI-Programme dürfen Bestand, Berichte und Befunde abfragen (MCP) | Implementiert | mcp.py; --mcp, --mcp --config; Test: tests/test_mcp.py | Nur lesend, nur bekannte Filme. Anpassen über MCP ist nicht dabei | mittel |
| KI schlägt Änderungen vor, bestätigt wird im Browser | Implementiert | tips.py; mcp.py propose_change; web/app.js tipBox; Test: tests/test_mcp.py test_stelle_und_vorschlag | Originalton an Stellen oder sechs Ton-Einstellungen. Der Film entsteht neu neben dem bisherigen | hoch |
| Der KI Einzelheiten zu einer Stelle geben: gesprochener Text, Standbilder, Messwerte | Implementiert | mcp.py place_details; Test: tests/test_mcp.py | Quelle, Lautstärke, Versatz, Mitschrift, auf Wunsch Standbilder beider Fassungen | hoch |
| Muster über alle fertigen Filme nennen, mit passender Einstellung | Implementiert | advice.py patterns; cli.py --stock-advice patterns; tests/test_aufraeumen.py | Ab drei Filmen und einem Viertel aller | mittel |
| Neue Version per Knopf einspielen | Implementiert | update.py; Browser: Einstellungen; tools/probe_update.py; Test: tests/test_neueversion.py | Feste Prüfsumme, bei Fehlern zurück zur bisherigen Fassung. Austausch auf dem Mac in 2 bis 4 Sekunden | hoch |
| Installation mit einem Befehl über Homebrew und winget | Implementiert | Casks/dubsplice.rb, bucket/dubsplice.json; Test: tests/test_pakete.py | Homebrew für den Mac, Scoop für Windows. Winget verlangt eine Aufnahme durch Microsoft | – |
| Rechtsklick auf eine Datei im Finder oder Explorer: Mit DubSplice prüfen | Implementiert | rightclick.py, --context-menu, --check; Test: tests/test_zugang.py | Finder: im Automator ausgeführt. Explorer: Eintrag wird auf dem Windows-Rechner von GitHub angelegt und entfernt, nicht von Hand angeklickt | – |
| Kontrolle am Handy oder Tablet im eigenen WLAN | Entfernt | – | Gearbeitet wird am PC. Ohne sie öffnet DubSplice keinen weiteren Zugang ins Netz | nein |
| HTML-Bericht auf Englisch | Implementiert | wording.py, --english-report | Bericht und Schnittbericht öffnen auf Englisch, wenn die Oberfläche englisch ist. Dieselben Texte wie im Browser | – |
| Bedienung nur mit Tastatur und Vorleseprogramm durchprüfen | Teilweise | web/app.js pressable | Im Browser alle Seiten durchgemessen: jedes Bedienelement hat einen Namen, Überschriften ohne Sprünge, Kontrast mindestens 4,5 zu 1, hell und dunkel. Nur mit der Maus ging noch die Plakatwahl und die Inhaltsangabe, behoben. Mit einem echten Vorleseprogramm nicht ausprobiert | mittel |
| Schwierige Filme als fester Prüfsatz, nachts nachgerechnet, mit Meldung bei Verschlechterung | Implementiert | proofset.py, golden.py redo; --proof-set; Browser: Einstellungen, Prüfsatz; Test: tests/test_begutachten.py Pruefsatz | Nur nach Änderungen am Zuordnen, nachts oder in der Rechenzeit. Meldung im Browser und aufs Handy | hoch |
| Fehlerbericht aus einer einzelnen Stelle, ohne Filmnamen und ohne Ton | Implementiert | sharing.py spot, --report-spot | Im Player unter „Genauer prüfen“. Schnittliste ringsum und nachgemessener Versatz, nur Zahlen | – |
| Zuordnung ohne Film weitergeben: nur die Zeiten, für andere mit denselben zwei Fassungen | Implementiert | sharing.py, --share-times, --use-times | Nur Zahlen. Vor dem Übernehmen wird an 24 Stellen nachgemessen, ein anderer Beginn wird ausgeglichen. An 14 eigenen Filmen auf 0 ms genau erkannt | – |
| Suchliste: welche Tonquelle fehlt noch, mit Titel, Jahr und Laufzeit | Implementiert | advice.py wishlist; cli.py --wishlist; tests/test_aufraeumen.py | Als Tabelle, mit umgerechneter PAL-Laufzeit | mittel |
| Quellen nennen, die kein fertiger Film mehr braucht, und in den Papierkorb legen | Implementiert | cleanup.py scan, drop, trash; cli.py --unneeded; tests/test_aufraeumen.py | Immer in den Papierkorb, nur Angekreuztes. Was bei einem fertigen Film liegt, bleibt | hoch |
| Audiokommentar einer anderen Ausgabe mit derselben Zuordnung übernehmen | Implementiert | jobs.py extra_tracks, --extra-tracks | Die andere Ausgabe als Tonquelle wählen, ihre Hauptspur ordnet zu, der Kommentar läuft unter „Weitere Spuren“ mit | – |
| Hilfesuche in der Oberfläche: Wie mache ich …? | Implementiert | web/app.js HELP, drawHelp, showSpot | Knopf „Hilfe“ oben rechts oder Taste ?. 63 Fragen in neun Themen, sucht auch auf Englisch und führt an die richtige Stelle | – |
| Untertitel für Hörgeschädigte aus der neuen Spur, mit Hinweisen wie [Musik] | Implementiert | subtools.py heard; Test: tests/test_letzteideen.py | Vermerkt Musik. Andere Geräusche erkennt DubSplice nicht sicher | – |
| DubSplice ohne Bildschirm auf Server oder NAS, als Docker-Paket | Implementiert | Dockerfile, docker-compose.yml, .github/workflows/docker.yml; webapp.py net_server (--listen, --name); Test: tests/test_zugang.py | Docker baut das Abbild selbst, ein fertiges ist nicht veröffentlicht | – |
| Eigener Player für den fertigen Film: Sprache per Taste wechseln, ohne dass das Bild springt, Fehler beim Schauen markieren und danach gesammelt nachbessern, mit Hinweisen zu den Tasten | Implementiert | web/app.js clipBox, flagRow; refill.py job; tests/test_nacharbeit.py | Tasten für Stelle, Pause, Original und Schleife. Beim Umschalten bleibt die Stelle. Korrekturen werden vorgemerkt und zusammen eingebaut | hoch |
| Nur rechnen, wenn der Rechner am Strom hängt, mit Hinweis und „Trotzdem weiterrechnen“ | Implementiert | power.py; webapp.py power_check; tests/test_letzte.py | Hält an und macht von selbst weiter | mittel |
| Was ist neu? Kurzer Kasten beim ersten Start nach einem Update, unter „Programm“ wieder aufrufbar | Implementiert | web/news.json; web/app.js; Test: tests/test_neueversion.py test_was_ist_neu | Nach einem Update einmal, danach unter Einstellungen | mittel |
| Auswählen, wofür eine Nachricht kommt: fertig, Fehler, Entscheidung nötig | Implementiert | store.py tell_rules; tests/test_letzte.py | Auch Fehler werden jetzt gemeldet, bisher blieb das Handy dann still | hoch |
| Ruhezeit für Nachrichten in der Nacht | Implementiert | store.py quiet_now, tell_held; tests/test_letzte.py | Was anfällt, kommt danach gesammelt | mittel |
| Punkt an „Einstellungen“, wenn eine neue Version da ist | Implementiert | webapp.py _update_due | Nur wer die wöchentliche Suche einschaltet | mittel |
| Tasten 1 bis 5 zum Wechseln der Bereiche | Implementiert | web/app.js | In der Kontrolle gehören die Ziffern den Antworten | niedrig |
| Umschalter für Hell, Dunkel oder wie das System | Implementiert | web/theme.js, web/app.js setTheme; Browser: Symbol oben rechts und unter Einstellungen | Merkt sich der Browser | mittel |
| Einstellungen je Thema auf Standard zurücksetzen | Implementiert | web/app.js drawUsual | – | mittel |
| Geänderte Einstellungen kennzeichnen | Implementiert | web/app.js drawView | – | niedrig |
| Leiern auch in reinen Dialogstellen glätten (VHS-Bänder), möglichst ohne Stimmen zu verfälschen | Teilweise | soundtools.py steady; Test: tests/test_letzteideen.py | Am Zeilenton alter Fernsehtechnik, wenn er mit auf dem Band ist. In zehn eigenen Filmen kam er immer erst beim Digitalisieren dazu, dann lässt DubSplice den Ton in Ruhe | mittel |
| Laute Studio- und Verleih-Logos bei der Lautstärke nicht mitzählen | Implementiert | assemble.py _without_ends; Test: tests/test_dynamik.py | Idee eines Nutzers. Betrifft „So laut wie möglich“: Die ersten und letzten 90 s bestimmen nicht mehr, wie laut der Film wird, und werden selbst begrenzt | mittel |
| Wiederholungen nach Werbeblöcken erkennen und überspringen, auch lange | Implementiert | cutlist.py, align.py (Zuordnung); Test: tests/test_fassungen.py | Künstlich geprüft mit 5 bis 90 s Wiederholung, eine echte Aufnahme fehlt noch. Reine Tondateien ohne Bild bekommen am Blockrand etwas Originalton | hoch |
| Tonhöhe bevorzugt in der Filmmitte vergleichen, Anfang und Ende sind oft vom Original geliehen | Implementiert | pitch.py compare; Test: tests/test_quellen.py | Erstes und letztes Zehntel zählen nur, wenn die Mitte zu wenig Musik hat. Vorschlag eines Nutzers | mittel |
| Nachfragen, bevor ein Film geschrieben wird, der zu großen Teilen im Original bleibt | Implementiert | pipeline.py, ab 20 % Originalton; Browser: Rückfrage | Nennt Minuten und Anteil und unterscheidet einen anderen Schnitt von einer falschen Datei | hoch |
| Unsichere Prognose als Spanne zeigen | Implementiert | align.py forecast_text; Test: tests/test_sync.py | Wenn weniger als 45 % des Films gemeinsame Geräusche haben | hoch |
| Fehlerbericht mit einem Klick neben der Fehlermeldung, ohne Filmnamen | Implementiert | bugreport.py film_names, web/app.js saveReport; Test: tests/test_diagnose.py | Knopf am fehlgeschlagenen Auftrag. Filmnamen werden durch Film 1, Film 2 ersetzt. Das Verschicken bleibt beim Nutzer | hoch |
| Technische Fehler verständlich melden und sagen, wie es weitergeht | Implementiert | diagnose.py ERRORS; Test: tests/test_diagnose.py | 16 Fehlerarten mit Ursache und Rat. Unbekannte Meldungen erscheinen weiter im Wortlaut | mittel |
| Doppelt gedrehte Filme auch ohne englischen Originalton Satz für Satz zuordnen | Implementiert | takes.py doubled, lines, rebuild; Test: tests/test_takes.py | Braucht englische Untertitel in der Referenz. Lippengenau wird es nicht, es sind andere Aufnahmen | mittel |
| Viele kurze Original-Einsätze gleichmäßig laut | Implementiert | cutlist.py _side, seg_gain, checks.py level_fix; Test: tests/test_takes.py | Bei vielen kurzen Stücken zählt die Umgebung bis 30 s, bei anderen Aufnahmen die Gesamtlautstärke statt Satz gegen Satz | hoch |
| Untertitel auch für spät dazugekommene Original-Einsätze | Implementiert | listening.py _fetch_insert_audio; Test: tests/test_takes.py | Fehlender Originalton wird nachgelesen, vorher blieben solche Stellen ohne Untertitel | hoch |
| Fester Versatz zwischen Ton und Bild auch bei schwach vergleichbarem Ton erkennen | Implementiert | refine.py _confirm_by_sound; Test: tests/test_sync.py | Eine Gegenprobe an falschen Stellen ersetzt die starre Grenze von 50 %. Stücke ohne eigene Messung folgen ihren Nachbarn | hoch |
| Kurze Original-Einsätze zusammenfassen oder weglassen, wenn dort nur Geräusche sind | Implementiert | losses.py bridge; Test: tests/test_takes.py | Bis 1 s, mit ruhigem Ton der eigenen Aufnahme. Bei Musik, einzelnen Geräuschen und ganzen Wörtern bleibt das Original. An zwei Filmen: 286 auf 161 und 79 auf 47 Einsätze | hoch |
| Quelle prüfen: Liegt ihr Ton neben ihrem eigenen Bild? Sagen, welche Fassung vermutlich falsch liegt | Implementiert | avsync.py; Test: tests/test_diagnose.py | Nennt den Unterschied und, wenn beide Quellen klar messbar sind, welche falsch liegt. Ausgerichtet wird immer nach dem Originalton der Referenz | hoch |
| In der Zeitleiste zeigen, was am Ton gemessen, vom Bild abgeleitet oder von Nachbarn übernommen ist | Implementiert | webapp.py _trust, web/app.js timeline; Test: tests/test_nacharbeit.py | Streifen in der Mitte und Knopf „Nächste ungemessene Stelle“. Bei Projekten von früher fehlt die Angabe „von Nachbarn übernommen“ | hoch |
| Von Hand gesetzte Stelle strahlt aus: Unsichere Nachbarstücke rücken mit | Implementiert | webapp.py _follow; Test: tests/test_nacharbeit.py | Häkchen in „Neu schreiben“ und in der Satzliste. Bis zur nächsten gemessenen Stelle, höchstens zwei Minuten weit | hoch |
| Nach einem Update nur die geänderten Schritte neu rechnen | Teilweise | moretools.py review; Test: tests/test_letzteideen.py | „Fertige Filme nachprüfen“ schreibt mit der vorhandenen Analyse neu, das dauert Minuten statt einer ganzen Rechnung | mittel |
| Nur die Tonspur im fertigen Film austauschen, statt die ganze Datei neu daneben zu schreiben | Implementiert | shelf.py take_over, --take-over | Matroska lässt sich nicht an Ort und Stelle ändern. Deshalb entsteht die neue Datei daneben, und nach dem Anhören ersetzt sie auf Knopfdruck die bisherige, die in den Papierkorb kommt | – |
| Was hat sich geändert? Zwei Durchläufe vergleichen, je Stelle alt und neu anhören | Implementiert | compare.py, Bereich Vergleichen, dubsplice --compare | War schon da: Stelle für Stelle mit Hörproben und Urteil | hoch |
| Knopf „Klingt falsch“ mit Auswahl: zu früh, zu spät, zu laut, Satz fehlt | Implementiert | web/app.js clipBox; refill.py job | Als vorgemerkte Korrektur im Player: Ton verschieben oder Originalton nehmen | mittel |
| Lange Stücke ohne sichere Messung, etwa der Abspann: viele schwache Messungen stimmen ab | Implementiert | refine.py _vote_long; Test: tests/test_sync.py | An einem Film um 346 ms berichtigt, an 320 absichtlich falschen Stellen kein Fehlalarm | mittel |
| Kürzel im Dateinamen erkennen, Film nachschlagen und sauber benennen | Implementiert | namesearch.py code_name, wikidata_search, titles.py best; Test: tests/test_namen.py | Nachgeschlagen wird nur, wenn eingeschaltet. Titel und Jahr oder Laufzeit müssen passen, sonst bleibt es beim Hinweis | hoch |
| Originaldatei auf Wunsch umbenennen, mit Rückgängig | Implementiert | tidyname.py; Test: tests/test_namen.py | Nur einzelne Dateien und nur nach Klick. Untertitel kommen mit, Projekte finden die Datei weiter | hoch |
| IMDb-Filmliste selbst laden und monatlich auffrischen | Implementiert | imdb.py update, begins, by_code; Test: tests/test_namen.py | Rund 760 MB, erst nach dem Einschalten, weil IMDb die Liste nur für private Nutzung erlaubt | hoch |
| Fassungen über die IMDb-Nummer zusammenbringen | Implementiert | stock.py pairs, tidyname.py film_of; Test: tests/test_bestand.py | Gleiche Nummer und andere Sprache ergibt einen Vorschlag, auch bei sehr verschiedener Länge. Bestätigt ihn der Ton nicht, gilt er als unsicher | hoch |
| Dateinamen eines ganzen Ordners aufräumen: Vorschläge ankreuzen, alles auf einmal zurücknehmen | Implementiert | tidyname.py scan, rename_all, undo_all; Test: tests/test_namen.py | Unklare Treffer und doppelte neue Namen sind nicht angekreuzt. Serienfolgen bleiben, wie sie sind | hoch |
| Titel aus Vor- und Abspann lesen, wenn der Dateiname nichts verrät | Implementiert | credits.py, --read-title; webapp.py name_read; Test: tests/test_namen.py | „Name suchen“, „Aus dem Film lesen“. Gesucht wird der Film, in dem mehrere gelesene Namen zusammen vorkommen, dazu Titel und Laufzeit. Braucht eine Texterkennung (macOS eingebaut, sonst tesseract) und einen TMDB-Schlüssel | – |
| Quelle am Bild erkennen (VHS, DVD, TV) und für den Namen vorschlagen | Implementiert | origin.py, --guess-source; Test: tests/test_bild.py | Knopf „Quelle am Bild erkennen“ bei den Namensregeln. An 48 Dateien gemessen: keine Netz- oder DVD-Fassung für ein Band gehalten. Etwa jedes dritte Band verrät sich nicht, dann gibt es keine Vermutung | – |
| Schnittfassung in den Namen: Uncut, Extended oder gekürzt, aus Laufzeit und Vergleich | Implementiert | tidyname.py length_note, scan | Uncut, Extended und Ähnliches bleiben aus dem alten Namen erhalten. Weicht die Laufzeit klar ab, steht ein Hinweis da. Geraten wird nicht: Verschieden lange Fassungen desselben Films bekommen die Laufzeit in den Namen | – |
| Eigene Namensvorlage auch für Originaldateien | Implementiert | tidyname.py check_template, _fill, --template | Zehn Felder zum Anklicken mit Beispiel. Leere Felder fallen samt Klammern weg | – |
| Vor dem Umbenennen warnen, wenn Name und Inhalt nicht passen, etwa bei der Sprache | Implementiert | tidyname.py heard, --listen | Auf Wunsch. An 46 Dateien geprüft: 11 fehlende Sprachangaben richtig ergänzt, kein Fehlalarm. Bei Widerspruch ist die Datei nicht angekreuzt | – |
| Schnittgrenzen dort setzen, wo der Versatz am Ton wirklich wechselt | Implementiert | refine.py _edges_by_sound; Test: tests/test_sync.py | An einem oft umgeschnittenen Film 96 statt 81 % der klaren Stellen auf 40 ms genau | hoch |
| Dumpfen Ton von selbst erkennen und das Aufhellen vorschlagen | Implementiert | assemble.py _tones, diagnose.py; Test: tests/test_klang.py | Vergleich mit dem Original an denselben Stellen. Geändert wird nichts von allein | mittel |
| Echte Höhen vom Original leihen, wo niemand spricht | Implementiert | air.py; cli.py --air; Test: tests/test_klang.py | Nur ohne Sprache und nur, wo beide Spuren nachweislich dasselbe enthalten. Oberhalb von 6 kHz, von Haus aus aus | hoch |
| Klangvarianten derselben Stelle gleich laut anhören und eine übernehmen | Implementiert | soundlab.py, web/app.js soundLab; cli.py --sound-lab, --sound-take; Test: tests/test_klang.py | Unter „Fertig“ bei jedem Film mit Projekt. Rund zehn Sekunden für sechs Proben, Umschalten mitten im Hören | hoch |
| Aufhellen im Verlauf anpassen, je nach Stelle auf dem Band | Implementiert | match.py clearer, _parts; tests/test_klang.py | Nur wenn eine Gegenprobe am Film selbst besser ausfällt | mittel |
| Scharfe Zischlaute nach dem Aufhellen dämpfen | Implementiert | match.py Bright; tests/test_klang.py | Nur wenn S-Laute nach dem Aufhellen schärfer wären als im Original | mittel |
| DVD-Ordner nach dem Auslesen für den Papierkorb anbieten, wenn die MKV vollständig ist | Implementiert | cleanup.py _ripped; tests/test_aufraeumen.py | Nur wenn die MKV daneben so lang ist wie der Hauptfilm | hoch |
| Quellen und fertige Filme in Ordner je Titel einsortieren, Projekte ziehen mit um | Implementiert | cleanup.py sort_plan, sort_do; tidyname.py move; cli.py --sort-folder; tests/test_aufraeumen.py | Projekte und Verlauf finden alles am neuen Platz | hoch |
| Mehrere Schnittpläne je Film behalten, vergleichen und zurückholen | Implementiert | plans.py, web/app.js planBox; cli.py --plans, --plan-take; Test: tests/test_merken.py | Bis zu zwölf Stände je Film im Datenordner, mit Note und Unterschieden. Zurückholen schreibt den Film daneben neu | hoch |
| Neue Filme der Mediathek von selbst prüfen und schwache Tonspuren melden | Implementiert | newcomers.py; Test: tests/test_bestand.py | Schalter unter „Qualität überwachen“. Alle sechs Stunden, höchstens vier Filme je Durchgang, nur wenn sonst nichts läuft | – |
| Balance zwischen links und rechts angleichen | Implementiert | soundfix.py balance; cli.py --fix-balance; tests/test_klang.py | Gemessen am Dialog in der Mitte, nur bei klarer Schieflage | mittel |
| Kapitel prüfen: fehlende, doppelte oder hinter dem Filmende | Implementiert | filecheck.py chapter_problems | Teil von „Datei prüfen und reparieren“: hinter dem Filmende, doppelt, durcheinander, erstes Kapitel zu spät | – |
| Aufgeräumte Filmkarte unter „Fertig“: Bild, Note, ein Satz, ansehen, alles andere im Menü | Implementiert | web/app.js drawPast; poster.py; Test: tests/test_namen.py | Cover aus der Datei oder Standbild. Plakate von TMDB nur, wenn eingeschaltet und mit eigenem Schlüssel | hoch |
| Originalsprache von TMDB: Referenzsprache gleich richtig einstellen und warnen, wenn die Referenz selbst synchronisiert ist | Implementiert | filmfacts.py notes, web/app.js drawFacts; cli.py --film-facts; Test: tests/test_namen.py | Auch ohne Schlüssel über Wikidata, dort fehlt die Sprache aber oft. Ein Knopf stellt die richtige Tonspur ein | hoch |
| Offizielle Laufzeit zeigen: Ist eine Fassung gekürzt oder länger? | Implementiert | filmfacts.py length; Test: tests/test_namen.py | Bei 25 Bildern pro Sekunde zählt auch das PAL-Tempo. Gemeldet wird ab 4 % und 3 Minuten Unterschied | hoch |
| Filmkarte mit Inhaltsangabe, Regie, Darstellern und Altersfreigabe | Implementiert | filmcard.py info; tests/test_namen.py | Einmal geladen, danach vom Rechner | mittel |
| Filmreihen erkennen und fehlende Teile im Filmbestand nennen | Implementiert | filmcard.py series; advice.py lines; cli.py --stock-advice sagas; tests/test_namen.py | Teile, die noch nicht erschienen sind, zählen nicht | mittel |
| Schlüssel für TMDB und DeepL beim Speichern prüfen | Implementiert | webapp.py _key_test; Test: tests/test_namen.py | Auch per Knopf, unterscheidet abgelehnt und nicht erreichbar | mittel |
| Hat das Original mehrere Tonspuren, die zum Vergleichen geeignetste vorschlagen | Implementiert | align.py check_pair | Beim Schnelltest „Ist das derselbe Film?“, wenn die gewählte Spur an weniger als 80 % der Stellen passt. Ein Knopf wählt die bessere | – |
| Einstellungen eines Films nach Thema gliedern, mit Zwischentiteln | Implementiert | web/index.html .fg | Abgleich, Ton, Sprache und Untertitel, Spuren, Datei. Abhängiges erscheint erst, wenn es gebraucht wird | – |
| Fassungen desselben Films als Tabelle vergleichen | Implementiert | web/app.js versionCard, drawVersus | Länge, Bild, Ton, Größe, das Beste hervorgehoben. Zwei fertige Fassungen als Zeitleiste A gegen B | – |
| Laufende Nebenarbeiten nach dem Neuladen wieder anzeigen | Implementiert | web/app.js sideResume, SIDE_AT | Fortschritt in der Kopfzeile, Klick führt zur Stelle | – |
| Vor dem Rechnen warnen, wenn beide Fassungen anders gedreht oder geschnitten sind | Implementiert | checks.py other_takes; tests/test_diagnose.py | Geprüft wird nach dem Zuordnen, vor dem Schreiben. An 21 Filmen: zwei Warnungen, beide richtig | Hoch |
| Bekannte Fassungen eines Films mit Laufzeit zeigen und die eigene Datei zuordnen | Teilweise | poster.py pages | DVDCompare nennt die Laufzeiten je Ausgabe und ist verlinkt. Eine freie Quelle zum Auslesen gibt es nicht | Mittel |
| Link zur Deutschen Synchronkartei | Implementiert | poster.py pages | Suche nach dem Titel | Mittel |
| Links zu Blu-ray- und DVD-Datenbanken | Implementiert | poster.py pages, SITES | Blu-ray.com und DVDCompare bei jeder Filmkarte | – |
| Eigene Links mit Platzhalter für Titel, Jahr und IMDb-Nummer | Implementiert | poster.py check_links; webapp.py _links | Bis zu acht, in den Einstellungen | Hoch |
| Kurzinfos von TMDB auf der Filmkarte | Implementiert | filmcard.py; web/app.js drawPast | Regie, Darsteller, Genre, Freigabe, Filmreihe und Inhalt beim Aufklappen | Mittel |
| Plakat selbst wählen | Implementiert | filmcard.py posters, choose; web/app.js pickPoster | Klick aufs Plakat eines aufgeklappten Films | Mittel |
| Fertige Filme und Sammlung nach Genre oder Jahrzehnt ordnen | Implementiert | web/app.js drawPast | Mit Überschriften, bei den fertigen Filmen | Niedrig |
| NFO-Datei und Plakat für Kodi, Jellyfin und Plex neben den Film legen | Implementiert | mediafiles.py; tests/test_namen.py | Was schon daneben liegt und nicht von DubSplice stammt, bleibt | Hoch |
| Einrichtungs-Assistent beim ersten Start | Implementiert | firstsetup.py; app.js wizard; cli.py setup; tests/test_einrichten.py | Fünf Schritte: Darstellung, Programmteile, Sprache und Ordner, Filmdaten, Beispiel. Jederzeit unter Einstellungen wiederholbar, in der Befehlszeile mit `--setup` | Hoch |
| Bild nach dem Schnitt der Synchronfassung neu zusammensetzen, wo dieselbe Aufnahme in besserer Qualität vorliegt | Implementiert | recut.py; webapp.py recut_start; cli.py --recut; tests/test_bildschnitt.py | Für Filme mit verschiedener Szenenauswahl. Grundlage ist ein fertiger Film mit Projektdatei. Sagt vorher, wie viel Bild aus der Referenz käme | Hoch |
| Vor dem Rechnen empfehlen, wessen Schnitt bleiben soll: der des Bildes oder der des Tons | Implementiert | align.py check_pair | Hinweis im Schnelltest, wenn mindestens 8 Minuten im Original blieben und die Synchronfassung selbst 5 Minuten eigene Szenen hat | – |
| Senderlogo und schwarze Ränder einer TV-Aufnahme erkennen und durch das saubere Bild der anderen Fassung ersetzen | Teilweise | recut.py plan, _picture | Ränder fallen weg, und wo das Bild der Referenz kommt, auch das Logo. In übrig gebliebenen Szenen bleibt ein Logo stehen | Mittel |
| Übrig gebliebenes Bild aus der TV-Aufnahme in Farbe, Kontrast und Ausschnitt angleichen | Implementiert | recut.py _colours; longcut.py colours | Gelernt an den Szenen ringsum, die es in beiden Fassungen gibt | Mittel |
| Schnittvergleich als Bericht mit Bildern: Szene für Szene, was nur in der einen oder nur in der anderen Fassung vorkommt | Implementiert | cutreport.py; webapp.py cuts_start; cli.py --cut-report; tests/test_quellen.py | Beide Fassungen als Leisten übereinander, jede Szene mit Bildern davor und danach, Filter und Reihenfolge nach Länge | Hoch |
| Ganze Sammlung nach Filmen durchsuchen, bei denen sich ein neu zusammengesetztes Bild lohnt | Implementiert | advice.py recuts; cli.py --stock-advice recut | Ab 8 % Originalton, wenn beide Quellen noch da sind | Mittel |
| Im Player mit den Pfeiltasten zum nächsten Schnitt oder zur nächsten unsicheren Stelle springen | Implementiert | web/app.js clipBox | Innerhalb der Stellen eines Befunds oder einer Marke auf der Zeitleiste | Hoch |
| Versatz beim Hören korrigieren: Ton in kleinen Schritten verschieben und für diese Szene übernehmen | Implementiert | web/app.js clipBox; refill.py scene_of, job; tests/test_nacharbeit.py | Verschoben wird die ganze Szene, die nächste bleibt | Hoch |
| Im Player eine Stelle in Schleife spielen, auch verlangsamt | Implementiert | web/app.js clipBox | Dazu halbes und viertel Tempo | Mittel |
| Bildvergleich mit Schieber: altes und neues Bild derselben Szene übereinander | Implementiert | web/app.js pairView | Fertiger Film und andere Fassung | Mittel |
| Erkannten Dialog beider Sprachen beim Abspielen einblenden | Implementiert | webapp.py history_lines | Als Text unter dem Bild, auf Knopfdruck | Mittel |
| Beim Umschalten zwischen Original und Synchronton die Lautstärke angleichen | Implementiert | doctor.py clip | Wahlweise, denn sonst überhört man echte Lautstärkefehler | Mittel |
| Netzbrummen und Knackser gezielt entfernen, statt die ganze Spur zu entrauschen | Implementiert | soundfix.py; cli.py --fix-hum, --fix-clicks; tests/test_klang.py | An 19 Filmen gemessen: 7 brummen bei genau 50 Hz, kein Fehlalarm bei den anderen | Mittel |
| Längere Aussetzer aus einer weiteren Fassung füllen | Implementiert | versions.py splice; checks.py silent; Test: tests/test_dynamik.py | Ab 0,2 s, kurze und lange. Voraussetzung ist eine weitere Fassung, die dort Ton hat | – |
| Bei mehreren Synchronfassungen für jede Szene die am besten klingende Spur wählen | Implementiert | versions.py _take_better; Test: tests/test_dynamik.py | Mit „Auch besser klingende Stellen nehmen“: Jede weitere Fassung wird mit der gerade gewählten verglichen und ersetzt sie nur, wenn sie klar besser klingt. An künstlichen Spuren geprüft, einen Film mit drei Synchronfassungen gab es zum Testen nicht | – |
| Hörprobe vorher und nachher für jede einzelne Tonkorrektur | Implementiert | soundlab.py | Brummen, Knackser und Balance einzeln unter „Klang auswählen“ | Mittel |
| Restzeit und Fortschritt aufs Handy schicken | Implementiert | store.py tell_progress; webapp.py _guard | Alle 25 %, nur wenn gewünscht und der Auftrag länger als fünf Minuten rechnet | Mittel |
| Erkennen, dass das Bild ohne Schnitt durchläuft und nur die Musik anders angelegt ist | Implementiert | steady.py; pipeline.py; tests/test_gerade.py | An einem echten Film sank der versetzte Dialog von 246 auf 0 s, aus 67 Schnitten wurde keiner | Hoch |
| Versetzten Dialog von selbst berichtigen, wenn Sprechrhythmus und Geräusche dasselbe zeigen | Implementiert | remeasure.py by_dialog, take_back; doctor.py _off_words; tests/test_nachmessen.py | An 16 Filmen verglichen: im Bestand eine Stelle geändert, von künstlichen Fehlern bleiben 8 % weniger übrig. Wo Geräusche fehlen, bleibt es bei der Meldung | Hoch |
| Nachmessen, wenn die Schnittliste steht: falsch gelegte Stellen umlegen, unnötigen Originalton zurückholen | Implementiert | remeasure.py; tests/test_nachmessen.py | Zwei unabhängige Messungen müssen übereinstimmen. An einem schwierigen Film stieg die Synchronität von 60 auf 96 Punkte, gut eine Minute Originalton entfiel | Hoch |
| Beim Neuberechnen nie schlechter werden: bisherige und neue Fassung benoten, die bessere behalten | Implementiert | better.py; tests/test_besser.py | Beide werden mit demselben Stand des Dub Doctors benotet. Der verworfene Schnittplan bleibt abrufbar | Hoch |
| Prüfsatz unterscheidet „anders“ von „schlechter“ | Implementiert | golden.py _fits; proofset.py; remeasure.py score | Weicht die Schnittliste ab, entscheiden die gemeinsamen Geräusche | Hoch |
| Alte AVI-Dateien mit kaputtem Verzeichnis ganz lesen | Implementiert | ff.py inp; tests/test_kleinteile.py | Beim Durchlesen hörte Ton und Bild nach 20 Minuten auf, obwohl die Datei vollständig war | Hoch |
| Kino- und Video-Synchro an der Stimmlage unterscheiden und die Tonhöhe danach vorschlagen | Teilweise | soundtools.py tuning | Die Stimmung der Musik verrät eine Beschleunigung. Ob es die Kino- oder die Video-Synchro ist, sagt sie nicht, dafür bräuchte es Beispiele derselben Rolle | mittel |
| Zeitleiste fertiger Filme überall anklicken: Zeit beim Darüberfahren, Film läuft ab dort weiter | Implementiert | web/app.js seekable, clipBox flow | Auch über die Zeitmarken und mit den Pfeiltasten. Dicht an einer offenen Stelle rastet der Zeiger ein | hoch |
| Bericht neu gestaltet: Ergebnis und Note zuerst, dann was zu tun ist, Technik zugeklappt | Implementiert | report.py, pagestyle.py | Gleiches Aussehen wie der Schnittbericht, hell und dunkel, druckbar. Hörproben direkt am Befund | hoch |
| Vorschaubild beim Darüberfahren über die Zeitleiste fertiger Filme | Implementiert | web/app.js seekable, GET history_still | Auf zehn Sekunden gerundet und gemerkt, geladen erst, wenn der Zeiger kurz ruht | – |
| Nur die Stellen im Originalton nacheinander abspielen | Implementiert | web/app.js clipBox, only | Knopf neben „Film abspielen“. Von langen Szenen laufen die ersten 35 Sekunden | – |
| Vorher und nachher im Bericht, wenn ein Film neu gerechnet wurde: Note, behobene und neue Befunde | Implementiert | report.py _change, shelf.py last_time | Verglichen wird mit der jüngsten Fassung aus denselben Quellen | – |
| Weiterschauen: Der Player macht bei einem fertigen Film dort weiter, wo man aufgehört hat | Implementiert | issues.py seen, web/app.js clipBox | Gemerkt wird nur auf dem eigenen Rechner, beim Abspielen aus der Zeitleiste. Kurz vor dem Ende vergisst DubSplice die Stelle | – |
| Eigene Lesezeichen mit Notiz in der Zeitleiste, auch im Bericht | Implementiert | issues.py pins, report.py pins | Knopf im Player, Marke in der Zeitleiste, Abschnitt im Bericht | – |
| Übersicht aller fertigen Filme als Bericht: Note und offene Punkte auf einer Seite | Implementiert | overview.py, --overview | Offenes zuerst, ohne Ordner und Pfade | – |
| Dub Doctor, Vergleich, Mitschrift und Bestandsübersicht im Aussehen des neuen Berichts | Implementiert | pagestyle.py page | Blindvergleich im Bericht „Zwei Fassungen im Vergleich“ steht jetzt offen da, die Mitschrift hat eine Suche | – |
| Plakatansicht der fertigen Filme als Alternative zur Liste | Implementiert | web/app.js pastView, web/app.css .wall | Umschalter „Liste / Plakate“ bei den fertigen Filmen, mit Note und offenen Punkten. Ohne Plakat steht der Titel auf der Kachel | – |
| Ruhigere Ladezustände: Platzhalter in der endgültigen Form statt springender Inhalte | Implementiert | web/app.css .ghost; web/app.js pictureOf | Platzhalter in der Form der Filme beim ersten Laden, geholte Bilder bleiben beim Neuzeichnen stehen | – |
| Vom Befund im Bericht direkt zur passenden Zeile der Schnittliste | Implementiert | report.py find, row | Stellen ohne Hörprobe sind Verweise auf die Schnittliste | – |
| Gleichartige Befunde in „Zu tun“ auf einmal als erledigt abhaken | Implementiert | diagnose.py merge | Gleiche Befunde mit verschiedenen Zeiten stehen als einer da, mit allen Zeiten zum Anklicken und einem gemeinsamen Stand | – |
| Paket fürs Tonstudio: Bild, Spuren und jedes Stück einzeln als Projekt für Schnittprogramme | Implementiert | studio.py, --studio | Resolve, Premiere Pro, Reaper, dazu WAV-Dateien und Marker für alles andere. Auf den Abtastwert genau | hoch |
| Stellen als Abschnitte für LosslessCut | Implementiert | markers.py, --markers llc | Offene Stellen, Szenen im Originalton und Lesezeichen. Liegt die Datei neben dem Film, lädt LosslessCut sie von selbst | mittel |
| Lautstärke-Kurve in der Zeitleiste: eingesetzte Originalstellen einzeln lauter oder leiser ziehen | Implementiert | web/app.js timeline drawLevels | Waagrechte Linie über jeder eingesetzten Stelle, mit der Maus zu ziehen. Mit der Tastatur geht es über Bereich und Knöpfe | – |
| Studiopaket auch für die Programme der Dubber: Shotcut, Nuendo, Premiere CS5 und CS6, Magix Video deluxe, TMPGEnc | Teilweise | studio.py shotcut, dawproject; Test: tests/test_studio.py | Shotcut: mit dessen Rechenmaschine wiedergegeben, auf den Abtastwert genau. Nuendo und Cubase ab 14 über DAWproject, nach der Formatbeschreibung geschrieben. In Nuendo hat ein Nutzer den Export am 28.12.2026 bestätigt, Cubase ist noch offen. Premiere CS5 und CS6: Projekt.xml in Fassung 4 des Formats, dort nicht geöffnet. Magix Video deluxe und TMPGEnc haben keinen belegten Import für Schnittlisten, dort die gleich langen Dateien untereinander legen | hoch |
| Dub Doctor nennt Stellen statt Urteile, und „Kein Fehler“ zählt nicht mehr mit | Implementiert | doctor.py felt, _placed, label, without; Test: tests/test_doctor.py | Rückmeldung eines Dubbers. Gewertet wird, was man merkt (ITU-R BT.1359), an fertigen Filmen verglichen | – |
| Eigene Toleranz: ab wie vielen Millisekunden zählt ein Versatz? | Implementiert | doctor.py tolerance, --tolerance; Test: tests/test_doctor.py | Zu früh und zu spät getrennt, unter „Einstellungen“, „Qualität“ | – |
| Aufnahmen vom Receiver mit der Endung .rec als Quelle | Implementiert | ff.py AIR, locked; Test: tests/test_lesen.py | Mit einer echten Aufnahme eines Topfield-Receivers geprüft. Videotext passt nicht in MKV und bleibt weg, DVB-Untertitel kommen mit. Verschlüsselt gespeicherte werden als solche benannt | – |
| Fertige Tonspur auch als WAV mit 16 Bit | Implementiert | output.py FORMATS; Test: tests/test_lesen.py | Unter „Ton“ als Format und mit --format. Das Paket fürs Tonstudio bleibt bei 24 Bit | – |
| Mehrere externe Untertitel zugleich anpassen: Forced, komplett, SDH, weitere Sprachen | Implementiert | adjsubs.py, --adj-subs-file, --adj-subs-track all; Test: tests/test_untertitel.py | Bis 40, als SRT, ASS, VTT, SUP oder IDX mit SUB. Sprache und Art aus dem Dateinamen. IDX noch nicht mit einer echten Datei geprüft | – |
| Tonspuren einer Datei vor dem Start anhören, Hinweis auf eine Stereospur neben 5.1 | Implementiert | web/app.js hearTracks, ff.py twins; Test: tests/test_untertitel.py | Rückmeldung eines Dubbers: Die 5.1-Spur einer DVD klang blechern, die Stereospur daneben nicht. DubSplice nimmt weiterhin die gewählte, sagt es aber | – |
| Gestrecktes Bild erkennen und das Seitenverhältnis ohne Neukodieren berichtigen | Implementiert | aspect.py, --aspect, --fix-aspect; Test: tests/test_spuren.py | An 26 Filmen der Sammlung verglichen: einer gestreckt, echte Breitbild-Ausschnitte nicht gemeldet. Welche Fassung recht hat, entscheidet der Mensch | – |
| Quelle, in der Bild und Ton um Sekunden auseinanderlaufen, erkennen und das Bild zurechtrücken | Implementiert | ownsync.py; Test: tests/test_bild.py | Bei einem Film 10 und 21 s ab der Mitte: Der Bildvergleich führte dort zum falschen Satz. An 14 weiteren Filmen nur dort gemeldet, wo der Quelle Ton fehlt | – |
| Klangnote von 5.1 an der Mitte messen, blecherne Stimmen neben breiter Musik benennen | Implementiert | quality.py measure, judge; Test: tests/test_pruefen.py | Vorher zählten die Seitenkanäle, in denen kaum gesprochen wird. An 15 Spuren mit 5.1 verglichen, zwei bekamen deutlich weniger Punkte, beide zu Recht | – |
| Freier Editor nach Arbeitsschritten geordnet: Zeitleiste, anhören, ändern, Werkzeuge in Reitern | Implementiert | web/app.js timeline, drawReview, openList | Wunsch vom 27.12.2026. Im Browser mit einem echten Film durchgespielt, breit, schmal und dunkel | – |
| Welche Fassung hat das bessere Bild? Dieselben Bilder nebeneinander, Rollen mit einem Klick tauschen | Implementiert | sharper.py, --compare-picture; Test: tests/test_bild.py | Frage vom 27.12.2026. Nennt Kanten, Schatten und Kompression, aber keinen Sieger: An 22 Paaren zeigte sich, dass nachgeschärfte Kanten jedes Maß täuschen | – |
| Vom Befund mit einem Klick an die Stelle: Lücke gewählt, Vorschläge für den Synchronton gleich offen | Implementiert | web/app.js fixSpots, spotList | Frage eines Dubbers vom 27.12.2026. Beim fertigen Film und im Dub Doctor, solange Projektdatei und Quellen da sind. An einem Film mit fünf Lücken durchgespielt | – |
| Neuer Film: Infos und Prüfungen gruppiert, jede Prüfung mit Zweck, Knopf und Ergebnis in ihrer Zeile | Implementiert | web/index.html .insight, web/app.js check | Wunsch vom 27.12.2026 | – |
| Sauberer Titel und Jahr aus Dateiname, Ordner und Titel in der Datei, auch ohne IMDb-Nummer | Implementiert | titles.py tries, tidy, clean; Test: tests/test_namen.py | Vorschlag vom 27.12.2026. An 312 Filmen nur mit den Listen auf dem Rechner verglichen: 171 statt 134 erkannt, keiner verloren | – |
| Dub Doctor findet Ton, der um viele Sekunden falsch liegt, und nennt, wie viel er messen konnte | Implementiert | doctor.py _far, _far_words, tests/test_doctor.py WeitDaneben | Sucht bis 30 s in beide Richtungen, wo nichts gemessen wurde. 123 von 145 absichtlich verschobenen Stücken in 26 Filmen gefunden, eine kurze Stelle gemeldet, die eine zweite Messung bestätigt. Nicht jedes falsche Stück wird gefunden, deshalb steht der messbare Anteil dabei | – |
| Bessere Tonspur derselben Datei von selbst vorschlagen | Implementiert | quality.py better_track, web/app.js drawTech, tests/test_bewerten.py | Beim Auswählen der Tonquelle, nur bei mehreren Spuren derselben Sprache und ab 10 Punkten Unterschied. Übernommen wird erst auf Klick. Auf der Kommandozeile vergleicht --rate | – |
| Untertitel einer DVD finden, die in ihrem Verzeichnis fehlen | Implementiert | dvd.py _subs; Test: tests/test_letzteideen.py | An vier eigenen DVDs ohne Fehlalarm | – |
| Fertige Filme nach einer Verbesserung nachprüfen und lohnende neue Läufe nennen | Implementiert | moretools.py review; Test: tests/test_letzteideen.py | Zurzeit für zu laut eingesetzte Originalstellen | – |
| Alle Lücken in einem Durchgang schließen: anhören, übernehmen, weiter | Implementiert | web/app.js startGaps, nextGap, spotList | Im freien Editor, Reiter Lücken. Maus oder Tastatur. Lücken über einer Minute in Teilen | – |
| Vorher und nachher beim Korrigieren einer Stelle direkt nacheinander hören | Implementiert | web/app.js fillAnchor, anchor.py clip | Mit Bild, einzeln oder direkt nacheinander | – |
| Nach Korrekturen nur die geänderten Stellen neu schreiben | Teilweise | refill.py, moretools.py _again | Die Analyse wird übernommen, geschrieben wird die ganze Datei. Ein Flicken im fertigen AC3-Ton wäre an jeder Naht zu hören | mittel |
| Titel, Jahr und IMDb-Nummer aus .nfo-Dateien lesen | Implementiert | nfo.py, titles.py _noted, tests/test_namen.py | Nur wenn die Datei sicher zu diesem Film gehört und die Laufzeit nicht dagegen spricht | – |
| Ganze Ordner nach dem erkannten Film umbenennen, mit Vorschau und Rückgängig | Implementiert | tidyname.py scan, rename_all, undo_all, webapp.py rename_plan | War schon vollständig vorhanden, beim Aufnehmen der Idee übersehen | – |
| Spurauswahl im Dub Doctor bei vielen Tonspuren im Rahmen, gleiche Sprachen unterscheidbar | Implementiert | web/app.js clipBox, doctor.py _names | Meldung eines Benutzers vom 27.12.2026 mit sieben Spuren | – |
| Eigenen Dub im Dub Doctor prüfen, ohne ihn zu benoten | Implementiert | web/index.html dr-own, doctor.py lines, cli.py --own | Wunsch eines Benutzers vom 27.12.2026. Der Dub und der Originalton müssen in derselben Datei liegen | – |
| Sammlung und Prüfen nach Bereichen gegliedert, gleicher Aufbau wie die Einstellungen | Implementiert | web/index.html .place, web/app.js pickPlace, ADVICE | Wunsch vom 27.12.2026. Acht Auswertungen stehen einzeln da statt in einer Auswahlliste. Zwei Knöpfe ohne Funktion wieder angeschlossen, ein Test wacht darüber | – |
| Dateinamen: jede Angabe einzeln an- und abwählen, Gruppenname auf Wunsch behalten, mit Beispiel | Implementiert | tidyname.py PARTS, web/app.js tidyForm, cli.py --parts | Wunsch vom 27.12.2026. Auch als {group} in der eigenen Vorlage | – |
| Kein Wort doppelt oder verschluckt: Sprünge bis 1,5 s dorthin legen, wo im wiederholten oder übersprungenen Stück niemand spricht | Implementiert | control.py jump_cost, whole_words, tests/test_kleinteile.py | Rückmeldung eines Dubbers vom 27.12.2026. Vorher nur bis 0,2 s und nur an den Schnittkanten geprüft | – |
| Untertitel für Originalstellen in jedem fertigen Dub, auch von Hand gemacht | Implementiert | gapsubs.py from_film, web/index.html p-forced, cli.py --gap-subs FILM | Wunsch desselben Dubbers. Dub und Originalton müssen in einer Datei liegen | – |
| Möglichst alles aus der Synchronfassung: übrige Lücken von selbst mit unbenutztem Synchronton füllen, wo Satz und Länge passen | Implementiert | control.py fits, settle, tests/test_kleinteile.py | Nur zwischen denselben Nachbarn, bei fast gleicher Länge und wenn zur gleichen Zeit gesprochen wird. In der Kontrolle steht, wo das so entschieden wurde | – |
| Dub Doctor findet doppelte Wörter und Hall an Schnitten, in jedem fertigen Film | Implementiert | echoes.py, doctor.py, tests/test_doctor.py Doppelt | An fertigen Filmen geprüft: Gemeldet wird nur, was sich auf die Schwingung genau wiederholt und im Original nicht. Kostet einige Sekunden je Film | – |
| Der eigene Dub als Lehrer: zeigen, wo DubSplice regelmäßig anders schneidet als ein Dub von Hand | Implementiert | moretools.py learn, habits; Test: tests/test_letzteideen.py | Ab zwei Vergleichen mit „Eigener Dub“. Gemerkt werden nur Arten der Abweichung, keine Namen | – |
| Überholte Fassungen desselben Films finden und zum Löschen vorschlagen, mit Größe und was bleibt | Implementiert | cleanup.py outdated, tests/test_aufraeumen.py | Unter „Sammlung“, „Aufräumen“. Nur vorgeschlagen, nie vorgewählt, immer in den Papierkorb | – |
| Kryptisch benannte Dateien von selbst einordnen: Titel aus dem Vorspann lesen, Ordner je Film anlegen | Implementiert | moretools.py cryptic; Test: tests/test_letzteideen.py | Kürzel, Jahr und Laufzeit, sonst der Titel im Vorspann. Umbenannt wird nur, wo das Jahr im Namen dazu passt | – |
| Projekt ohne persönliche Angaben speichern: nur Zeiten, keine Ordner und Namen | Implementiert | sharing.py clean, --share-project; Test: tests/test_teilen.py | Beim fertigen Film unter „Export“. Text bleibt nur in Feldern, die das Programm selbst schreibt, Filmnamen und Zitate darin werden ersetzt | – |
| Namensliste für die Übersetzung: Figuren und Orte heißen im ganzen Film gleich | Implementiert | translate.py keep_names; Test: tests/test_letzteideen.py | Von selbst, aus den Untertiteln gelesen | – |
| Untertitel für Originalstellen vor dem Speichern ansehen und verbessern: Satz, Bild und Original nebeneinander | Implementiert | gapsubs.py look, save; web/app.js gapList; Test: tests/test_langfassung.py | Gespeichert wird sofort neben dem Film, jede Änderung danach auch | – |
| Platzübersicht: Was belegen Quellen, fertige Filme und Zwischenstände, was lässt sich neu erzeugen? | Implementiert | cleanup.py space; web/app.js roomBox; Test: tests/test_aufraeumen.py | Unter „Sammlung“, „Aufräumen“, und bei `--unneeded`. Was sich neu erzeugen lässt, steht für sich | – |
| Kurze Aussetzer ohne Echo schließen: Ton ringsum unmerklich dehnen statt Bruchstücke zu wiederholen | Implementiert | losses.py conceal, _joins, tests/test_kleinteile.py | An echter Sprache gemessen: hörbare Echos bei Lücken ab 0,1 s vorher in jedem Versuch, jetzt in keinem | – |
| Weniger Fragen in der Kontrolle: kurze und unsichere Stellen nur auf Wunsch | Implementiert | webapp.py minor, web/app.js questions | Rückmeldung aus dem Forum vom 27.12.2026 | – |
| Hörproben der Kontrolle in voller Güte, Stereo mit 48 kHz | Implementiert | clearsound.py | Rückmeldung aus dem Forum vom 27.12.2026. Vorher mono mit 8 kHz | – |
| Freier Editor über die ganze Fensterbreite, Zurück, Weiter und Später an festen Plätzen | Implementiert | web/app.css, web/app.js ask | Rückmeldung aus dem Forum vom 27.12.2026 | – |
| Im freien Editor an jeder Stelle fortlaufend abspielen, ohne Nachladen, beide Bilder genau gleich | Implementiert | clearsound.py play, webapp.py play, _beside, web/app.js streamer | Rückmeldung aus dem Forum vom 27.12.2026. Beide Bilder nebeneinander gibt es weiter als Ausschnitt von sechs Sekunden, sie springen jetzt an Schnitten mit. Mit einer zweiten Synchronfassung geht das Durchlaufen noch nicht | – |
| Serienfolgen, die sich nur in Intro und Outro unterscheiden, ohne Rückfragen durchlaufen lassen | Nicht implementiert | – | Rückmeldung aus dem Forum vom 27.12.2026. Dafür fehlt noch ein echtes Beispiel | hoch |
| Verschiedene Bildformate (4:3 und 16:9) von Anfang an nur am gemeinsamen Ausschnitt vergleichen | Teilweise | refine.py _learn_framing | Am 27.12.2026 an sieben Filmen ausprobiert, von Anfang an nur den gemeinsamen Ausschnitt zu vergleichen: kein Gewinn, einer schlechter, einer ganz anders geschnitten. Deshalb lernt DubSplice den Ausschnitt weiter aus schon zugeordneten Bildern | – |
| Zeitleiste: Bilder und Ton beider Fassungen untereinander, Rechtsklick auf ein Stück wählt Synchronton, Original oder Stille | Implementiert | web/app.js timeline reel, offer | Wunsch eines Dubbers vom 27.12.2026, wie im Editor von DubSync | – |
| Tonspur eines beliebigen Films auffrischen, ganz ohne Dubben: Rauschen, Brummen, Pfeifen, Knackser | Implementiert | refresh.py, --refresh-sound; Test: tests/test_auffrischen.py | Unter „Prüfen“. Schreibt eine Kopie, die bisherige Spur bleibt darin | – |
| Dauernden Pfeifton erkennen und schmal herausfiltern | Implementiert | soundfix.py whistles; Test: tests/test_auffrischen.py | In 14 eigenen Filmen das Pfeifen der Zeilenablenkung gefunden (15,6 und 15,7 kHz). Läuft auch beim Anpassen mit „Brummen und Pfeifton entfernen“ | – |
| Dub Doctor nennt auch einen dauernden Pfeifton, mit einem Knopf, der ihn gleich behebt | Implementiert | doctor.py; web/app.js whistleRow; Test: tests/test_auffrischen.py | Als Hinweis ohne Punktabzug, denn viele hören ihn nicht | – |
| Auffrischen: Hörprobe vor dem Schreiben | Implementiert | refresh.py sample; Test: tests/test_auffrischen.py | Zwölf Sekunden ab jeder Stelle, `--sample` | – |
| Auffrischen: nur einen Abschnitt bearbeiten | Implementiert | refresh.py _patch; Test: tests/test_auffrischen.py | Außerhalb bleibt jeder Abtastwert, `--spans` | – |
| Pfeifton als Hinweis auf die Herkunft: 15.625 Hz spricht für PAL, 15.734 Hz für NTSC | Implementiert | soundfix.py origin; Test: tests/test_auffrischen.py | Erkennt auch, ob das Tempo seither geändert wurde | – |
| Ganze Sammlung auf Pfeifen und Brummen durchsuchen und nennen, wo sich Auffrischen lohnt | Implementiert | soundtools.py scan; Test: tests/test_tonwerkzeuge.py | Werkzeug „Ordner auf Störungen hören“ | – |
| Auffrischen: eigene Störtöne von Hand angeben | Implementiert | refresh.py measured; Test: tests/test_auffrischen.py | `--tones` | – |
| Auffrischen: „Was wurde entfernt?“ anhören | Implementiert | refresh.py sample; Test: tests/test_auffrischen.py | Der Unterschied, lauter gemacht | – |
| Kurze Tonausfälle in einer beliebigen Spur flicken, ohne Anpassen | Implementiert | soundtools.py patch; Test: tests/test_tonwerkzeuge.py | Bis 0,2 s, der Ton ringsum wird gedehnt | – |
| Lautstärke angleichen, wenn ein Film mittendrin leiser oder lauter wird | Implementiert | soundtools.py even; Test: tests/test_tonwerkzeuge.py | Erst ab anderthalb Minuten und 4 dB, kurze Szenen bleiben | – |
| Auffrischen: Einstellungen je Film oder Serie merken | Implementiert | web/app.js freshRecall | Je Ordner, denn Folgen einer Serie liegen meist beisammen | – |
| Defekten Kanal aus dem sauberen ersetzen | Implementiert | soundtools.py channel; Test: tests/test_tonwerkzeuge.py | Der Ton ist danach mono | – |
| Scharfe S-Laute zähmen, auch ohne Anpassen | Implementiert | soundtools.py deess; Test: tests/test_tonwerkzeuge.py | – | – |
| Auffrischen: Vorher und Nachher als Bild des Tons | Implementiert | webapp.py fresh_png | Bei der Hörprobe | – |
| Bandgeschwindigkeit am Pfeifton ablesen und berichtigen | Implementiert | soundtools.py speed; Test: tests/test_tonwerkzeuge.py | Berichtigt nur einzelne Tondateien, in einem Film passte der Ton sonst nicht mehr zum Bild | – |
| Hintergrundpegel in Dialogpausen angleichen, damit das Rauschen an Schnitten nicht springt | Implementiert | soundtools.py room; Test: tests/test_letzteideen.py | Füllt tote Stille mit dem Raumton der Aufnahme | – |
| Tonbericht zum Weitergeben: was beim Auffrischen gefunden und behoben wurde | Implementiert | web/app.js | „Tonbericht kopieren“ nach dem Auffrischen | – |
| Echo und Doppelton entfernen, wenn eine Spur leicht versetzt doppelt läuft | Implementiert | soundtools.py echo; Test: tests/test_tonwerkzeuge.py | Nur gleichbleibender Abstand. Gegen Raumhall hilft es nicht | – |
| Störgeräusch-Vorlage: eine Stelle nur mit der Störung markieren, das Geräusch im ganzen Film mindern | Implementiert | soundtools.py template; Test: tests/test_tonwerkzeuge.py | – | – |
| Nachtmodus: zusätzliche Tonspur mit leiseren Knallern und verständlichen Stimmen | Implementiert | soundtools.py night; Test: tests/test_tonwerkzeuge.py | – | – |
| Stimmen vom Rest trennen, Musik und Dialog einzeln regeln | Implementiert | stems.py, soundtools.py remix, edits.py calm_small; Tests: test_finden, test_nacharbeit | Das Original läuft auf Wunsch ohne Stimme. Werkzeug „Stimmen und Musik mischen“: +6 dB für die Stimmen ergaben gemessen +5,9 dB. Rechnet etwa doppelt so schnell, wie der Film läuft | mittel |
| Gleichlauf einer einzelnen Tonspur prüfen, ohne zweite Fassung | Implementiert | soundtools.py speed; Test: tests/test_tonwerkzeuge.py | Am Zeilenton alter Fernsehtechnik, soweit er zu hören ist | – |
| Mehrere Filme über Nacht auffrischen, mit Übersicht am Morgen | Implementiert | flows.py run_many; Test: tests/test_werkzeuge2.py | Als Ablauf für einen ganzen Ordner, am Ende steht für jeden Film, was gefunden wurde | – |
| Tonhöhe einer einzelnen Spur prüfen (PAL-Beschleunigung) und auf Wunsch berichtigen | Implementiert | soundtools.py tuning; Test: tests/test_tonwerkzeuge.py | Schätzt an der Stimmung der Musik, ein Hinweis und kein Beweis | – |
| Knackser einzeln durchgehen: anhören, behalten oder entfernen | Implementiert | soundtools.py clicks; Test: tests/test_tonwerkzeuge.py | – | – |
| Auffrischen rückgängig machen | Implementiert | filetools.py undo; Test: tests/test_werkzeuge.py | Unter „Zuletzt geschrieben“. Die Quelle bleibt ohnehin unverändert | – |
| Zwei Monitore: Bild groß auf dem einen, Zeitleiste und Knöpfe auf dem anderen | Implementiert | web/app.js screenShow | „Bild in eigenem Fenster“ unter jedem Video, Doppelklick macht es bildschirmfüllend | – |
| Eingesetzte Stellen nicht lauter als ähnlich laute Szenen der Fassung (geebneter Fernsehton) | Implementiert | checks.py loud_guard, _alike; Test: tests/test_begutachten.py | An allen fertigen Filmen durchgerechnet: 47 von 317 Stellen waren zu laut, bis zu 19 dB über der Umgebung, danach höchstens 4 dB | – |
| Eigene Rubrik „Werkzeuge“: Tonspur auffrischen, Untertitel anpassen, Untertitel für Originalstellen, Datei reparieren | Implementiert | web/index.html, web/app.js openMode | „Prüfen“ behält Dub Doctor, Vergleich und Bewertung. Wunsch vom 27.12.2026 | – |
| Werkzeug: Tonspuren und Untertitel vieler MKV-Dateien auf einmal entfernen, benennen und Sprachen setzen, mit Vorschau | Implementiert | tracksort.py, --sort-tracks; Test: tests/test_spurenordnen.py | Schreibt neue Dateien, auf Wunsch ersetzt die neue das Original (dieses kommt in den Papierkorb) | – |
| Werkzeug: Filme teilen oder Teile zusammenfügen, ohne Neukodieren | Implementiert | filetools.py split, join, --tool; Test: tests/test_werkzeuge.py | – | – |
| Werkzeug: Untertitel umwandeln, Bild in Text und ASS in SRT | Implementiert | subtools.py convert; Test: tests/test_werkzeuge2.py | – | – |
| Werkzeug: Ton umwandeln, etwa DTS oder FLAC in AC3 für Fernseher | Implementiert | filetools.py convert, --tool; Test: tests/test_werkzeuge.py | – | – |
| Werkzeug: Kapitel setzen, umbenennen oder an Szenenwechseln vorschlagen | Implementiert | filetools.py chapters, --tool; Test: tests/test_werkzeuge.py | Vorschläge an Schwarzblenden und Szenenwechseln in der Nähe jeder zehnten Minute | – |
| Werkzeug: Ton, der durchgehend zu früh oder zu spät kommt, verschieben, ohne zweite Fassung | Implementiert | filetools.py shift, --tool; Test: tests/test_werkzeuge.py | Auf die Millisekunde, ohne neu zu kodieren | – |
| Werkzeug: Forced-Untertitel aus einer vollen Spur herauslösen | Implementiert | subtools.py forced; Test: tests/test_werkzeuge2.py | Nach der gesprochenen Sprache der Tonspur, in Schritten von 25 Sekunden | – |
| Werkzeug: Plakat und Titel in die Datei schreiben | Implementiert | filetools.py cover, cover_find; Test: tests/test_werkzeuge.py | „Film suchen“ holt Titel, Jahr, IMDb-Kennung und Plakate von TMDB. Das Plakat kommt als Anhang hinein, nicht als Bildspur | – |
| Werkzeug: Lautstärke mehrerer Dateien angleichen, etwa der Folgen einer Serie | Implementiert | filetools.py louder, --tool; Test: tests/test_werkzeuge.py | Lauter nur, solange nichts übersteuert | – |
| Werkzeug: Spuren herausziehen oder in eine vorhandene Datei einsetzen | Implementiert | filetools.py extract, add, --tool; Test: tests/test_werkzeuge.py | – | – |
| Werkzeug: Anfang und Ende abschneiden, ohne Neukodieren | Implementiert | filetools.py trim, --tool; Test: tests/test_werkzeuge.py | Der Anfang liegt auf dem Schlüsselbild davor | – |
| Werkzeug: Bildübersicht: eine Seite mit Standbildern und technischen Angaben | Implementiert | filetools.py sheet, --tool; Test: tests/test_werkzeuge.py | – | – |
| Werkzeug: Abläufe speichern: mehrere Werkzeuge hintereinander mit einem Klick | Implementiert | flows.py, --flow; Test: tests/test_werkzeuge2.py | – | – |
| Werkzeug: Szene als Clip speichern | Implementiert | filetools.py snippet, --tool; Test: tests/test_werkzeuge.py | – | – |
| Werkzeug: Bildformat für jede Datei berichtigen, ohne Neukodieren | Implementiert | filetools.py aspect, --tool; Test: tests/test_werkzeuge.py | – | – |
| Werkzeug: Untertitel säubern: Hinweise für Hörgeschädigte, Werbezeilen, Lesefehler | Implementiert | subtools.py clean; Test: tests/test_werkzeuge2.py | – | – |
| Werkzeug: Zweisprachige Untertitel, zwei Sprachen übereinander | Implementiert | subtools.py two; Test: tests/test_werkzeuge2.py | – | – |
| Werkzeug: „Läuft das auf meinem Fernseher?“: Datei mit dem Gerät abgleichen | Implementiert | filetools.py device, --tool; Test: tests/test_werkzeuge.py | Aus Erfahrungswerten, nicht am Gerät gemessen | – |
| Werkzeug: Zwei Dateien vergleichen: Bild, Ton, Spuren und Laufzeit nebeneinander | Implementiert | filetools.py compare, --tool; Test: tests/test_werkzeuge.py | – | – |
| Werkzeug: Metadaten säubern: Werbetexte, fremde Titel und Programmnamen entfernen | Implementiert | tracksort.py, --sort-tracks; Test: tests/test_spurenordnen.py | Im Werkzeug „Spuren ordnen“. Ein Titel, der schlicht der Filmtitel ist, bleibt | – |
| Werkzeug: Ordner überwachen und neue Dateien durch einen gespeicherten Ablauf schicken | Implementiert | flows.py watch, due; Test: tests/test_werkzeuge2.py | Nur neue Dateien, und erst, wenn sie fertig kopiert sind | – |
| Werkzeug: HDR10 und Dolby Vision erkennen, auf Wunsch eine SDR-Fassung schreiben | Implementiert | filetools.py hdr; Test: tests/test_werkzeuge2.py | Das Bild wird für SDR neu kodiert | – |
| Werkzeug: Doppelte Spuren in einer Datei finden | Implementiert | tracksort.py, --sort-tracks; Test: tests/test_spurenordnen.py | Im Werkzeug „Spuren ordnen“, für Tonspuren mit denselben Daten | – |
| Werkzeug: Serienfolgen am Ton oder Vorspann zuordnen | Teilweise | archive.py matrix, --fit-matrix | „Ordner prüfen“, „Tonquellen zuordnen“ findet am Ton, zu welcher Folge einer benannten Fassung eine Datei gehört. Ohne benannte Fassung geht es nicht | mittel |
| Werkzeug: Schwarze Balken erkennen und dem Player zum Ausblenden angeben | Implementiert | filetools.py crop, --tool; Test: tests/test_werkzeuge.py | Schneidet sie im Bildstrom weg, ohne neu zu kodieren. Bei H.264 und H.265 | – |
| Werkzeug: Halbbilder und falsche Bildrate erkennen und auf Wunsch beheben | Implementiert | filetools.py fields, --tool; Test: tests/test_werkzeuge.py | – | – |
| Werkzeug: Prüfsummen für ganze Ordner | Implementiert | filetools.py sums, --tool; Test: tests/test_werkzeuge.py | – | – |
| Werkzeug: Fehlende Schriften von ASS-Untertiteln melden und einbetten | Implementiert | subtools.py fonts; Test: tests/test_werkzeuge2.py | Bettet ein, was auf dem Rechner liegt | – |
| Werkzeug: Audiokommentare und Hörfassungen am Ton erkennen und kennzeichnen | Implementiert | filetools.py comments; Test: tests/test_werkzeuge2.py | Vergleicht jede Tonspur mit der Hauptspur | – |
| Werkzeug: Änderungen der letzten Tage auflisten und einzeln zurücknehmen | Implementiert | filetools.py recent, undo, --tool; Test: tests/test_werkzeuge.py | Unter „Zuletzt geschrieben“ | – |
| Werkzeug: Einzelne Tondatei im Tempo an den Film anpassen | Implementiert | filetools.py fit, --tool; Test: tests/test_werkzeuge.py | – | – |
| Werkzeug: Notfall-Kopie aus beschädigten Dateien und Scheiben, mit Liste der Lücken | Implementiert | filetools.py rescue, --tool; Test: tests/test_werkzeuge.py | Ein Kopierschutz wird nicht umgangen | – |
| Werkzeug: Werkzeug-Suche nach Stichwort | Implementiert | web/app.js; Test: tests/test_werkzeuge.py | Findet auch Beschreibungen wie „brummt“ oder „zu spät“ | – |
| Zeitleiste mit Bildern beim Abschneiden, Teilen und für Clips: Anfang und Ende ziehen, sehen, wo der Schnitt landet | Implementiert | web/app.js scrubber; filetools.py landing, peaks; Test: tests/test_werkzeuge.py | Mit Tonkurve unter den Bildern. Wunsch vom 27.12.2026 | – |
| Werkzeuge zeigen Plakat, Titel und Links zu IMDb und TMDB, sobald eine Datei gewählt ist | Implementiert | web/app.js filmBanner | Nur, wenn das Nachschlagen in den Einstellungen erlaubt ist. Wunsch vom 27.12.2026 | – |
| Nur einen Teil einer Stelle ändern | Implementiert | web/app.js timeline, mit der Schere | Wunsch eines Testers vom 27.12.2026: Original bis Sekunde 5, danach der Synchronton | – |
| Rubrik Werkzeuge nach Zweck geordnet: Ton, Video, Spuren, Dateien, mit Suche über alles | Implementiert | web/app.js SHELVES, test_einstieg | Rückmeldung vom 27.12.2026: 49 Werkzeuge in einer Leiste waren unübersichtlich | – |
| Kontrolle: an jeder Stelle Deutsch, Original oder eine andere Stelle wählen | Implementiert | web/app.js ask, fillAnchor | Wunsch eines Testers vom 27.12.2026 | – |
| Doppelte Sätze an Rücksprüngen: von selbst vermieden, wenn das Original dort schweigt, sonst in der Kontrolle gemeldet mit Lösung per Knopf | Implementiert | control.py no_repeat, twice, test_nacharbeit | Vier Filme vollständig alt gegen neu gerechnet: fünf doppelte Sätze weniger in zwei Filmen, sonst kein Stück verändert, Zahl der fehlenden und versetzten Sätze gleich. In 28 eigenen Projekten kommt es in fünf Filmen mit mehr als 1 s vor, meist bei anders gedrehten Szenen. | – |
| Freier Editor als Arbeitsplatz: Bild, gewähltes Stück und Zeitleiste auf einem Schirm, Schnittkanten ziehen, Ton mit Umschalt verschieben, Tasten | Implementiert | web/app.js timeline, besideRoom | Rückmeldung eines Testers vom 27.12.2026, Aufbau nach dem Kontrollfenster von DubSync 2.0 | – |
| Andere Stelle suchen: Versatz der Stücke daneben als Vorschlag, auf Wunsch bis zwei Minuten entfernt | Implementiert | anchor.py beside, suggest | Rückmeldung eines Testers vom 27.12.2026 | – |
| Langfassung (Composite): zusätzliche Szenen ansehen und auswählen, schon vorhandene erkennen, Zeiten im Schnittbericht | Implementiert | longcut.py known, listed, clip, build; cutreport.py build; web/app.js sceneBox; --long-cut --list --pick; Test: tests/test_langfassung.py | Rückmeldung eines Testers vom 29.12.2026 | – |
| Film im Editor schließen und später mit allen Änderungen weiter bearbeiten | Implementiert | webapp.py aside, _leave, _back; Test: tests/test_schliessen.py | Lesezeichen und Rückgängig bleiben | – |
| „Hier stimmt’s nicht“: rund um die Abspielstelle neu messen, bis zu drei Lagen mit Anfang und Ende vorschlagen | Implementiert | spot.py look, of_project; webapp.py spot_find; web/app.js openSpot, fillAnchor; --spot; Test: tests/test_stelle.py | Geräusche, Sprechrhythmus und Bild. An 140 absichtlich verschobenen Stellen in 10 Filmen ohne Bild: richtige Lage zu 85 % auf Platz 1, zu 94 % unter den ersten drei. Sind Musik und Geräusche eigens angelegt, zählen sie kaum | – |
| Hilfe um „Freier Editor“ und „Werkzeuge“ erweitert, jedes Ziel geprüft | Implementiert | web/app.js HELP, test_einstieg | 16 neue Antworten | – |
| Werkzeuge: Favoriten oben im Menü, dieselbe Datei oder das letzte Ergebnis im nächsten Werkzeug | Implementiert | web/app.js drawFavs, offerFiles | Im Browser geprüft | – |
| Stille Stellen einer Tonspur finden | Implementiert | findtools.py silent, test_finden | – | – |
| Lesetempo von Untertiteln prüfen und Zeilen länger zeigen | Implementiert | findtools.py pace, test_finden | Nur, soweit vor der nächsten Zeile Platz ist | – |
| Szene nach einem Standbild oder Bildschirmfoto finden | Implementiert | findtools.py scene, test_finden | An fünf Filmen mit verändertem Ausschnitt und Kontrast auf die Sekunde richtig, 6 bis 36 s je Film | – |
| Kleine Fassung eines Films fürs Handy | Implementiert | findtools.py phone, test_finden | – | – |
| Reihenfolge, Auswahl und Standard der Spuren für künftige Filme merken | Implementiert | web/app.js applyOrder | Erkannt an Art, Sprache und Kennzeichen | – |
| Tempofehler erkennen, den regelmäßige Rücksprünge verdecken | Implementiert | align.py _hidden_tempo, test_nacharbeit | Projektdatei eines Testers vom 27.12.2026: 0,064 % daneben, dafür über hundert winzige Schnitte. Rechnerisch bleibt ein Drittel. In 30 weiteren Projekten schlägt die Regel nicht an | – |
| Original ohne Stimme im Editor und bei „Andere Stelle suchen“, bei kurzen Stücken als Vorschlag | Implementiert | web/app.js timeline, fillAnchor | Bis 5 s gilt es als Vorschlag, eingesetzt wird es nie von selbst | – |
| Was DubSplice von selbst beginnt (Prüfsatz, Stichprobe, neue Filme), macht Platz, sobald jemand etwas startet | Implementiert | webapp.py _make_room, _alone; Test: test_nacharbeit | Von selbst beginnt erst etwas, wenn eine halbe Stunde niemand geklickt hat | – |
| Freier Editor: Stück in Schleife, Kanten rasten in Sprechpausen ein, Wiederholen | Implementiert | web/app.js, webapp.py pauses, undo; control.py calm_spots; Test: test_nacharbeit | Mit Alt rastet nichts ein | – |
| Kontrolle: letzte Entscheidung an allen gleichartigen Stellen wiederholen | Implementiert | web/app.js asBefore, repeatAt | Im Browser an fünf doppelten Sätzen geprüft | – |
| Notizen an Stellen, sie gehen mit „Projekt zum Einschicken“ mit | Implementiert | web/app.js placeNote, webapp.py _notes, sharing.py clean; Test: test_nacharbeit | Dateinamen darin werden unkenntlich gemacht | – |
| Zwischendateien verschwinden auch nach einem Abbruch unter Windows | Implementiert | ff.py workdir; Test: test_tonwerkzeuge | Gilt jetzt für alle Werkzeuge und das Paket fürs Tonstudio | – |
| Doppelte Sätze auch lösen, wenn das Original an der Stelle spricht | Implementiert | control.py no_repeat hush; cutlist.py no_double; Test: tests/test_nacharbeit.py | Höchstens 3 s, das Original läuft ohne Stimme. An fünf Filmen verglichen: 7 Stellen mehr gelöst, keine fehlenden oder versetzten Sätze dazu | – |
| Winzige Schnitte weglassen, die niemand hört | Implementiert | edits.py fewer_cuts; Test: tests/test_nacharbeit.py | Bis 6 ms, größter Fehler 3 ms. An fünf Filmen verglichen: 72 Schnitte weniger | – |
| Gleiche Meldungen an einer Stelle zusammenfassen | Implementiert | control.py fewer; webapp.py; Test: tests/test_nacharbeit.py | An einem schwierigen Film 22 statt 43 Fragen | – |
| Liste, wo die Synchronfassung fehlt, mit Dialog ja oder nein | Implementiert | resultlist.py missing, --missing; Test: tests/test_ergebnisse.py | Beim fertigen Film unter „Berichte“ | – |
| Zwei Ergebnisse desselben Films vergleichen und nur die Unterschiede hören | Implementiert | resultlist.py, --compare-results; Test: tests/test_ergebnisse.py | – | – |
| Übungsfilm für den ersten Versuch | Implementiert | practice.py; Test: tests/test_nacharbeit.py | Gezeichnet, zwei Minuten, drei Fehler | – |
| Drei Kostproben vor dem Start | Implementiert | web/app.js clip-three | Bei 20, 50 und 80 Prozent des Films | – |
| Lautstärkekurve im freien Editor | Implementiert | dynamics.py clean_points, own_gain; clearsound.py mix; Test: tests/test_nacharbeit.py | Am geschriebenen Film nachgemessen | – |
| Nur Untertitel an einen Film anpassen, ohne Ton zu schreiben | Implementiert | subsmove.py; Werkzeug „Untertitel aus einer anderen Fassung“; Test: tests/test_ergebnisse.py NurUntertitel | Wunsch eines Nutzers vom 28.12.2026. Text, Blu-ray und DVD. Nur eine SRT-Datei ohne den anderen Film: weiter mit „Untertitel anpassen“ | – |
| Untertitel einer ganzen Staffel an einen anderen Schnitt anpassen | Implementiert | subsmove.py season; season.py pair; Test: tests/test_ergebnisse.py | Zuordnung nach Folgennummer. Am Übungsfilm geprüft, noch an keiner echten Staffel | – |
| Eigene Tastenkürzel im freien Editor | Implementiert | web/app.js KEYS, keyBox | Gemerkt im Browser. Pfeile und Strg Z bleiben fest | – |
| Sammelbericht für Tester in einer Datei | Implementiert | sharing.py bundle, --tester-report; Test: tests/test_ergebnisse.py Sammelbericht | Ohne Namen, Ton und Bild | – |
| Untertitel des Originals als Hilfe beim Suchen der richtigen Stelle | Implementiert | meaning.py find cues; anchor.py suggest; Test: tests/test_bedeutung.py | Nur als zusätzlicher Vorschlag, entschieden wird nichts von selbst. Braucht englische Text-Untertitel im Original | – |
| Wechsel in Sprache nur fragen, wenn zwei Messungen es bestätigen | Implementiert | webapp.py _review_view; Test: tests/test_nacharbeit.py | In vier Projekten von Testern blieb die Stelle 43 von 43 Mal, wie sie war. In einem davon jetzt 35 statt 87 Fragen | – |
| Kleine Überschneidung ersetzt nicht mehr das ganze Stück durch das Original | Implementiert | checks.py find_checks, „Doppelt verwendet“; Test: tests/test_pruefen.py DoppeltVerwendet | Vorher fielen für 0,6 s bis zu 45 s passender Ton weg. Es entscheiden die Geräusche: Bestätigen sie das Stück, bleibt es, bestätigen sie die Lage des Nachbarn, rückt es dorthin, sonst kommt das Original | hoch |
| Lautstärkesprung zwischen zwei langen Stücken derselben Tonspur nicht mehr fragen | Implementiert | webapp.py _review_view; Test: tests/test_nacharbeit.py | Angeglichen wird dort nichts: Beide Seiten haben denselben Pegel, die Fassung ist so gemischt | – |
| Note aufteilen: Anpassung und Quelle | Implementiert | doctor.py two_sides; Test: tests/test_doctor.py | Die Gesamtnote bleibt, damit alte und neue Filme vergleichbar sind | – |
| Fertige Filme finden, in denen eine frühere Version Synchronton weggelassen hat, und ihn ohne neue Analyse zurückholen | Implementiert | moretools.py thrown, restore, review; advice.py again; Test: tests/test_letzteideen.py | Werkzeug „Fertige Filme nachprüfen“. Der neue Film liegt daneben. Eigene Entscheidungen bleiben | hoch |
| Nach dem Neurechnen von selbst zeigen, was anders ist | Implementiert | resultlist.py since; store.py add_history; web/app.js sinceBox; Test: tests/test_ergebnisse.py SeitDemLetztenMal | Verglichen wird mit dem überschriebenen Schnittplan oder dem jüngsten Ergebnis aus denselben Dateien | – |
| Antworten aus Projekten auswerten: falsche Vorschläge und unnötige Fragen | Implementiert | moretools.py answers, lessons; Test: tests/test_letzteideen.py | Auch für eingeschickte Projekte. Dasselbe Projekt zählt nur einmal | – |
| Ein Befehl rechnet bekannte Filme alt gegen neu und meldet nur Verschlechterungen | Implementiert | tools/vergleich.py; Test: tests/test_ergebnisse.py AltGegenNeu | Für die Entwicklung. Der Prüfsatz im Programm vergleicht dagegen mit dem ersten Lauf | – |
| Fehlende Quellen wiederfinden, auch umbenannt, und sagen, welches Laufwerk angeschlossen werden muss | Implementiert | shelf.py missing, refind; tidyname.py drive, found; --find-moved, --missing-sources; Test: tests/test_verlauf.py | Erkannt an der Größe auf das Byte, bei der Referenz auch an der Länge | hoch |
| In der Zeitleiste zeigen, wo gemeinsame Geräusche den Ton bestätigen und wo nicht | Implementiert | webapp.py proof; web/app.js drawProof; Test: tests/test_nacharbeit.py | An einem ganzen Film blieben 24 Stellen mit zusammen 12 von 94 Minuten anzuhören | hoch |
| Fehlt der Fassung nur ein Augenblick, eine kurze Pause statt sekundenlang Original | Implementiert | cutlist.py _hold; Test: tests/test_sync.py | Bis 0,6 s. Die Pause liegt in der nächsten Sprechpause, höchstens 2,5 s neben dem Schnitt | – |
| Ton, der innerhalb eines langen Stücks wegläuft, nachträglich aufspüren | Nicht implementiert | – | Bewusst nicht: In sechs ganzen Filmen gab es nur drei kurze Stellen. Die vorhandenen Prüfungen reichen | nein |
| Zweiter Zeuge für die Lage: das Bild, wo nur gesprochen wird | Implementiert | evidence.py pictures; Test: tests/test_belege.py | Zählt nur, wenn es den Geräuschen anderswo zu 85 % recht gibt. An vier ganzen Filmen sind so 90 bis 96 % belegt, es bleiben 4 bis 9 Minuten zum Anhören | hoch |
| Belege beim fertigen Film und im Bericht, für ältere Filme nachmessbar | Implementiert | evidence.py of_project; webapp.py proof_start; report.py; --evidence; Test: tests/test_belege.py | Braucht beide Quellen | hoch |
| Die Kontrolle stellt Belegtes zurück und legt lange Stellen ohne Beleg vor | Implementiert | webapp.py _review_view; Test: tests/test_nacharbeit.py | Der Beleg muss in beiden Stücken am Schnitt liegen, nicht nur beim Nachbarn | – |
| Belege im Sammelbericht für Tester | Implementiert | sharing.py bundle; Test: tests/test_ergebnisse.py Sammelbericht | Auch ohne die Filme zu sehen | – |
| Sätze nach ihrer Bedeutung als weiterer Beleg | Nicht implementiert | – | Gemessen: bestätigt 7 von 24 offenen Stellen und fiel bei 72 falschen nie herein, braucht aber 3 s je Stelle. Das Bild schließt dieselben Lücken in wenigen Sekunden | nein |
| Untertitel mit DeepSeek übersetzen, mit eigenem Schlüssel | Implementiert | translate.py _deepseek; webapp.py _translator; Test: tests/test_kleinteile.py DeepSeek | Freiwillig, sonst wird auf dem eigenen Rechner übersetzt. Hinaus geht nur der Dialogtext. Gegen eine Nachbildung geprüft, nicht mit einem echten Schlüssel | – |
| Mitschrift und Bedeutung auch mit AMD- und Intel-Grafikkarten | Implementiert | speech.py full_model; Test: tests/test_bedeutung.py | Meldung eines Nutzers vom 28.12.2026. Rechnet dann auf dem Prozessor | hoch |
| Nach „Langfassung“: Name der neuen Datei, abspielen, Schnittbericht | Implementiert | longcut.py told; webapp.py made_open; web/app.js | Wunsch desselben Nutzers | – |
| Direkt zum Film bei OFDb | Implementiert | poster.py ofdb_number; Test: tests/test_namen.py | Die Nummer kommt aus Wikidata. Die Suchseite von OFDb ist laut deren robots.txt nichts für Programme | – |
| Vor „Langfassung“ sehen, wie das Bild angepasst wird, und selbst wählen: wie der Film, ganzes Bild, Fläche füllen | Implementiert | longcut.py preview, _place; web/app.js fitBox; --long-cut --fit; Test: tests/test_langfassung.py | Wunsch eines Nutzers vom 28.12.2026. Daneben das Bild im Film davor und die Quelle | – |
| Fertiger Film: Übersicht, wie viel vom Synchronton verwendet wurde, übrige Szenen gleich ansehen und einsetzen | Implementiert | cutreport.py used; webapp.py dub_used; web/app.js usedBox; Test: tests/test_langfassung.py test_wie_viel_verwendet | Wunsch eines Testers vom 30.12.2026. Ränder wie Logo und Abspann zählen getrennt | – |
| Langfassung ohne doppelte Bilder an den Übergängen: Stelle, Anfang und Ende gemeinsam am Bild bestimmt | Implementiert | longcut.py seam, stretch, side, refine; Test: tests/test_langfassung.py test_kanten_gemeinsam_am_bild, test_nur_der_ton_ist_anders | Rückmeldung eines Testers vom 30.12.2026. 114 von 131 nachgestellten Kanten bildgenau, vorher 42 | – |
| Szenen, die der Film spiegelverkehrt schon zeigt, nicht noch einmal einsetzen | Implementiert | longcut.py known; Test: tests/test_langfassung.py test_gespiegelte_szene_ist_nicht_neu | Rückmeldung desselben Testers | – |
| Übergänge der Lang- und Kurzfassung und bei Werbung bildweise nachstellen, mit Bildern davor und danach und Abspielen | Implementiert | longcut.py seam_look, seam_clip, shifted; web/app.js seamBox; --shift, --exact; Test: tests/test_langfassung.py test_szenen_aussuchen, test_kurzfassung_mit_auswahl | Wunsch eines Testers vom 30.12.2026 | – |
| Fertigen Film mit einem Klick im Editor öffnen, ohne Umweg über „Neuer Film“ | Implementiert | web/app.js intoEditor; Test: tests/test_einstieg.py test_fertiger_film_oeffnet_den_editor | Rückmeldung eines Testers vom 30.12.2026 | – |
| Strecken umlegen, deren Bild klar an eine andere Stelle gehört, wenn die Geräusche nicht dagegen sprechen | Implementiert | picturemove.py; pipeline.py; Test: tests/test_bildlage.py | Rückmeldung eines Testers vom 30.12.2026. An 29 Schnittplänen geprüft, 26 bleiben unverändert | – |
| Weitere Originalspuren der Datei als Zeugen beim Nachmessen | Implementiert | remeasure.py settle, between; pipeline.py _witnesses; Test: tests/test_nachmessen.py test_andere_originalspur_als_zeuge | Am schwierigsten Testfilm 89 statt 68 % auf 0,1 s genau | – |
| Kein künstliches Rauschen, wo die Synchronfassung keines hat | Implementiert | match.py learn; Test: tests/test_tonwerkzeuge.py | Rückmeldung eines Testers vom 30.12.2026 | – |
| Dialog unter Musik und Lärm für Untertitel nachlesen | Implementiert | transcript.py missed; gapsubs.py, cutlist.py; Test: tests/test_langfassung.py test_dialog_unter_laerm_wird_nachgelesen | Rückmeldung eines Testers vom 30.12.2026. An sieben Filmen mit echten Untertiteln verglichen | – |
| Fertiger Film nennt Szenen im Original und bietet Untertitel dafür direkt an | Implementiert | gapsubs.py wanted; webapp.py dub_used; web/app.js usedBox; Test: tests/test_langfassung.py test_untertitel_anbieten | Ein Tester wünschte sich die Funktion, die es schon gab, er hatte sie nicht gefunden | – |
| Langfassung als Projekt für DaVinci Resolve, Premiere Pro und Shotcut | Implementiert | longproject.py; studio.py xmeml, shotcut; web/app.js sceneBox; --long-cut --project; Test: tests/test_langfassung.py test_als_projekt_fuers_schnittprogramm | Wunsch eines Testers vom 30.12.2026. Mit der Technik von Shotcut ausgegeben und verglichen, das Öffnen in Resolve und Premiere ist nicht geprüft | – |
| Kurzfassung: jede Stelle vorher ansehen und auswählen | Implementiert | longcut.py short_list, shorten; web/app.js sceneBox; --short-cut --list --pick; Test: tests/test_langfassung.py test_kurzfassung_mit_auswahl | Wunsch desselben Testers | – |
| Zeitleiste folgt beim Ziehen und Schieben ohne Nachhängen, Wellen und Bilder im Voraus geladen | Implementiert | web/app.js ride, load, reel; webapp.py lane | Im Browser gemessen: 60 Bilder je Sekunde, keins ohne Welle | – |
| Splitscreen im Editor: beide Fassungen nebeneinander, Standbild und fortlaufend | Implementiert | clearsound.py play, split_still; webapp.py play, frame; web/app.js splitBtn; Test: tests/test_kleinteile.py test_splitscreen | Wunsch eines Testers vom 30.12.2026. Mit einer zweiten Synchronfassung im selben Film geht es noch nicht | – |
| Bedienleiste und Tasten im eigenen Fenster und im Vollbild | Implementiert | web/app.js screenBar, screenCtl | Wunsch eines Testers vom 30.12.2026. Im Browser geprüft | – |
| Texterkennung unter Windows ohne tesseract | Implementiert | ocr.py _winrt, _windows; Test: tests/test_untertitel.py WindowsLesen | Nutzt die Texterkennung von Windows im eigenen Prozess, über PyWinRT. Auf Windows x64 und ARM bei GitHub geprüft. Sie liest Sprachen, die in Windows eingerichtet sind | hoch |
| Freier Editor: Änderungen sofort sichtbar und hörbar, Prüfung der Sätze danach | Implementiert | webapp.py recheck, _anchor_done; web/app.js edited, checkLater; Test: tests/test_begutachten.py | Rückmeldung eines Testers vom 28.12.2026. An einem Film mit 453 Stücken dauerte eine Änderung 0,9 s, jetzt rund 0,03 s | – |
| Ton im Stück mit der Maus ziehen, die Welle läuft mit, Mausrad vergrößert, ganzer Film als Leiste, ganze Spuren zum Vergleich | Implementiert | web/app.js timeline; edits.py slip, roll; webapp.py play; Test: tests/test_begutachten.py | Wie im früheren Programmfenster. An einem echten Film durchgespielt | – |
| Handarbeit übersteht einen Absturz | Implementiert | webapp.py _resume, _keep_work; store.py keep_work; Test: tests/test_begutachten.py | Gemerkt werden die letzten zehn Kontrollen, ohne Dateinamen | – |
| Verdeckter Tempofehler: zweite Prüfung direkt am Ton, dann Analyse mit richtigem Tempo | Implementiert | align.py _hidden_tempo; track.py points; pipeline.py _sawtooth; Test: tests/test_nacharbeit.py | Projekt eines Testers mit 154 Schnitten: 0,64 ms je Sekunde, in 3.4 übersehen. Nachgebaut mit bekannter Lage: 92 zu 37 Stücke, Abweichung im Mittel 12,8 zu 2,5 ms. In 58 Projekten schlägt sie bei zwei Filmen an, beide zu Recht | – |
| Ansicht „Einfach“ oder „Profi“, beim ersten Start gewählt und jederzeit umschaltbar | Implementiert | web/app.js setView, needPro; web/index.html; Test: tests/test_einstieg.py | Rückmeldung eines Testers vom 28.12.2026: Gefahr der Überladung. Wer DubSplice schon kennt, behält „Profi“ | – |
| Originaltext zu übersetzten Forced-Untertiteln als eigene SRT neben dem Film | Implementiert | output.py write_said; gapsubs.py, pipeline.py; Test: tests/test_langfassung.py | Wunsch eines Testers vom 28.12.2026, um selbst zu übersetzen | – |
| Scrollbalken im freien Editor | Implementiert | web/app.js timeline | Rückmeldung aus dem Forum vom 28.12.2026. Das helle Feld auf der Filmleiste | – |
| Windows: echtes ffmpeg statt des Zwischenprogramms von Chocolatey und Scoop starten | Implementiert | ff.py behind; Test: tests/test_begutachten.py | Nach einem Abbruch lief das echte ffmpeg manchmal weiter, und der Zwischenordner blieb liegen. Am 28.12.2026 auf Windows gemessen | – |
| „Neuer Film“ in nummerierten Schritten, von selbst grün, sobald etwas gemacht ist | Implementiert | web/index.html; web/app.js drawStages; Test: tests/test_einstieg.py | Wunsch vom 28.12.2026. Nur Schritt 1 ist Pflicht, unberührte Schritte bleiben grau | – |
| Einstellungen zugeklappt mit Zusammenfassung, Abweichungen vom Standard gekennzeichnet | Implementiert | web/app.js openSet, drawUsual | Für die meisten Filme passt alles, wie es ist | – |
| Profil „Standard“, Vorlagen ohne Reste der vorigen | Implementiert | web/app.js useProfile | Vorher sammelte sich beim Durchklicken an, was eine Vorlage nicht festlegt | – |
| Film erst mit „Übernehmen“ merken, nicht schon beim Nachsehen | Implementiert | webapp.py name_keep; Test: tests/test_namen.py | Ein Klick in der Trefferliste ordnete die Dateien sonst dem falschen Film zu | – |
| Schnelltest abbrechen, Warnung neben „Film erstellen“ | Implementiert | web/app.js pairShow, drawStages; webapp.py pair_start; Test: tests/test_namen.py | Er beginnt nur auf Knopfdruck und weicht allem, was jemand danach startet | – |
| Beide Fassungen auf einmal hineinziehen, Rollen werden vorgeschlagen | Implementiert | techinfo.py roles; web/app.js dropBoth; Test: tests/test_spuren.py | Sprache entscheidet vor Aufnahmeart und Auflösung. Ohne Anhaltspunkt sagt die Seite das | – |
| Vor dem Start melden: gleicher Name am Ziel, zu wenig Platz | Implementiert | webapp.py _target; pipeline.py room; Test: tests/test_verlauf.py | Bisher fiel beides erst nach dem Start auf | – |
| Dauer schätzen ohne Wartezeit, Projekte getrennt | Implementiert | store.py pace; Test: tests/test_verlauf.py | Eine offene Kontrolle zählte als Rechenzeit | – |
| Editor nach dem Vorbild von DubSync 2.1: Ergebnis in Farben, Sicherheit, alle Spuren untereinander, Übergänge am Stück | Implementiert | web/app.js timeline; webapp.py _loud; Test: tests/test_einstieg.py | Tester kamen mit dem bisherigen Editor nicht zurecht. Öffnet sich von selbst, „Schritt für Schritt“ bleibt wählbar | – |
| Untertitel im Editor: was an den Originalstellen gesagt wird, übersetzt | Implementiert | captions.py; web/app.js capsGo; Test: tests/test_nacharbeit.py | Wunsch aus dem Forum vom 28.12.2026. Nimmt Text-Untertitel der Referenz, sonst eine Mitschrift. Erst auf Knopfdruck, danach gemerkt | – |
| Andere Wahl an einer unsicheren Stelle ändert nur diese Stelle | Implementiert | edits.py only_there; Test: tests/test_nacharbeit.py | Vorher entstand der ganze Schnittplan neu, spätere Verbesserungen gingen verloren | – |
| Werkzeuge im Editor: Schere, Kleben, Verschieben, Fade, auf Tasten | Implementiert | edits.py with_splits, join; web/app.js TOOLS; Test: tests/test_nacharbeit.py | Rückmeldung eines Testers vom 28.12.2026, Vorbild Nuendo. Teilen ändert den Ton erst, wenn jemand ein Teilstück bearbeitet | – |
| Pegelanzeige im Editor, links und rechts, mit Spitzenwert | Implementiert | web/app.js vuMeter; clearsound.py PREVIEW; Test: tests/test_eigene.py | Zeigt die Spur, die gerade zu hören ist. Der leisere Ton der Vorschau ist herausgerechnet, mit ffmpeg verglichen | – |
| Stellen zeigen, an denen sich Ton und Bild widersprechen, und je Stück wählen, wonach sich die neue Spur richtet | Implementiert | apart.py; pipeline.py _evidence; webapp.py edit follow; web/app.js apartBox; --follow-picture; Test: tests/test_bild.py test_ton_und_bild_widersprechen_sich | Welche der beiden Dateien recht hat, entscheidet der Mensch | – |
| Bei einem Widerspruch zwischen Ton und Bild die Bilder beider Dateien um einen deutlichen Schlag zeigen | Implementiert | apart.py strikes; webapp.py strike; web/app.js strikeBox; Test: tests/test_eigene.py test_wer_hat_recht_zeigt_beide_bilder | Eine automatische Empfehlung lag im Versuch nicht über dem Zufall und ist deshalb nicht dabei | – |
| Vor dem Auftrag warnen, wenn in einer der beiden Dateien der Ton nicht zum eigenen Bild passt | Implementiert | apart.py glance; align.py check_pair; Test: tests/test_bild.py test_stichprobe_vor_dem_auftrag | Bis zu 14 Stellen, 4 bis 12 s länger. Ein überall gleicher Abstand zählt nicht, den gleicht die Analyse aus | – |
| Im Editor den Stand vor der letzten Änderung anhören, solange eine Taste gedrückt ist | Implementiert | webapp.py _before; web/app.js wasOn; Test: tests/test_eigene.py test_vorher_anhoeren | Mehrere kleine Schritte am selben Stück zählen als eine Änderung | – |
| Ungewöhnliches Tempo erkennen, auch schon im Schnelltest | Implementiert | oddtempo.py; align.py _odd_tempo, check_pair; Test: tests/test_bild.py UngewoehnlichesTempo | Nur wenn keine bekannte Stufe passt. Braucht Bild in beiden Dateien, der Schnelltest dauert dann länger | – |
| DTS-HD MA, TTA, APE und WavPack bleiben bei „automatisch“ verlustfrei (FLAC) | Implementiert | output.py resolve_format; Test: tests/test_kleinteile.py Tonformat | Bisher wurde nur der DTS-Kern geschrieben | – |
| Vorhandene Forced-Untertitel um die Zeilen für Originalstellen ergänzen, auch wenn sie als Bilder vorliegen | Implementiert | gapsubs.py _marked, _there, wanted; Test: tests/test_langfassung.py test_vorhandene_forced_untertitel_ergaenzen | Bilder liest die Texterkennung, einzelne Buchstaben können falsch sein. Die Bildspur im Film bleibt unverändert | – |
| Versteckte Untertitel amerikanischer DVDs und Sendungen (Closed Captions, CEA-608) für Originalstellen nutzen | Implementiert | ccaption.py; gapsubs.py _make; Test: tests/test_ccaption.py | An zwei echten DVDs geprüft, Zeiten höchstens 0,35 s neben den Stimmen. Nur Englisch. Steht alles in Großbuchstaben, werden Namen klein geschrieben. Nach neuem Kodieren des Bildes sind sie weg | – |
| MK3D, ASF, MXF, QT, DivX, EVO, RealMedia, DV und DVR-MS als Quelle | Implementiert | webapp.py MEDIA, season.py MEDIA_EXT; Test: tests/test_kleinteile.py Tonformat | An 25 kurzen Beispieldateien aus der Sammlung von ffmpeg geprüft: Bei allen unbeschädigten kommt das Bild unverändert in die MKV, auch WMV3, VC-1, DivX und RealVideo. MK3D und QT ohne Beispiel | – |
| Sagen, wenn dem Film ganze Szenen der anderen Fassung fehlen | Implementiert | longcut.py absent; diagnose.py; web/app.js usedBox; Test: tests/test_langfassung.py test_abspann_ist_keine_szene | Ab 20 s, ohne Vorspann, Abspann und schon vorhandene Szenen. Werbung lässt sich nicht sicher unterscheiden, darauf weist der Text hin | – |
| Langfassung schlägt einen langsamer laufenden Abspann nicht mehr als Szene vor | Implementiert | longcut.py credits; Test: tests/test_langfassung.py test_abspann_ist_keine_szene | Von Hand lässt er sich weiterhin wählen | – |
| Benoten des fertigen Films beschleunigt, mit gleichen Noten | Implementiert | doctor.py check, matrix; Test: tests/test_doctor.py | Am meisten bringt es bei drei und mehr Tonspuren | – |
| Schnelltest sagt zuerst, wenn beide Fassungen gleich geschnitten sind, mit dem Versatz | Implementiert | align.py fits, _one_shift; Test: tests/test_sync.py Prognose | Nur wenn 60 % des Films belegt sind und der Versatz höchstens 0,2 s schwankt | – |
| Keine Spur als Standard markieren, beim Erstellen und beim Ordnen ganzer Ordner | Implementiert | output.py without_default; tracksort.py; --no-default; Test: tests/test_spuren.py, tests/test_spurenordnen.py | Dann gilt die Einstellung des Players | – |
| Tonspur als Originalsprache kennzeichnen | Implementiert | output.py FLAG_NAMES; Ausrufezeichen bei --tracks; Test: tests/test_spuren.py | Nur von Hand: Ob die Referenz die Originalsprache hat, weiß DubSplice nicht sicher | – |
| Aufgeblasenes 5.1 erkennen, das in Wahrheit Mono ist | Implementiert | quality.py _alike; Test: tests/test_bewerten.py Aufgeblasen | Nur ein Hinweis, die Note ändert sich nicht | – |
| Gestaltete Untertitel (ASS) der anderen Fassung samt Schriften übertragen | Implementiert | styled.py; adjsubs.py carry; output.py _mux; --plain-subs; Test: tests/test_untertitel.py Gestaltet | An gebauten Dateien geprüft, noch nicht an einem echten Film. Beginnt eine Zeile mitten in einem Schnitt, entfällt ihre Bewegung | – |
| TrueHD unverändert übernehmen, wenn nichts zu schneiden ist | Implementiert | output.py _entry, copy_packets; Test: tests/test_sync.py test_truehd_wird_kopiert | An einer echten Datei bitgenau gleich. Mit Atmos noch nicht geprüft | – |
| Den nächstgelegenen Schnitt mit einer Taste an die Abspielstelle holen | Implementiert | web/app.js fetchCut; webapp.py move | Taste I, änderbar. Nur ein Schnitt, der gerade zu sehen ist, und so weit der Ton reicht. Sonst steht da, warum nicht | – |
| Im Editor mit halbem Tempo abspielen | Implementiert | web/app.js slowly | Taste J, änderbar. Am Film ändert sich nichts | – |
| Neue Spur beim fertigen Film mit einem Klick so laut wie das Original machen | Implementiert | moretools.py level; web/app.js usedBox; --match-level; Test: tests/test_letzteideen.py GleichLaut | Schreibt aus den Quellen neu, der bisherige Film bleibt | – |
| Neujahrsgruß am 1. Januar beim ersten Öffnen | Implementiert | web/app.js newYear | Einmal im Jahr, 8 s, jeder Klick beendet ihn. Ohne Ton, ruhig bei „Bewegung reduzieren“ | – |
| Untertitel aus dem Videotext von TV-Aufnahmen | Implementiert | teletext.py; output.py extract_sub_track; Test: tests/test_teletext.py | Eigener Leser, weil ffmpeg meist keinen hat. Zeichen und Zeiten an einer echten Aufnahme geprüft, Untertitelseiten nur an einer selbst gebauten Sendung: Die echte hatte keine | – |
| Spurnamen, Sprachen und Kennzeichen direkt im Kopf der MKV ändern | Implementiert | mkvhead.py; tracksort.py _in_place; Test: tests/test_mkvhead.py | Nur beim Ersetzen und wenn sonst nichts zu ändern ist. Geht bei 107 von 116 geprüften Dateien, je 0,3 s. Alter Kopf gesichert, danach nachgeprüft | – |
| Ein Wort in der ganzen Synchronfassung suchen und einsetzen | Implementiert | saidwhere.py; webapp.py anchor_say; web/app.js findSaid; Test: tests/test_saidwhere.py | Im Dialog „Andere Stelle suchen“. Beim ersten Mal wird der Ton mitgeschrieben | – |
| Starke Pegelsprünge innerhalb der Synchronspur zum Anhören zeigen | Implementiert | steps.py; cutlist.py _control; web/app.js; Test: tests/test_steps.py | Nur ein Vorschlag, denn oft ist es so gemischt | – |
| Langfassung und Schnitt bei DVD-Bild (MPEG-2) ohne ganzes Neukodieren | Implementiert | smartcut.py _closed; Test: tests/test_langfassung.py test_bild_bleibt_unveraendert | Nicht bei verkämmtem Bild und NTSC mit 3:2-Pulldown. Im Fernseher noch nicht geprüft | – |
| Titel und Einblendungen der Synchronfassung ins Bild übernehmen, je Stelle mit beiden Bildern zur Wahl | Implementiert | longcut.py title_list, titles; web/app.js titleBox; --titles; Test: tests/test_langfassung.py test_titel_uebernehmen | Nur wo beide dieselbe Szene zeigen. Das Bild stammt dort aus der Synchronfassung, bei einer Kassette sieht man das | – |
| Beim Vergleich zweier Spuren auf kräftiges Entrauschen hinweisen | Implementiert | quality.py _scrubbed; Test: tests/test_bewerten.py Entrauscht | Ohne Punktabzug. An 24 Filmen mit künstlich entrauschten Kopien gemessen | – |
| Technischer Vergleich nennt, womit das Bild kodiert wurde, und lässt sich als Text kopieren | Implementiert | techinfo.py made_with; web/app.js; Test: tests/test_techinfo.py | x264 und x265 mit Einstellung, Xvid und DivX nur dem Namen nach | – |
| Liegengebliebene Zwischendateien nach einem Absturz beim Start wegräumen | Implementiert | ff.py sweep; Test: tests/test_kleinteile.py | Nur eigene, an denen sich seit sieben Tagen nichts tat | – |
| Unabhängige Schritte laufen nebeneinander | Implementiert | ahead.py; pipeline.py; doctor.py; Test: tests/test_ahead.py | Schnittplan, Protokoll und Note bleiben gleich | – |
| Gespeicherte Filme sofort im Editor öffnen | Implementiert | cache.py sound, worked_out; pipeline.py _ready_later; Test: tests/test_oeffnen.py | Ab dem zweiten Öffnen, oder gleich nach einer neuen Analyse. Hebt höchstens 2 GB Prüfton auf | – |
| Projektdatei, Bericht und Hörproben je Film im Unterordner „DubSplice“, ältere Filme auf Knopfdruck umräumen | Implementiert | projectfile.py; cleanup.py group; --group-folder; Test: tests/test_unterordner.py | Untertitel bleiben beim Film, sonst fände der Player sie nicht | – |
| Folgen einer Serie benennen: Folgentitel, auf Wunsch Ordner „Serie (Jahr)/Season 01“, fertige Folgen samt Projekt | Implementiert | seriesname.py; tidyname.py _episode, rename; --tidy-folder --seasons; Test: tests/test_serienname.py | TMDB auf Deutsch mit Schlüssel, sonst TVmaze, Wikipedia | – |
| Blu-ray-Abbilder (ISO) lesen, ohne sie einzuhängen | Implementiert | udf.py; bluray.py; Test: tests/test_quellen.py Bluray | An einem Abbild mit UDF 2.50 und einem ganzen Film geprüft | – |
| Von einer DVD oder Blu-ray nur den Ton mit einem kleinen Vergleichsbild auslesen | Implementiert | small.py; --discs --small; Test: tests/test_quellen.py Bluray | Gibt genau denselben Schnittplan wie die ganze Datei. Taugt nur als Synchronfassung, darauf wird geachtet. Beim Auslesen braucht es vorübergehend den vollen Platz | – |
| Titel einer DVD oder Blu-ray vor dem Auslesen kurz ansehen, mit jeder Tonspur | Implementiert | dvd.py clip; web/app.js discPeek; Test: tests/test_quellen.py Bluray | Zwölf Sekunden von Anfang, Mitte oder Ende | – |
| Viele DVDs und Blu-rays auf einmal: Titel mit Bild, Laufzeit, Größe und Spuren zeigen, gewählte mit den gewünschten Ton- und Untertitelsprachen als MKV auslesen | Implementiert | discread.py; webapp.py discs_start; --discs; Test: tests/test_scheiben.py | Nur ohne Kopierschutz. An fünf DVDs und einer Blu-ray geprüft | – |
| „Begradigen und neu anpassen“ mit einem Knopf, im Editor und beim fertigen Film | Implementiert | webapp.py even_start; web/app.js paceBar; Test: tests/test_pace.py Knopf | Eigene Änderungen am alten Stand gehen dabei verloren, danach wird gefragt | – |
| Tempo, das von Szene zu Szene wechselt: am Bild messen, begradigen, Tonhöhe halten, Hinweis im fertigen Film | Implementiert | pace.py; warp.py by_picture, _stretched; diagnose.py; Test: tests/test_pace.py | Nur bei klar getrennten Stufen. An einem echten Film erprobt | – |
| Fertige Folgen einer Staffel als eine Karte mit allen Noten, von einer offenen Folge zur nächsten | Implementiert | webapp.py _season; web/app.js seasonCards; Test: tests/test_staffelkarte.py | Ab drei Folgen im selben Ordner | – |
| Ganze Staffel gleich benennen und in Staffelordner legen | Implementiert | series.py named, home; --season --names; Test: tests/test_staffel.py Benennen | Folgentitel aus dem Internet, nur wenn angekreuzt | – |
| Ganze Staffel von DVD, Blu-ray oder aus Dateien: Folgen am Ton zuordnen, in einem Zug auslesen, einreihen | Implementiert | series.py; webapp.py season_start; --season; Test: tests/test_staffel.py | An 22 Folgen auf 4 DVDs geprüft, an Blu-ray noch nicht. Folgen am Stück in einem einzigen Titel gehen nicht | – |
| Quellen fertiger Filme auf eine andere Platte auslagern, Projekte finden sie dort | Implementiert | offload.py; cleanup.py scan; tidyname.py last; --offload; Test: tests/test_auslagern.py | Gelöscht wird erst nach geprüfter Kopie. DVD-Ordner noch nicht | – |
| Installierte Version immer sichtbar neben dem Namen | Implementiert | web/index.html ver | Ein Klick zeigt die Neuerungen | – |
| Weitere Tonspuren der anzupassenden Datei: gleicher Schnitt samt Handarbeit, nachgerückt nur, wo sie in der Datei anders liegen | Implementiert | extratrack.py; pipeline.py _own_cuts, _own; Test: tests/test_weiterespuren.py | An echten DVDs mit solchen Sprüngen noch nicht geprüft | – |
| Zur Meldung aus dem Editor auf Wunsch einen kurzen Ausschnitt beider Dateien samt passendem Schnittplan | Implementiert | sample.py; webapp.py problem; --sample-spot; Test: tests/test_ausschnitt_melden.py | Ohne Titel und Namen, nur auf Wunsch | – |
| Im Editor Lücken mit der Maus oder einem Klick schließen | Implementiert | web/app.js pullCut, gapWays; webapp.py move; Test: tests/test_eigene.py test_luecke_schliessen | – | – |
| Im Editor mehrere Blöcke zusammen verschieben, auch nur ihren Ton | Implementiert | webapp.py edit move und slip; web/app.js group; Test: tests/test_eigene.py test_mehrere_bloecke_zusammen | – | – |
| Im Editor mehrere Blöcke wählen und ganz aus dem Film schneiden, Bild und Ton (Intro, Werbung) | Implementiert | cutout.py; webapp.py _take_out; web/app.js cutOut, pickMore; pipeline.py _cut_out; --cut-out; Test: tests/test_ausschnitt.py | Ohne Neukodieren, das Ende rückt auf ein Schlüsselbild. Untertitel und Kapitel gehen mit | – |
| Im Editor ein Teilstück löschen und Blöcke an eine andere Stelle ziehen | Implementiert | webapp.py edit move; web/app.js carryDraw, hushIt; Test: tests/test_eigene.py | Rückmeldung eines Testers vom 29.12.2026. Lautstärke und Blenden ziehen mit | – |
| Bild auf dem zweiten Bildschirm, ohne dass es im Editor doppelt läuft | Implementiert | web/app.js screenSeat, screenStill | Angehalten zeigt das Fenster das Standbild der Abspielstelle | – |
| Shotcut-Projekt mit einer einzigen Tonspur | Implementiert | studio.py one_track; Test: tests/test_studio.py | Wunsch eines Nutzers vom 29.12.2026. Liegt immer mit im Paket fürs Tonstudio | – |
| Statt eines Films gleich ein Projekt für das eigene Schnittprogramm, mit Prüfliste | Implementiert | pipeline.py _hand_over; studio.py PROGRAMS, paper; web/app.js setGoal, cutterCard; --cutter; Test: tests/test_schnittweg.py | Wunsch eines Nutzers vom 29.12.2026 | – |
| Fade mit eigenen Punkten auf der Kurve | Nicht implementiert | – | Wunsch eines Testers vom 29.12.2026, laut ihm nicht eilig | – |
| Fades an den Rändern einzelner Stücke | Implementiert | dynamics.py points; Test: tests/test_auftrag.py | Vorschau und fertiger Film nutzen dieselbe Kurve | – |
| Stücke am Rand dehnen und stauchen | Implementiert | ownclips.py stretched; webapp.py _own_clip; web/app.js TOOLS; Test: tests/test_eigene.py | Halbe bis doppelte Länge, die Tonhöhe bleibt, auch bei 5.1 | – |
| Stücke durch Wiederholen verlängern | Implementiert | ownclips.py repeat; Test: tests/test_eigene.py | Mit weichen Nähten | – |
| Zweite Ebene: kopieren, überlappen, Grundrauschen über Uncut-Szenen | Implementiert | ownclips.py Layer, quiet_place; assemble.py _own; Test: tests/test_eigene.py | Eigene Zeile im Editor. Im Paket fürs Tonstudio sind eigene Stücke noch nicht enthalten | – |
| Vergleichsmodus für Handarbeit: zeigt nur, wo der Vorschlag vom eigenen Dub abweicht, beide direkt nacheinander hören | Implementiert | compare.py own, --compare --own; web/app.js versusPlayer; Test: tests/test_rest.py | Unter „Prüfen“ und beim fertigen Film unter „Berichte“. Ohne Urteil, beide gleich laut nacheinander | – |
| Prüfliste als Marker, die das Schnittprogramm beim Öffnen des Projekts zeigt | Implementiert | studio.py checklist; Test: tests/test_studio.py | Nummeriert, Dringendes benannt, mit Hinweis, ohne Abgehaktes. Als gültige Projektdatei geprüft, in den Programmen selbst noch nicht angesehen | – |
| „Zu tun“, „Wenn du möchtest“ und „Datei“ nach Zweck gegliedert | Implementiert | web/app.js parts, group | Fünf Rubriken: „Zu tun“, „Verbessern“ (früher „Wenn du möchtest“), „Export“, „Berichte“, „Datei“. Am Rechner und schmal im Browser angesehen, hell und dunkel | – |
| Grafikkarte testen: rechnet sie wirklich, und richtig? | Implementiert | gputest.py, --gpu-test; Test: tests/test_senden.py | Mit dem Apple-Chip ausgeführt. Mit einer NVIDIA-Karte noch nicht, dafür braucht es einen Tester. AMD und Intel über Vulkan prüft er nicht | – |
| Einstellungen in Bereichen mit Übersicht und Suche | Implementiert | web/index.html .topic, web/app.js pickTopic | Wunsch vom 27.12.2026. Sieben Bereiche, je Bereich eine Seite | – |
| Filmangaben und Links bei fertigen Filmen einzeln ausblenden | Implementiert | webapp.py FILM_INFO; web/app.js hides; Test: tests/test_namen.py | Wunsch vom 27.12.2026, unter „Einstellungen“, „Filmdaten“ | – |
| Hinweis vor dem Start, wenn der Ton nicht zusammenpasst und nur das Bild zählt | Implementiert | align.py sound_weak, check_pair; Test: tests/test_sync.py | Im Schnelltest „Ist das derselbe Film?“ und mit --check-pair, unter 12 % übereinstimmender Stellen. An 17 fertigen Filmen gemessen: 18 bis 53 %, dort bleibt der Hinweis weg | – |
| Liste der gespiegelten Szenen im Bericht | Implementiert | diagnose.py, pipeline.py _turned | Unter „Gut zu wissen“ beim fertigen Film und im Bericht, mit anklickbaren Zeiten | – |
| Spiegelverkehrte Szenen beim Bildvergleich erkennen | Implementiert | video.py mirrored, unmirror | Am Beispielfilm fünf Einstellungen gefunden, an acht anderen Filmen kein Fehlalarm | – |
| Standbild statt Video beim Durchsehen der Schnitte beheben | Implementiert | web/app.js ask, watch | „Ansehen“ spielt beide Bilder nebeneinander mit dem neuen Ton. Vorher spielte „Anhören“ nur den Ton zu zwei festen Bildern | – |
| Freier Editor gut sichtbar: alles auf einer Zeitleiste nach und nach abarbeiten und verschieben | Implementiert | web/app.js drawReview | Seit 3.8.1 die einzige Ansicht der Kontrolle | – |
| Fehlerberichte direkt aus dem Programm schicken | Implementiert | reportsend.py, --send-report, tools/berichte.py | Empfänger ist ein privates GitHub-Repository. Jeder Testende hat einen eigenen Zugangscode, im Programm steht davon nichts | – |
| Wünsche direkt aus dem Programm einreichen | Implementiert | reportsend.py wish, --wish | Formular für alle mit Zugangscode, ohne technische Angaben | hoch |

## Teil B: Bisheriger Katalog


### Import und Dateiverwaltung

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| IMP-01 | Zwei Filmdateien importieren | Implementiert | pipeline.py Job, webapp.py inspect | – |
| IMP-02 | Mehrere Filmdateien importieren | Implementiert | pipeline.py _versions, _splice_second; Test: tests/test_dynamik.py | – |
| IMP-03 | Drag & Drop | Implementiert | web/app.js drop | Im Browser. Er verrät nur den Namen, DubSplice sucht die Datei in den üblichen Ordnern. |
| IMP-04 | Ordnerimport | Implementiert | library.py films, pair; season.py pair; dvd.py convert; Test: tests/test_ordner.py | – |
| IMP-05 | Watch Folder | Implementiert | library.py Watch, webapp.py _watch_loop; Test: tests/test_ordner.py | Im Browser. DubSplice muss dafür laufen |
| IMP-06 | Automatisches Pairing | Implementiert | library.py pair, likely; season.py pair; Test: tests/test_ordner.py | Jahr und Länge grenzen ein, der Ton entscheidet |
| IMP-07 | Dateiinformationen | Implementiert | ff.py probe, ff.py describe_audio, webapp.py inspect | – |
| IMP-08 | Datei-Validierung | Implementiert | ff.py read_note, webapp.py inspect, filecheck.py check_file, Test: tests/test_lesen.py Lesefehler | Beschädigter oder unvollständiger Ton wird gemeldet; Bildfehler in Quellen nicht |
| IMP-09 | Projekt speichern | Implementiert | store.py save_queue, pipeline.py save_project, Test: tests/test_merken.py Merken | – |
| IMP-10 | Projekt wieder öffnen | Implementiert | pipeline.py load_project, webapp.py project | – |

### Film- und Release-Erkennung

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| MOV-01 | Movie Matching | Implementiert | analysis.py pair_score, pipeline.py check_pair, Test: tests/test_sync.py test_gleicher_film | – |
| MOV-02 | Metadatenvergleich | Implementiert | techinfo.py compare | Titel heißen je Sprache anders, verglichen wird das Jahr |
| MOV-03 | Release-Erkennung | Implementiert | namesearch.py parse_release, release.py video_source, pipeline.py guess_tv | – |
| MOV-04 | Edition Detection | Implementiert | namesearch.py find_tags, diagnose.py _edition; Test: tests/test_suche.py | – |
| MOV-05 | Laufzeitvergleich | Implementiert | web/app.js drawLanes | – |
| MOV-06 | Filmversionen gruppieren | Nicht relevant | – | Bewusst nicht: Aufgabe einer Mediathek |
| MOV-07 | Quellenbewertung | Implementiert | quality.py judge, picture.py findings, techinfo.py compare | Ton mit Note, Bild mit benannten Mängeln |

### Medienanalyse

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| ANA-01 | Containeranalyse | Implementiert | ff.py probe | – |
| ANA-02 | Video-Codec-Erkennung | Implementiert | ff.py probe, namesearch.py video_tags_from_stream | – |
| ANA-03 | Audio-Codec-Erkennung | Implementiert | ff.py probe, ff.py describe_audio | – |
| ANA-04 | Framerate-Erkennung | Implementiert | techinfo.py read, pipeline.py _fps_ratio, video.py fingerprints, Test: tests/test_spuren.py Technik | – |
| ANA-05 | Auflösungsvergleich | Implementiert | techinfo.py compare, Test: tests/test_spuren.py Technik | – |
| ANA-06 | Aspect-Ratio-Erkennung | Implementiert | ff.py probe, video.py detect_crop, checks.py _ar; refine.py _learn_framing, _fill_by_picture; Test: tests/test_bild.py test_anderer_bildausschnitt | Verschiedene Bildausschnitte werden aus sicheren Stellen gelernt und ausgeglichen |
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
| SYN-06 | Drift Detection | Implementiert | analysis.py estimate_drift, track.py find_slope, refine.py _pool_sound; Test: tests/test_sync.py TonUeberMinuten | Schwach vergleichbarer Ton wird über Minuten gemeinsam ausgewertet, damit ein ruckelndes Bild ihn nicht verschiebt |
| SYN-07 | Drift Correction | Implementiert | pipeline.py _follow_sound, pipeline.py _run_job | – |
| SYN-08 | Lokale Synchronisation | Implementiert | analysis.py build_runs, pipeline.py _confirm_by_sound | – |
| SYN-09 | Scene Matching | Implementiert | analysis.py coarse_offsets, video.py align_shots, pipeline.py _fill_from_shots | – |
| SYN-10 | Zusätzliche Szenen erkennen | Implementiert | checks.py unused_de, checks.py unused_report | – |
| SYN-11 | Fehlende Szenen erkennen | Implementiert | pipeline.py _inserts_from_plan, control.py reasons, Test: selftest.py run | – |
| SYN-12 | Intro-/Outro-Abgleich | Implementiert | analysis.py edge_trim, checks.py find_checks | – |
| SYN-13 | PAL-Speedup-Erkennung | Implementiert | analysis.py detect_tempo, pipeline.py _fps_ratio, align.py _tempo_by_picture, Test: selftest.py run, tests/test_bild.py test_tempo_am_bild | Hat der Ton nichts Gemeinsames, entscheidet das Bild |
| SYN-14 | Geschwindigkeitskorrektur | Implementiert | analysis.py tempo_filters | – |
| SYN-15 | Sync Confidence | Implementiert | report.py _conf, checks.py traffic_light | – |
| SYN-16 | Sync Confidence Map | Implementiert | transitions.py, web/app.js cutLane | Sicherheit je Stück, Note je Übergang |
| SYN-17 | Manuelle Sync-Punkte | Implementiert | anchor.py suggest, webapp.py anchor_set, webapp.py move, Test: tests/test_kleinteile.py Anker | – |
| SYN-18 | Offset-Einstellung | Implementiert | pipeline.py shifted, Test: tests/test_sync.py test_ganze_spur_verschieben | – |
| SYN-19 | Sync-Vorschau | Implementiert | listening.py render_at, webapp.py sound, web/app.js cutTour | – |
| SYN-20 | Sync-Bericht | Implementiert | report.py write | – |

### Audio

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| AUD-01 | Stille-Erkennung | Implementiert | pipeline.py ref_quiet, checks.py find_checks, control.py silent | – |
| AUD-02 | Audio-Gap-Detection | Implementiert | losses.py avi_holes, trace; pipeline.py _control | – |
| AUD-03 | Sprach-Erkennung (Anteile) | Implementiert | speech.py vad_intervals, control.py voice | – |
| AUD-04 | Musik-Erkennung | Implementiert | scenes.py other_music | Im Vergleich mit dem Original: Wo läuft andere Musik? |
| AUD-05 | Soundeffekt-Erkennung | Nicht relevant | – | Bewusst nicht: Braucht ein eigenes Modell und hilft beim Anpassen nicht |
| AUD-06 | Clipping-Erkennung | Implementiert | quality.py measure, judge; scenes.py distorted | – |
| AUD-07 | Audio-Korruptionsprüfung | Implementiert | ff.py read_note, gap_filter; pipeline.py _detect_errors, Test: tests/test_lesen.py Lesefehler | Unlesbare Pakete werden durch Stille ersetzt, damit der Ton dahinter an seinem Platz bleibt |
| AUD-08 | Loudness-Analyse | Implementiert | loudness.py track_loudness | – |
| AUD-09 | Loudness-Normalisierung | Implementiert | pipeline.py _level_plan, dynamics.py limit | – |
| AUD-10 | Audio-Gain | Implementiert | pipeline.py _level_plan, edits.py add_gain | Der Originalton bleibt bewusst unverändert |
| AUD-11 | Audio-Fade | Implementiert | pipeline.py _assemble, _soft_cuts | An jedem Schnitt von selbst |
| AUD-12 | Pitch-Korrektur | Implementiert | analysis.py tempo_filters | – |
| AUD-13 | Kanal-Mapping | Implementiert | output.py resolve_channels, ff.py decode_cmd, output.py writer_cmd, Test: tests/test_lesen.py Kanaele | Keine Handzuordnung einzelner Kanäle |
| AUD-14 | Audio-Delay pro Track | Implementiert | pipeline.py shifted | Für die neue Spur. Originalspuren bleiben bewusst, wie sie sind |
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
| TRK-08 | Track-Reihenfolge | Implementiert | output.py plan_tracks, web/app.js drawTracks, Test: tests/test_spuren.py Spuren | Ton steht immer vor den Untertiteln |
| TRK-09 | Tracks aus mehreren Quellen | Implementiert | output.py mux_mkv | – |
| TRK-10 | Track-Metadaten | Implementiert | output.py _mux, output.py plan_tracks, titles.py | – |
| TRK-11 | Track-Vergleich | Implementiert | techinfo.py compare, doctor.py matrix | – |
| TRK-12 | Track-Backup | Nicht relevant | – | Bewusst nicht: Quelldateien werden nie verändert, eine Sicherung ist nicht nötig |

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
| VID-02 | Frame Difference | Nicht relevant | webapp.py frame | Bewusst nicht: Der Vergleich rechnet mit Bildern, für das Auge stehen sie nebeneinander |
| VID-03 | Black Frame Detection | Implementiert | picture.py faults | – |
| VID-04 | Cut Detection | Implementiert | video.py locate_cut, video.py align_shots | – |
| VID-05 | Duplicate Scene Detection | Implementiert | checks.py find_checks | Doppelt verwendetes Material. Rückblenden gehören zum Film |
| VID-06 | Auflösungsvergleich | Implementiert | techinfo.py compare | Bildqualität nur über Auflösung, Bitrate und HDR |
| VID-07 | Video-Stream-Auswahl | Nicht relevant | pipeline.py Job | Bewusst nicht: Dateien mit zwei Videospuren sind selten, es gilt die erste |
| VID-08 | HDR-Kompatibilitätsprüfung | Implementiert | techinfo.py lost_hdr, pipeline.py _verify_output, Test: tests/test_spuren.py test_hdr_verlust_faellt_auf | Dolby Vision mangels Datei ungetestet |

### Export und Muxing

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| EXP-01 | MKV-Export | Implementiert | output.py mux_mkv | – |
| EXP-02 | MP4-Export | Implementiert | library.py to_mp4; Test: tests/test_ordner.py | Ohne Neukodieren. Was MP4 nicht aufnehmen kann, wird genannt |
| EXP-03 | Direct Remux | Implementiert | output.py _mux | – |
| EXP-04 | Audio-Re-Encoding | Implementiert | output.py writer_cmd | Lässt sich nicht vermeiden, siehe AUD-15 |
| EXP-05 | Videoquelle auswählen | Implementiert | pipeline.py Job, webapp.py make_job | – |
| EXP-06 | Audioquellen auswählen | Implementiert | pipeline.py Job, output.py plan_tracks | – |
| EXP-07 | Untertitelquellen auswählen | Implementiert | webapp.py make_job adj_subs, adj_srt, _ref_subs | – |
| EXP-08 | Kapitel und Metadaten übernehmen | Implementiert | output.py _mux, output.py write_chapters, Test: tests/test_spuren.py Spuren | – |
| EXP-09 | Cover übernehmen | Nicht relevant | output.py _mux | Bewusst nicht: Coverbilder machen in manchen Playern den Ton stumm |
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
| UI-01 | Dashboard | Implementiert | webapp.py _history, store.py history | – |
| UI-02 | Import-Ansicht | Implementiert | webapp.py browse | – |
| UI-03 | Analyse-Ansicht | Implementiert | web/app.js drawReview, report.py write | – |
| UI-04 | Synchronisationsansicht | Implementiert | web/app.js timeline, trimmer | Schnitte und Versatz. Drift misst DubSplice selbst |
| UI-05 | Timeline | Implementiert | web/app.js timeline, webapp.py lane | – |
| UI-06 | Track-Manager-Ansicht | Implementiert | web/app.js drawTracks | – |
| UI-07 | Export-Ansicht | Implementiert | web/app.js SELECTS | – |
| UI-08 | Job-Queue | Implementiert | webapp.py Queue, store.py load_queue, Test: tests/test_merken.py Merken | – |
| UI-09 | Job-History | Implementiert | store.py add_history, store.py history, Test: tests/test_merken.py Merken | – |
| UI-10 | Dark Mode | Implementiert | web/app.css | – |
| UI-11 | Light Mode | Implementiert | web/app.css | – |
| UI-12 | Undo/Redo | Implementiert | webapp.py undo; Test: tests/test_begutachten.py Bereiche | Zurücknehmen für alles, wiederholen nicht |
| UI-13 | Tooltips und Hilfen | Implementiert | web/app.js (Kurzhilfen), LIESMICH.txt | – |
| UI-14 | Vorher-/Nachher-Vergleich | Implementiert | compare.py compare, restore.py sample | – |

### Batch und Automatisierung

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| BAT-01 | Processing Queue | Implementiert | webapp.py Queue, store.py load_queue | – |
| BAT-02 | Batch Processing | Implementiert | webapp.py pairs_add; Test: tests/test_ordner.py | – |
| BAT-03 | Parallel Processing | Nicht relevant | analysis.py _workers | Bewusst nicht: Ein Auftrag nutzt bereits alle Kerne, siehe decision.md |
| BAT-04 | Pause/Resume | Implementiert | ff.py _Cancel.pause; Test: tests/test_ordner.py | Hält den laufenden Auftrag an. Das Zusammenfügen der MKV läuft zu Ende |
| BAT-05 | Job Priority | Implementiert | webapp.py shift; Test: tests/test_ordner.py | Reihenfolge ändern |
| BAT-06 | Auto Retry | Implementiert | webapp.py _run, library.py transient; Test: tests/test_ordner.py | Einmal, und nur bei kurzen Störungen |
| BAT-07 | Workflow-Regeln | Implementiert | library.py Watch, notify; Profile, API.md | Feste Abfolge: überwachen, anpassen, Bescheid geben. Mehr geht über die Schnittstelle |
| BAT-08 | CLI Mode | Implementiert | cli.py main | – |
| BAT-09 | Watch Folder Automation | Implementiert | webapp.py _watch_loop, _watch_pair; Test: tests/test_ordner.py | – |
| BAT-10 | Benachrichtigungen | Implementiert | web/app.js tell | Im Browser, solange die Seite offen ist |

### Projekte und Berichte

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| PRJ-01 | Projektdatei | Implementiert | pipeline.py save_project, pipeline.py load_project | – |
| PRJ-02 | Projekt-Datenbank | Nicht relevant | store.py | Bewusst nicht: Eine Datenbank lohnt sich erst mit einer Mediathek |
| PRJ-03 | Verarbeitungshistorie | Implementiert | store.py history, report.py write | – |
| PRJ-04 | Analysebericht | Implementiert | techinfo.py compare, report.py write | – |
| PRJ-05 | Sync-Bericht | Implementiert | report.py write | – |
| PRJ-06 | JSON-Export | Implementiert | pipeline.py save_project | – |
| PRJ-07 | Logs | Implementiert | pipeline.py run_job, bugreport.py make_zip | – |
| PRJ-08 | Wiederherstellung | Implementiert | store.py load_queue, cache.py, webapp.py retry; Test: tests/test_merken.py Merken | – |

### Technik

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| TEC-01 | FFmpeg-Integration | Implementiert | ff.py check_tools, ff.py run_progress, ff.py PCMStream | – |
| TEC-02 | MKVToolNix-Integration | Nicht relevant | keine Fundstelle | ffmpeg samt eigener Verzahnungsprüfung deckt das ab |
| TEC-03 | GPU-Beschleunigung | Implementiert | video.py hw_pays, speech.py get_model | Whisper auf NVIDIA, Vulkan und Apple-Chips. Bilder liest, was schneller ist |
| TEC-04 | Multi-Core | Implementiert | analysis.py _workers | – |
| TEC-05 | Ressourcenlimits | Implementiert | ff.py set_gentle, cores; Test: tests/test_pruefen.py | Halbe Kerne, niedrige Priorität. Keine Grenze für Speicher |
| TEC-06 | Portable Mode | Implementiert | branding.py portable_dir; Test: tests/test_pruefen.py | Ordner „DubSplice-Daten“ neben dem Programm anlegen |
| TEC-07 | Fehlerbehandlung | Implementiert | ff.py run_progress, ff.py read_note, bugreport.py make_zip | – |
| TEC-08 | Abbruch-Sicherheit | Implementiert | pipeline.py _deliver, pipeline.py run_job, Test: tests/test_auftrag.py test_abbruch_laesst_alles_wie_es_war | – |
| TEC-09 | Cross-Platform | Implementiert | mac.py support_dir, .github/workflows/tests.yml | Alle Tests laufen bei jeder Änderung unter Windows und Linux (GitHub) und vor jedem Commit auf dem Mac. Die Fenster sind unter Windows und Linux nicht von Hand geprüft |
| TEC-10 | Plugin-System | Nicht relevant | API.md | Bewusst nicht: Eigene Skripte gehen über API.md, das ist sicherer als fremder Code im Programm |

### Integrationen

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| INT-01 | Plex-Integration | Implementiert | library.py notify; Test: tests/test_ordner.py | Gegen einen nachgebauten Server geprüft, nicht gegen ein echtes Plex |
| INT-02 | Jellyfin-Integration | Implementiert | library.py notify; Test: tests/test_ordner.py | Gegen einen nachgebauten Server geprüft, nicht gegen ein echtes Jellyfin |
| INT-03 | Emby-Integration | Implementiert | library.py notify; Test: tests/test_ordner.py | Gegen einen nachgebauten Server geprüft, nicht gegen ein echtes Emby |
| INT-04 | Metadata Provider | Implementiert | namesearch.py tmdb_search, namesearch.py wiki_search, namesearch.py tvmaze_search, titles.py search | Braucht für TMDB einen eigenen Schlüssel |
| INT-05 | API | Implementiert | API.md, webapp.py ROUTES | – |
