# Movie Dub Tool: Feature-Ideen und Bestandsaufnahme

**Status:** *Implementiert* = mit der Bedienung verbunden und gelaufen. *Teilweise* = ein Teil geht, das Fehlende steht dabei. *Nicht implementiert* = im Code nichts Passendes gefunden.
Die neuen Ideen (Teil A und C) sind am Code nachgesehen und, wo sie dasselbe meinen, zusammengefasst. Teil B ist der ursprüngliche Katalog.

## Übersicht

| | Implementiert | Teilweise | Nicht implementiert | Nicht relevant |
|---|---|---|---|---|
| Teil A, neue Ideen (82) | 33 | 26 | 23 | – |
| Teil C, Ideen für Synchronisation und Klang (27) | – | 9 | 18 | – |
| Teil B, bisheriger Katalog (161) | 106 | 31 | 23 | 1 |

## Empfohlene Reihenfolge

1. **Dub Doctor mit Qualitätsbericht.** Einen fertigen Film prüfen, mit Teilnoten für Synchronität, Vollständigkeit, Klang, Übergänge und Lautstärke. Die Bausteine sind da, sie müssen zusammengeführt werden. Problemstellen lassen sich direkt abspielen.
2. **Übergänge am Ergebnis nachmessen:** Knackser, Rauschteppich und Klangfarbe vor und nach jedem Schnitt, mit Angleichen.
3. **Fehlende Sätze, abgeschnittene Wörter und Sprachwechsel** im Film finden.
4. **Klang je Szene bewerten** und schlechte Stellen aus einer zweiten Fassung ersetzen.
5. **Leise Dialoge anheben, mit Limiter.** Löst auch, dass „So laut wie der Originalton“ oft nicht ganz erreicht wird.
6. **Synchronpunkte auch in der Desktop-App.** Im Browser gibt es sie schon.
7. **Bildstörungen benennen** (Standbild, Schwarz, durchlaufendes VHS-Bild).

Größeres Vorhaben: **Sätze über Übersetzung zuordnen.** Es hilft genau dort, wo zwei Fassungen keine gemeinsamen Geräusche haben, braucht aber viel Rechenzeit.

Offen aus dem bisherigen Plan: Bild-Untertitel der deutschen Fassung, Filmordner automatisch paaren.

**Eher nicht:** Lippenvergleich am Bild, Dialog und Musik trennen, Hall entfernen, mehrere Rechner, Dubletten-Suche, Codec-Artefakte. Viel Aufwand oder unzuverlässig.

**Zur Architektur:** App, Browser und Kommandozeile benutzen dieselbe Verarbeitung (`pipeline.run_job`), die Warteschlange übersteht einen Neustart (`store.py`). Eine Datenbank lohnt sich erst, wenn viele Filme verwaltet werden sollen.

## Teil A: Neue Ideen

### 1. Movie Intelligence

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Movie Fingerprint | Teilweise | video.py fingerprints, analysis.py features | Nur während eines Auftrags, nicht gespeichert | mittel |
| Release Similarity Score | Teilweise | pipeline.py check_pair | Urteil derselbe / unsicher / anderer Film, keine Prozentzahl | tief |
| Scene Timeline Mapping | Implementiert | pipeline.py _analyze, _fill_from_shots | – | – |
| Audio Scene Classification | Teilweise | control.py voice (Sprache), checks.py (Stille) | Musik und Effekte werden nicht unterschieden | tief |
| Version Confidence | Teilweise | checks.py very_different, traffic_light | Als Ampel und Text, nicht als Wert | tief |
| Opening / Ending Sequence Matcher | Implementiert | checks.py find_checks (head, tail) | – | – |
| Credits Matcher | Teilweise | checks.py find_checks (tail) | Abspann nur als „Filmende passt nicht“ | tief |
| Aspect Ratio Change Detection | Nicht implementiert | video.py detect_crop misst einmal je Film | Wechsel im Film (IMAX) fallen nicht auf | mittel |
| Source Anomaly Detection | Teilweise | losses.py, ff.py read_note, techinfo.py notes | Fehlender Ton und Lesefehler ja, Bildfehler nein | hoch |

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
| Wellenform-Vergleich | Teilweise | editor.py _wave | Nur im Kontrollfenster | tief |
| Spektrogramm, Frequenzanalyse | Teilweise | quality.py _spectrum (bis wohin die Höhen reichen) | Kein Bild des Spektrums | tief |
| Phase, vertauschte Kanäle | Teilweise | quality.py measure (gegeneinander verdreht, einseitig, mono) | Links und rechts vertauscht wird nicht erkannt | tief |
| Clipping-Verteilung | Teilweise | quality.py measure (Häufigkeit je Minute) | Keine Liste der übersteuerten Stellen | mittel |
| Lautheits-Verteilung, Dynamik, LRA | Teilweise | loudness.py, quality.py _whole | LRA fließt in die Bewertung ein, kein Verlauf über den Film | tief |
| Stille-Verteilung | Teilweise | checks.py silent, control.py silent | – | – |
| Transienten, Codec-Artefakte | Nicht implementiert | – | Schwer zuverlässig, wenig Nutzen | nein |
| Audio Source Quality Score | Implementiert | quality.py measure, judge; tests/test_bewerten.py | – | – |

