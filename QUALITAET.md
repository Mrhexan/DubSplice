# Qualität: Was geprüft ist und was nicht

Diese Seite nennt gemessene Werte, keine Versprechen. Stand: Dezember 2026.

## Wie weit ist was?

| Bereich | Stand | Beleg |
|---|---|---|
| Tonspur auf eine andere Schnittfassung legen | zuverlässig | über 20 echte Filme, Messreihe unten, automatische Tests |
| Bild und Länge der Referenz unverändert übernehmen | zuverlässig | jede fertige Datei wird nachgemessen |
| Tempo (PAL, NTSC, leicht abweichend) | zuverlässig | Tests und echte Filme |
| Ungewöhnliches Tempo, am Bild gemessen | neu | ein echter Film mit 3,4 %, dazu 23 Filme als Gegenprobe |
| Fertige Filme prüfen und benoten (Dub Doctor) | zuverlässig, wo es etwas zu messen gibt | wird bei jedem Film ausgeführt und nennt den messbaren Anteil |
| Ton finden, der um viele Sekunden falsch liegt | gut, aber nicht vollständig | Messreihe unten |
| Beschädigte oder unvollständige Quellen | gut, noch jung | zwei echte defekte Dateien, neue Tests |
| Stark gekürzte oder umgestellte Fassungen | brauchbar, bitte anhören | wenige echte Filme |
| Ton ohne gemeinsame Geräusche (nur neue Musik und Sprache) | experimentell | ein echter Film, rund die Hälfte der Sätze nachweisbar richtig |
| Untertitel von DVD in Text umwandeln | gut | zwei DVDs, vier Sprachen, dazu 15 Minuten einer Blu-ray: 223 von 223 Einblendungen gelesen |
| 5.1 aus Stereo und Originalton | brauchbar | künstlich 10 bis 15 dB weniger fremde Musik, an einer VHS-Aufnahme nur 2 dB |
| Schwankendes Tempo begradigen | experimentell | künstlich auf etwa eine Zehntelsekunde genau, noch keine echte Aufnahme |
| Übersetzte Schilder ablesen, neue Referenz, mehrere Sprachen | experimentell | nur automatische Tests |
| Unverständliche Stellen und Übersetzung | experimentell | hängt am Sprachmodell |
| Fertiges Programm unter Windows | experimentell | Start, ffmpeg-Knopf, Selbsttest und Unterschriften auf x64 und ARM64 automatisch geprüft, ARM64 auch von Hand gestartet. Ein ganzer Film ist noch nicht belegt |
| NVIDIA-Unterstützung per Knopf | ungeprüft | Ablauf getestet, aber noch nie mit einer echten Karte |
| Oberfläche unter Linux | ungeprüft von Hand | nur automatische Tests |

## Wie genau liegt der Ton?

Aus künstlich zerschnittenen Filmen mit bekannter Lösung, je drei Durchläufe. Abweichung in Millisekunden.

| Fall | üblich (Median) | 95 % besser als | schlechteste Stelle |
|---|---|---|---|
| Saubere Quelle | unter 1 | unter 1 | unter 1 |
| Alte, verrauschte Aufnahme | unter 1 | unter 1 | 93 |
| Nur der Dialog ist anders | unter 1 | unter 1 | unter 1 |
| Aussetzer im Ton | unter 1 | unter 1 | 90 |
| Tempo schwankt (Videoband) | 7 | 37 | 82 |
| Nur am Bild zuzuordnen | 5 | 12 | 178 |
| Viele kurze Filmrisse | unter 1 | 80 | 120 |

Ab etwa 45 ms fällt ein Versatz auf. Bei schlechten Quellen kann das an einzelnen Stellen vorkommen. DubSplice nennt Stellen, bei denen es unsicher ist, aber nicht jede.

Nachmessen: `python tools/genauigkeit.py`

Alt gegen neu an ganzen Filmen: `python tools/vergleich.py` rechnet die Filme aus dem Prüfsatz mit dem letzten Commit und mit dem jetzigen Stand und meldet, wo Sätze fehlen, Dialoge versetzt sind oder mehr Original läuft

## Echte Filme

Note des Dub Doctors für die ersten 14 fertigen Filme, Quellen von VHS über DVD bis WEB:

| Note | Filme |
|---|---|
| 90 bis 100 | 6 |
| 80 bis 89 | 5 |
| 70 bis 79 | 1 |
| unter 70 | 2 |

Eine niedrige Note heißt oft: Der Fassung fehlen Szenen, die dann im Original laufen.

## Findet der Dub Doctor weit verschobenen Ton?

In 26 fertigen Filmen wurden je bis zu sechs Stücke von drei Minuten absichtlich um 10,3 Sekunden verschoben.

| | Ergebnis |
|---|---|
| Verschobene Stücke gefunden | 123 von 145 |
| Befunde ohne Verschiebung | 1 kurze Stelle in 26 Filmen, 2 Sekunden Versatz über 24 Sekunden. Eine zweite Messung bestätigt sie |
| Messbarer Anteil der Filme | 19 bis 99 %, in der Mitte 86 % |