### 4. Video Forensics

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Defekte Bilder, Blockbildung, Banding | Nicht implementiert | – | ffmpeg-Filter nur teilweise verlässlich | mittel |
| Standbild, schwarze Bilder | Nicht implementiert | – | ffmpeg freezedetect, blackdetect | mittel |
| Doppelte / fehlende Bilder | Nicht implementiert | – | Wäre bei Digitalisierungen nützlich | mittel |
| Bildstörung (durchlaufendes VHS-Bild) | Teilweise | checks.py runs_on | Führt nicht mehr zu falschem Ton, wird aber nicht benannt | mittel |
| Hochskaliertes 4K erkennen | Nicht implementiert | namesearch.py liest nur den Tag UPSCALED | Messbar an fehlenden feinen Details | mittel |
| Variable Bildrate | Teilweise | techinfo.py, video.py | Wird verarbeitet, aber nicht eigens gemeldet | tief |
| Farbraum und Farbbereich vergleichen | Teilweise | techinfo.py read, lost_hdr | Prüft HDR-Angaben, nicht den Farbbereich | tief |
| HDR-Metadaten prüfen | Implementiert | techinfo.py lost_hdr, tests/ | Dolby Vision nur Vorhandensein | – |
| Bitraten-Verteilung | Nicht implementiert | techinfo.py nennt den Mittelwert | – | nein |

### 5. Dub Project Templates

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Eigene Vorlagen | Implementiert | store.py profiles; App, Browser, --profile | – | – |
| Format, Namen, Untertitel, Release-Regeln | Implementiert | store.py PROFILE | – | – |
| Zielordner, Sprachprioritäten, Spurauswahl | Nicht implementiert | – | Gehören heute nicht zum Profil | mittel |
| Mitgelieferte Vorlagen | Nicht implementiert | – | Drei gute genügen: Archiv, Fernseher, VHS | tief |
| Vorlagen austauschen | Nicht implementiert | – | Datei profile.json lässt sich von Hand kopieren | tief |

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
| Ordnerstruktur anlegen | Nicht implementiert | – | z. B. Titel (Jahr)/Titel (Jahr).mkv | mittel |
| Gleiche / ähnliche Dateien finden | Nicht implementiert | – | Eher Aufgabe eines anderen Programms | nein |
| Temporäre Dateien, Quellen geschützt | Implementiert | pipeline.py _deliver, _tmp | – | – |
| Verlauf der Aufträge | Implementiert | store.py | – | – |

### 8. Professional Preview Studio

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Abspielen, Quelle wechseln, Stellen markieren | Implementiert | editor.py, player.py | Voll nur in der Desktop-App | – |
| A/B-Vergleich zweier fertiger Dateien | Implementiert | compare.py | – | – |
| Vorher-/Nachher bei der Auffrischung | Implementiert | web/app.js, restore.py | – | – |
| Synchronpunkte setzen | Teilweise | anchor.py | Nur im Browser | hoch |
| Versatz live verändern | Teilweise | pipeline.py shifted, preview.py | Einstellbar, aber nicht während des Abspielens | mittel |
| Kanäle einzeln abhören | Nicht implementiert | – | – | tief |
| 30-Sekunden-Testexport | Implementiert | clip.py; tests/test_auftrag.py Testclip | – | – |