Gefunden heißt: Die Stelle wird genannt, aber nicht immer in ganzer Länge. Bei Filmen mit wenig gemeinsamen Geräuschen bleibt mehr unentdeckt.

## Berichtigt DubSplice falsch gelegte Stellen selbst?

In 16 Filmen wurden je bis zu acht Stücke absichtlich um 0,4 bis 1,1 Sekunden verschoben, zusammen 8735 Sekunden.

| | Danach noch falsch |
|---|---|
| Nur Nachmessung an Geräuschen (bis 3.8) | 3390 s |
| Dazu Dialog und Geräusche gemeinsam (ab 3.8.1) | 3112 s |

Ohne künstliche Fehler änderte sich in diesen Filmen eine einzige Stelle. Was übrig bleibt, hat meist zu wenig gemeinsame Geräusche. Solche Stellen meldet DubSplice, wenn der Dialog versetzt wirkt.

## Geprüfte Formate

| | An echten Filmen | Nur im automatischen Test | Ungeprüft |
|---|---|---|---|
| Datei | MKV, MP4, AVI, MPG, TS, kurze Beispiele von WMV, ASF, MXF, EVO, DV und RealMedia, DVD-Ordner (PAL und NTSC), DVD-ISO (eine angepasst), Blu-ray-Ordner (einer, H.264 mit DTS-HD und AC-3), Blu-ray-ISO (aus diesem gebaut, UDF 2.50) | | Blu-rays mit mehreren Blickwinkeln oder 3D |
| Bild | H.264, HEVC, MPEG-2, XviD, bis 1080p, auch 1080i | HDR10 in Lang- und Kurzfassung | 4K, HLG, Dolby Vision |
| Ton lesen | AC3, E-AC3, AAC, MP2, MP3, bis 5.1 | FLAC, DTS (Kern), Opus, WAV, bis 7.1 | DTS-HD, TrueHD, Atmos |
| Ton schreiben | AC3, E-AC3 | FLAC, AAC, Opus, MP3, WAV, DTS (Kern) | |

Beim Anpassen wird das Bild nur kopiert. Neu kodiert wird es nur bei eigenen Werkzeugen: Langfassung und Kurzfassung, Bild ausbessern, Werbung herausschneiden. Bei H.264 und H.265 betrifft das außer beim Ausbessern nur die eingesetzten Szenen und wenige Bilder an den Schnitten.

## Automatische Tests

Über 500 Tests laufen vor jedem Commit auf dem Mac und bei jeder Änderung am Programm unter [Windows und Linux](https://github.com/Mrhexan/DubSplice/actions/workflows/tests.yml).

## Bekannte Grenzen

- Die Kontrolle misst an denselben Dateien wie die Zuordnung. Ein Fehler in der Quelle kann beide täuschen, deshalb zählt auch das Bild.
- Der Dub Doctor misst an gemeinsamen Geräuschen und Musik. Wo beide Fassungen nichts gemeinsam haben, kann auch ein grober Fehler unbemerkt bleiben. Deshalb nennt er den messbaren Anteil.
- Der Schnelltest hält sehr stark gekürzte Fassungen manchmal für einen anderen Film.
- Fehlt im deutschen Ton eine Szene, bleibt sie im Original. DubSplice erfindet keine Stimmen.
- Aus Stereo allein wird kein echter Raumklang. Mit einem Original in 5.1 lässt er sich nachbauen, je älter die Aufnahme, desto schlechter.
- Kopiergeschützte DVDs und Blu-rays liest DubSplice nicht.

## Technische Offenheit

| Frage | Antwort |
|---|---|
| Braucht es Internet? | Nur zum Einrichten (Programme, Sprachmodell). Danach läuft alles auf dem eigenen Rechner |
| Werden Filme hochgeladen? | Nein. Übersetzung mit DeepL und Filmdaten von TMDB sind freiwillig und schicken nur Text |
| Kostet es etwas, braucht es ein Konto? | Nein |
| Welche KI steckt drin? | Whisper für die Spracherkennung, Größe wählbar. Andere Anbieter lassen sich noch nicht einsetzen |
| Offene Dateiformate? | Projekt und Manifest sind lesbares JSON. Beschrieben ist bisher nur die [Schnittstelle](API.md) |
| Erweiterungen (Plugins)? | Gibt es noch nicht. Eigene Skripte können Kommandozeile und Schnittstelle benutzen |
| Lizenz | GPL 3, baut auf [DubSync](https://github.com/xXMoMoHXx/DubSync) auf |

## Einen Fehler melden

Hilfreich sind Zeitangabe, Art der Quellen und der Fehlerbericht aus dem Programm. Er enthält keine Filme, keinen Benutzernamen und keine Ordner, aber die Dateinamen der Filme. **Bitte nie Filme oder Tonspuren hochladen.**