### 9. API und Automatisierung

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Kommandozeile | Implementiert | cli.py | – | – |
| JSON-Projekte | Implementiert | pipeline.py save_project | – | – |
| HTTP-Schnittstelle | Teilweise | webapp.py /api/ | Nur für die eigene Oberfläche, nur auf diesem Rechner, nicht dokumentiert | mittel |
| Webhook, Media Server, NAS | Nicht implementiert | mac.py zeigt nur eine Mitteilung auf dem Mac | Jellyfin/Plex neu einlesen wäre klein | mittel |
| Mehrere Rechner | Nicht implementiert | – | Viel Aufwand, ein Film dauert etwa 6 bis 10 Minuten | nein |

### 10. Weitere 25 Ideen

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Smart Audio Track Ranking | Implementiert | quality.py rate | – | – |
| Language Confidence | Implementiert | quality.py language, pipeline.py _check_language | – | – |
| Audio Version Detection | Teilweise | compare.py | – | tief |
| Commentary Track Detection | Teilweise | output.py FLAG_NAMES | Nur nach Kennzeichen, nicht nach Inhalt | mittel |
| Trailer Detection | Teilweise | pipeline.py check_pair | Nur als „nicht derselbe Film“ | tief |
| Sample Rate Checker | Implementiert | techinfo.py compare | – | – |
| Audio Bit Depth Checker | Nicht implementiert | – | – | tief |
| True Peak Analyzer, Loudness Range | Teilweise | quality.py _whole | LRA und Sample-Peak werden gemessen, True Peak nicht | tief |
| Subtitle Font Inspector, Attachment Comparison | Teilweise | output.py übernimmt Schriften und Anhänge | Kein Vergleich | tief |
| Chapter Name Generator | Nicht implementiert | output.py write_chapters | – | nein |
| Metadata Consistency | Teilweise | _verify_output prüft die neue Datei | Quellen nur teilweise | tief |
| Stream Duration Checker | Implementiert | losses.py avi_holes, pipeline.py _close_losses | – | – |
| Timestamp Analyzer | Implementiert | filecheck.py scan, ts_problems | – | – |
| Variable Frame Duration Analyzer | Nicht implementiert | – | – | nein |
| Audio Resampling Warning | Nicht implementiert | – | Tempo wird genannt, Abtastrate nicht | tief |
| Codec Profile Inspector | Teilweise | techinfo.py | – | tief |
| Container Overhead Analyzer | Nicht implementiert | – | – | nein |
| Source Reliability Score | Implementiert | quality.py judge, losses.py | Nur für den Ton, nicht für das Bild | – |
| Automatic Output Verification | Implementiert | pipeline.py _verify_output | – | – |
| Job Resource Forecast | Teilweise | _disk_check (Platz) | Zeit erst nach dem Start | tief |
| Processing Benchmark | Nicht implementiert | tools/genauigkeit.py misst Genauigkeit, nicht Tempo | – | nein |
| Preset Import/Export | Nicht implementiert | store.py | – | tief |
| Diagnostic Bundle Export | Implementiert | bugreport.py make_zip | – | – |

## Teil C: Ideen für Synchronisation und Klang

Neu aufgenommen am 24.12.2026. Aufgeführt ist, was fehlt oder nur teilweise da ist. **Schon vorhanden** sind: Dialoge und Sprechpausen vergleichen, Szenen nach Bild und Ton zuordnen, fehlende und doppelt verwendete Szenen erkennen, Rauschen, Übersteuerung und Kanalfehler der ganzen Spur bewerten, Rauschen und Knackser mindern, Lautstärkesprünge an Schnitten melden, Übergänge einzeln anhören, fehlende Szenen aus einer zweiten Fassung nehmen.

### Dialoge zuordnen und prüfen

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Sätze über Übersetzung zuordnen (Speech-to-Speech Matching) | Nicht implementiert | anchor.py rhythm vergleicht nur Sprechpausen | Beide Fassungen verschriftlichen und nach Bedeutung zuordnen. Hilft in Szenen ohne gemeinsame Geräusche. Rechnet lange | hoch |
| Satzanfang und Satzende genau prüfen | Teilweise | control.py dialogs | Meldet erst ab etwa einer halben Sekunde Versatz, prüft keine einzelnen Sätze | mittel |
| Fehlende Sätze und Wörter finden | Teilweise | control.py silent | Findet nur ganze Stellen ab 6 s ohne Stimmen | hoch |
| Abgeschnittene Wörter an Schnitten | Teilweise | pipeline.py _speech_transitions | Schnitte werden in Pausen gelegt, das fertige Ergebnis aber nicht nachgehört | hoch |
| Sicherheit der Dialog-Zuordnung anzeigen | Nicht implementiert | – | Heute nur auffällig oder nicht | tief |
| Sprachwechsel mitten im Film | Nicht implementiert | quality.py language prüft die ganze Spur | Eine englische Szene in der deutschen Spur fällt nicht auf | hoch |
| Lippen-Synchronität am Bild | Nicht implementiert | – | Bei Synchronfassungen passen die Lippen nie ganz, die Messung wäre unzuverlässig | nein |

### Klang je Szene bewerten

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Dialogverständlichkeit, Stimme gegen Musik | Nicht implementiert | – | Verhältnis von Sprache zu Hintergrund je Szene | mittel |
| Zu leise, zu laute oder verzerrte Sprachstellen | Nicht implementiert | quality.py bewertet nur die ganze Spur | Dieselben Messungen je Szene mit Zeitangabe | hoch |
| Bewertung je Szene | Nicht implementiert | – | Baut auf den zwei Punkten darüber auf | mittel |
| Bessere Quelle je Szene wählen (Smart Replacement) | Teilweise | pipeline.py _splice_second | Die zweite Fassung füllt nur Lücken, sie ersetzt keine schlechten Stellen | hoch |
| Wechsel der Stimmqualität erkennen | Nicht implementiert | – | Etwa wenn mitten im Film eine andere Aufnahme beginnt | mittel |

### Übergänge

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Knackser an Schnittstellen im Ergebnis | Nicht implementiert | restore.py entfernt nur Knackser der Quelle | An jeder Schnittstelle der fertigen Datei nachmessen | hoch |
| Rauschen, Raumklang und Hall vor und nach dem Schnitt | Nicht implementiert | checks.py level_jumps vergleicht nur die Lautstärke | Rauschteppich und Klangfarbe vergleichen und angleichen | hoch |
| Stereo- und Surround-Wechsel | Nicht implementiert | – | Wechsel zwischen Mono und Stereo an Schnitten melden | mittel |
| Länge der Überblendung passend wählen | Teilweise | pipeline.py _xf_for | Richtet sich nach Sprechpausen, nicht nach dem Klang | tief |

### Musik und Geräusche

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Musik- und Geräuschwechsel zwischen Quellen erkennen | Nicht implementiert | – | Andere Musik in einer Fassung wird nur als „passt nicht“ sichtbar | mittel |
| Dialog und Musik getrennt mischen | Nicht implementiert | – | Trennung per KI hinterlässt hörbare Reste und braucht ein großes Modell | nein |

### Reparatur

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Kurze Aussetzer reparieren | Teilweise | losses.py fill_holes, pipeline.py _detect_errors | Verlorene Pakete ja, kurze Einbrüche nur bei TV-Aufnahmen | mittel |
| Übersteuerung mindern | Nicht implementiert | – | Kann ffmpeg teilweise (adeclip) | mittel |
| Leise Dialoge gezielt anheben, Pegel über den Film angleichen | Nicht implementiert | pipeline.py _boost_db hebt nur die ganze Spur an | Mit Limiter, abschaltbar, mit Hörprobe | hoch |
| Hall mindern | Nicht implementiert | – | Klingt schnell künstlich | nein |

### Gesamturteil

| Idee | Status | Beleg im Code | Was fehlt / Hinweis | Nutzen |
|---|---|---|---|---|
| Dub Quality Report mit Teilnoten | Teilweise | diagnose.py, quality.py | Diagnose und Tonbewertung gibt es einzeln, keine gemeinsame Note für Synchronität, Vollständigkeit, Klang, Übergänge und Lautstärke | hoch |
| Dub Doctor: fertigen Film von irgendwoher prüfen | Teilweise | compare.py, filecheck.py | Braucht heute eine zweite Fassung zum Vergleich oder prüft nur die Technik | hoch |
| Problemstellen direkt abspielen | Teilweise | report.py (Hörproben), editor.py | Im Browser stehen in der Diagnose nur Zeiten | hoch |
| Vorher-/Nachher-Note | Nicht implementiert | – | Quelle und Ergebnis mit derselben Messung vergleichen | tief |
| Drift vorhersagen | Nicht implementiert | – | Unnötig: Der ganze Film wird ohnehin gemessen | nein |

## Teil B: Bisheriger Katalog


### Import und Dateiverwaltung

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| IMP-01 | Zwei Filmdateien importieren | Implementiert | pipeline.py Job, gui.py _pick, webapp.py inspect | – |
| IMP-02 | Mehrere Filmdateien importieren | Teilweise | pipeline.py _second_source, pipeline.py Job | Höchstens drei: Referenz, anzupassende und zweite Fassung |
| IMP-03 | Drag & Drop | Nicht implementiert | keine Fundstelle | Weder Fenster noch Browser nehmen gezogene Dateien an |
| IMP-04 | Ordnerimport | Teilweise | season.py scan, season.py pair, gui.py _add_season, dvd.py convert, webapp.py search | Nur Serienfolgen mit Nummer und DVD-Ordner, keine Filme |
| IMP-05 | Watch Folder | Nicht implementiert | keine Fundstelle | – |
| IMP-06 | Automatisches Pairing | Teilweise | season.py episode_key, season.py pair | Nur über Folgennummern, nicht über Titel, Laufzeit oder Ton |
| IMP-07 | Dateiinformationen | Implementiert | ff.py probe, ff.py describe_audio, webapp.py inspect | – |
| IMP-08 | Datei-Validierung | Implementiert | ff.py read_note, webapp.py inspect, filecheck.py check_file, Test: tests/test_lesen.py Lesefehler | Beschädigter oder unvollständiger Ton wird gemeldet; Bildfehler in Quellen nicht |
| IMP-09 | Projekt speichern | Implementiert | store.py save_queue, pipeline.py save_project, Test: tests/test_merken.py Merken | – |
| IMP-10 | Projekt wieder öffnen | Implementiert | pipeline.py load_project, gui.py _load_project, webapp.py project | – |

### Film- und Release-Erkennung

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| MOV-01 | Movie Matching | Implementiert | analysis.py pair_score, pipeline.py check_pair, Test: tests/test_sync.py test_gleicher_film | – |
| MOV-02 | Metadatenvergleich | Teilweise | techinfo.py compare, checks.py very_different | Titel und Jahr beider Dateien werden nicht verglichen |
| MOV-03 | Release-Erkennung | Implementiert | namesearch.py parse_release, release.py video_source, pipeline.py guess_tv | – |
| MOV-04 | Edition Detection | Teilweise | namesearch.py find_tags, checks.py very_different | Editionen nur aus dem Namen; der gemessene Unterschied wird nicht benannt |
| MOV-05 | Laufzeitvergleich | Implementiert | gui.py _update_info, web/app.js drawLanes | – |
| MOV-06 | Filmversionen gruppieren | Nicht implementiert | keine Fundstelle | – |
| MOV-07 | Quellenbewertung | Teilweise | quality.py judge, techinfo.py compare | Ton mit Note und Begründung, für das Bild nur Hinweise |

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
| SYN-16 | Sync Confidence Map | Teilweise | editor.py EditorDialog._conf, web/app.js cutLane | Sicherheit je Stück, kein durchgehender Verlauf |
| SYN-17 | Manuelle Sync-Punkte | Implementiert | anchor.py suggest, webapp.py anchor_set, webapp.py move, editor.py roll, Test: tests/test_kleinteile.py Anker | Zuordnen mit Vorschlägen nur im Browser; Punkte wirken auf die Schnittliste, nicht auf die Analyse davor |
| SYN-18 | Offset-Einstellung | Implementiert | pipeline.py shifted, Test: tests/test_sync.py test_ganze_spur_verschieben | – |
| SYN-19 | Sync-Vorschau | Implementiert | pipeline.py render_at, editor.py EditorDialog.tour_start, webapp.py sound | – |
| SYN-20 | Sync-Bericht | Implementiert | report.py write | – |

### Audio

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| AUD-01 | Stille-Erkennung | Implementiert | pipeline.py ref_quiet, checks.py find_checks, control.py silent | – |
| AUD-02 | Audio-Gap-Detection | Implementiert | losses.py avi_holes, trace; pipeline.py _control | – |
| AUD-03 | Sprach-Erkennung (Anteile) | Implementiert | speech.py vad_intervals, control.py voice | – |
| AUD-04 | Musik-Erkennung | Nicht implementiert | keine Fundstelle | – |
| AUD-05 | Soundeffekt-Erkennung | Nicht implementiert | keine Fundstelle | – |
| AUD-06 | Clipping-Erkennung | Implementiert | quality.py measure, judge; pipeline.py _boost_db | Meldet, wie stark, nicht wo |
| AUD-07 | Audio-Korruptionsprüfung | Implementiert | ff.py read_note, pipeline.py _detect_errors, Test: tests/test_lesen.py Lesefehler | – |
| AUD-08 | Loudness-Analyse | Implementiert | loudness.py track_loudness | – |
| AUD-09 | Loudness-Normalisierung | Implementiert | pipeline.py _boost_db (Ziel „wie Originalton“ oder −23 LUFS) | Kein Limiter: laute Spitzen begrenzen die Anhebung |
| AUD-10 | Audio-Gain | Teilweise | pipeline.py _boost_db, editor.py EditorDialog.change_gain | Nur die neue Spur, nicht die Originale |
| AUD-11 | Audio-Fade | Teilweise | pipeline.py _assemble | Überblendung an Schnitten, keine frei gesetzten Blenden |
| AUD-12 | Pitch-Korrektur | Implementiert | analysis.py tempo_filters | – |
| AUD-13 | Kanal-Mapping | Implementiert | output.py resolve_channels, ff.py decode_cmd, output.py writer_cmd, Test: tests/test_lesen.py Kanaele | Keine Handzuordnung einzelner Kanäle |
| AUD-14 | Audio-Delay pro Track | Teilweise | pipeline.py shifted | Nur für den Ton der anzupassenden Fassung, nicht je Originalspur |
| AUD-15 | Originalqualität erhalten | Implementiert | output.py copy_packets, pipeline.py _copy_offset | Nur AC3, E-AC3, DTS und nur, wenn nichts geschnitten wird |

### Track Manager

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| TRK-01 | Alle Tracks anzeigen | Teilweise | output.py track_list, webapp.py inspect | Ton und Untertitel ja, Videospuren und Anhänge nicht |
| TRK-02 | Track-Auswahl | Implementiert | output.py clean_tracks, output.py plan_tracks, Test: tests/test_spuren.py Spuren | – |
| TRK-03 | Tracks umbenennen | Implementiert | output.py plan_tracks, Test: tests/test_spuren.py Spuren | – |
| TRK-04 | Sprach-Tags | Implementiert | output.py clean_tracks | – |
| TRK-05 | Default-Track | Implementiert | output.py plan_tracks, Test: tests/test_spuren.py Spuren | – |
| TRK-06 | Forced-Subtitles | Implementiert | output.py plan_tracks, output.py _flags, Test: tests/test_spuren.py Spuren | – |
| TRK-07 | Kommentarspuren | Implementiert | output.py _flags, dvd.py convert, Test: tests/test_spuren.py Spuren | – |
| TRK-08 | Track-Reihenfolge | Implementiert | output.py plan_tracks, gui.py TracksDialog, Test: tests/test_spuren.py Spuren | Ton steht immer vor den Untertiteln |
| TRK-09 | Tracks aus mehreren Quellen | Implementiert | output.py mux_mkv | – |
| TRK-10 | Track-Metadaten | Implementiert | output.py _mux, output.py plan_tracks, gui.py _name_search | – |
| TRK-11 | Track-Vergleich | Teilweise | techinfo.py compare | Vergleicht die verwendeten Tonspuren, die übrigen nur nach Anzahl |
| TRK-12 | Track-Backup | Nicht implementiert | keine Fundstelle | Quelldateien werden allerdings nie verändert |

### Untertitel und Kapitel

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| SUB-01 | Untertitel-Tracks erkennen | Implementiert | ff.py probe, ff.py describe_sub | – |
| SUB-02 | Untertitel übernehmen | Teilweise | output.py mux_mkv, pipeline.py map_adj_cues, dvd.py _subs | Bilduntertitel der anzupassenden Fassung nicht |
| SUB-03 | Subtitle Matching | Nicht implementiert | keine Fundstelle | – |
| SUB-04 | Untertitel-Synchronisation | Teilweise | pipeline.py map_adj_cues | Nur Text, nur über die Schnittliste, keine eigenständige Korrektur |
| SUB-05 | Forced-Flags | Implementiert | output.py plan_tracks, output.py forced_cues, Test: tests/test_spuren.py Spuren | – |
| SUB-06 | Kapitel übernehmen | Teilweise | output.py write_chapters, pipeline.py _run_job, dvd.py convert | Aus der Bildquelle ja, aus der anzupassenden Fassung nicht |
| SUB-07 | Kapitelvergleich | Nicht implementiert | keine Fundstelle | – |

### Videoanalyse

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| VID-01 | Scene Detection | Implementiert | video.py shot_cuts | – |
| VID-02 | Frame Difference | Teilweise | webapp.py frame, review.py FrameGrabber | Standbilder nebeneinander an Prüfpunkten, keine Differenzansicht |
| VID-03 | Black Frame Detection | Nicht implementiert | video.py detect_crop | Nur schwarze Balken, keine Schwarzbilder |
| VID-04 | Cut Detection | Implementiert | video.py locate_cut, video.py align_shots | – |
| VID-05 | Duplicate Scene Detection | Teilweise | checks.py find_checks | Doppelt verwendetes Material ja, Wiederholungen im Film nicht |
| VID-06 | Auflösungsvergleich | Implementiert | techinfo.py compare | Bildqualität nur über Auflösung, Bitrate und HDR |
| VID-07 | Video-Stream-Auswahl | Teilweise | pipeline.py Job, output.py _mux | Datei wählbar, nicht der einzelne Videostream |
| VID-08 | HDR-Kompatibilitätsprüfung | Implementiert | techinfo.py lost_hdr, pipeline.py _verify_output, Test: tests/test_spuren.py test_hdr_verlust_faellt_auf | Dolby Vision mangels Datei ungetestet |

### Export und Muxing

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| EXP-01 | MKV-Export | Implementiert | output.py mux_mkv | – |
| EXP-02 | MP4-Export | Nicht implementiert | keine Fundstelle | – |
| EXP-03 | Direct Remux | Implementiert | output.py _mux | – |
| EXP-04 | Audio-Re-Encoding | Implementiert | output.py writer_cmd | Lässt sich nicht vermeiden, siehe AUD-15 |
| EXP-05 | Videoquelle auswählen | Implementiert | pipeline.py Job, gui.py _pick | Andere Videodatei nur in der Desktop-App |
| EXP-06 | Audioquellen auswählen | Implementiert | pipeline.py Job, output.py plan_tracks | – |
| EXP-07 | Untertitelquellen auswählen | Teilweise | gui.py _update_subs, gui.py _update_adj_subs | Im Browser nur automatische Untertitel |
| EXP-08 | Kapitel und Metadaten übernehmen | Implementiert | output.py _mux, output.py write_chapters, Test: tests/test_spuren.py Spuren | – |
| EXP-09 | Cover übernehmen | Teilweise | output.py _mux | Anhänge wie Schriften bleiben (gemessen), Cover werden bewusst weggelassen |
| EXP-10 | Dateinamen-Vorlagen | Implementiert | release.py suggest, pipeline.py default_name, namesearch.py build_name, Test: tests/test_release.py Namen | – |
| EXP-11 | Export-Presets | Implementiert | store.py profiles, save_profile | – |
| EXP-12 | Zielordner-Regeln | Teilweise | gui.py _take, webapp.py make_job | Vorgabe ist der Ordner der Referenz, keine Regeln |
| EXP-13 | Export-Fortschritt | Implementiert | pipeline.py Tracker | – |
| EXP-14 | Geschätzte Dauer | Implementiert | pipeline.py Tracker | – |

### Qualitätskontrolle

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| QC-01 | Container-Validierung | Implementiert | pipeline.py _verify_output, filecheck.py scan | – |
| QC-02 | Stream-Validierung | Implementiert | pipeline.py _verify_output | – |
| QC-03 | Audio-Sync-Prüfung | Implementiert | pipeline.py _verify_output, control.py dialogs | – |
| QC-04 | Audio-Integrität | Implementiert | pipeline.py _verify_output, filecheck.py ts_problems | – |
| QC-05 | Video-Integrität | Teilweise | filecheck.py scan | Pakete werden gelesen, Bilder nicht dekodiert |
| QC-06 | Untertitel-Prüfung | Implementiert | pipeline.py _verify_output | Prüft die Anzahl, nicht den Inhalt |
| QC-07 | Metadaten-Prüfung | Implementiert | pipeline.py _verify_output, Test: tests/test_auftrag.py test_kontrolle_findet_fehler | – |
| QC-08 | Prüfsummen | Nicht implementiert | keine Fundstelle | – |
| QC-09 | Qualitätsbericht | Implementiert | report.py write, checks.py traffic_light | – |
| QC-10 | Automatischer Retry | Teilweise | filecheck.py remux, webapp.py retry | Reparatur der Verzahnung automatisch, Aufträge nur per Knopf (Browser) |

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
| UI-13 | Tooltips und Hilfen | Teilweise | LIESMICH.txt | Anleitung und kurze Hinweise, keine Tooltips |
| UI-14 | Vorher-/Nachher-Vergleich | Implementiert | compare.py compare, restore.py sample | – |

### Batch und Automatisierung

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| BAT-01 | Processing Queue | Implementiert | gui.py _work, webapp.py Queue, store.py load_queue | – |
| BAT-02 | Batch Processing | Teilweise | gui.py _enqueue_pairs | Ganze Staffeln, keine Filmsammlung |
| BAT-03 | Parallel Processing | Nicht implementiert | analysis.py _workers | Ein Auftrag nach dem anderen, darin aber parallel |
| BAT-04 | Pause/Resume | Nicht implementiert | keine Fundstelle | – |
| BAT-05 | Job Priority | Nicht implementiert | keine Fundstelle | – |
| BAT-06 | Auto Retry | Nicht implementiert | keine Fundstelle | – |
| BAT-07 | Workflow-Regeln | Nicht implementiert | keine Fundstelle | – |
| BAT-08 | CLI Mode | Implementiert | cli.py main | – |
| BAT-09 | Watch Folder Automation | Nicht implementiert | keine Fundstelle | – |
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
| TEC-03 | GPU-Beschleunigung | Teilweise | video.py fingerprints, speech.py get_model | Bild lesen ja, Whisper nur NVIDIA und Vulkan; auf dem Mac Prozessor |
| TEC-04 | Multi-Core | Implementiert | analysis.py _workers | – |
| TEC-05 | Ressourcenlimits | Nicht implementiert | keine Fundstelle | Keine Grenze für Speicher oder Kerne |
| TEC-06 | Portable Mode | Teilweise | branding.py data_dir, download.py fetch | Windows ohne Installation, Einstellungen liegen aber im Benutzerprofil |
| TEC-07 | Fehlerbehandlung | Implementiert | ff.py run_progress, ff.py read_note, bugreport.py make_zip | – |
| TEC-08 | Abbruch-Sicherheit | Implementiert | pipeline.py _deliver, pipeline.py run_job, Test: tests/test_auftrag.py test_abbruch_laesst_alles_wie_es_war | – |
| TEC-09 | Cross-Platform | Teilweise | mac.py support_dir, player.py MediaPlayer | Windows und macOS; Linux hat Codezweige, ist aber ungetestet |
| TEC-10 | Plugin-System | Nicht implementiert | keine Fundstelle | – |

### Integrationen

| ID | Feature | Status | Belege | Fehlende Teile |
|---|---|---|---|---|
| INT-01 | Plex-Integration | Nicht implementiert | keine Fundstelle | – |
| INT-02 | Jellyfin-Integration | Nicht implementiert | keine Fundstelle | – |
| INT-03 | Emby-Integration | Nicht implementiert | keine Fundstelle | – |
| INT-04 | Metadata Provider | Implementiert | namesearch.py tmdb_search, namesearch.py wiki_search, namesearch.py tvmaze_search | Nur Desktop |
| INT-05 | API | Teilweise | webapp.py Handler | Lokale Schnittstelle nur für die eigene Seite, nicht dokumentiert |
