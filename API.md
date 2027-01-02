# Schnittstelle für eigene Skripte

Die Browser-Oberfläche spricht mit DubSplice über eine kleine HTTP-Schnittstelle. Eigene Skripte können sie mitbenutzen. Sie ist nur auf dem eigenen Rechner erreichbar.

> Die Schnittstelle gehört zur Oberfläche und kann sich mit jeder Fassung ändern. Für einfache Aufgaben ist die Kommandozeile (`python -m dubsplice --help`) die bessere Wahl.

## Anmelden

Läuft DubSplice im Browser, steht im Einstellungsordner die Datei `browser.json` mit `port` und `key`. Der Schlüssel wird alle drei Monate erneuert und gehört in jede Anfrage:

```python
import json, os, urllib.request
ort = os.path.expanduser("~/Library/Application Support/DubSplice/browser.json")      # Windows: %APPDATA%
d = json.load(open(ort))

def api(name, daten=None):
    r = urllib.request.Request(f"http://127.0.0.1:{d['port']}/api/{name}", None if daten is None else json.dumps(daten).encode(),
                               {"X-DubSplice": d["key"], "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r))

print(api("state")["jobs"])
api("add", {"en_path": "/Filme/film.mkv", "de_path": "/Filme/alt.avi", "out_dir": "/Filme/fertig", "review": False})
```

Lesen geht mit `GET`, Ändern mit `POST` und JSON. Fehler kommen als `{"error": "…"}` mit Status 400.

## Die wichtigsten Aufrufe

| Aufruf | Zweck |
|---|---|
| `GET state?since=0` | Aufträge, Fortschritt, Protokoll, offene Fragen |
| `GET config` | Einstellungen, Profile, erlaubte Werte |
| `GET inspect?path=…` | Spuren einer Datei |
| `POST add` | Auftrag einreihen. Felder wie in den Einstellungen, dazu `en_path`, `de_path`, `out_dir`, `out_name` |
| `POST cancel`, `retry`, `remove`, `shift` | Auftrag abbrechen, wiederholen, entfernen, verschieben (`job`, bei `shift` auch `by`) |
| `POST pause` | Anhalten und weiterrechnen (`on`) |
| `POST answer` | Rückfrage beantworten (`id`, `value`) |
| `POST pairs`, `pairs_add`, `watch` | Filmordner zuordnen, einreihen, überwachen |
| `POST doctor`, `rate`, `compare` | Prüfen, bewerten, vergleichen. Ergebnis über `GET side` |
| `GET history` | Fertige Filme mit Diagnose |
| `POST issue` | Stand oder Notiz eines Befunds (`id`, `issue`, `state`: open, done, later, wrong, `note`) |
| `POST handoff` | Paket zum Weitergeben (`id`, `sources`). Ergebnis über `GET side` |
| `POST hours` | Rechenzeit (`on`, `from`, `to` in vollen Stunden) |
| `POST join` | Teile einer Aufnahme verbinden (`path`). Ergebnis über `GET side` |
| `GET sound` | Hörprobe um `t`. `which`: `new`, `ref`, `adj` oder `both` (links Original, rechts neu). `cut`, `at`: so, als läge dieser Schnitt dort |
| `GET lines` | Was um `t` gesagt wird: `subs` (Untertitel der Referenz), `ref`, `adj` (Mitschrift) |
| `GET play` | Ab `t` fortlaufend abspielen (MP4-Strom). `which`: new, ref oder adj, `split=1`: beide Fassungen nebeneinander |
| `GET anchor_say` | Wo sagt die anzupassende Fassung ein Wort oder einen Satz (`text`)? Vorschläge für die Stelle `a` bis `b` wie bei `anchor_find`, dazu `b` (Ende des Worts), `at` und die Zeile. Beim ersten Mal wird der Ton mitgeschrieben |
| `GET long_seam` | Ein Übergang der Lang- oder Kurzfassung (`what`: long, short oder ads, `scene`, `edge`: start oder end, `s`, `e`, `p` in Bildern): die Bilder davor und danach, mit `play=1` als MP4 |
| `GET both` | Beide Bilder nebeneinander, sechs Sekunden (MP4) |
| `POST drop_edit` | Eine eigene Änderung zurücknehmen (`id` aus `mine`) |
| `POST stock` mit `what: advice` | Auswertung des Bestands: `kind` = `missing`, `series`, `second`, `again` oder `check`, Ergebnis `lines` über `GET side` |
| `POST stock_hide`, `POST spot` | Film ausblenden (`path`, `state`: `done`, `no`, `show`), tägliche Stichprobe (`on`) |
| `GET ocr_list`, `GET ocr_pic`, `POST ocr_fix` | Umgewandelte Untertitel durchsehen und berichtigen (`i`, `text`) |
| `POST steady` | Leiernden Ton eines fertigen Films (`id`) glätten |
| `GET english` | Wörter und Muster für die englische Oberfläche. Antworten der API selbst sind immer deutsch |
| `POST get_ffmpeg` | ffmpeg laden, Fortschritt und Ergebnis über `GET side`. `GET config` nennt mit `get_ffmpeg`, ob es fehlt und wie groß es ist |
| `POST get_cuda` | NVIDIA-Bibliotheken laden (Windows). `GET config` nennt mit `get_cuda`, ob eine Karte da ist und sie fehlen |
| `POST sample`, `POST sample_drop` | Beispielfilm für den Einstieg erzeugen (Ergebnis `en`, `de` über `GET side`) und wieder löschen |
| `POST tip` | Vorschlag eines KI-Programms (`id` aus `tips` in `GET history`) annehmen (`on`) oder ablehnen |
| `GET update`, `POST update_load`, `POST update_restart` | Neue Version suchen, laden (Fortschritt über `GET side`), austauschen und neu starten. Nur im fertigen Programm |
| `POST news_seen` | „Was ist neu?“ gelesen. Die Texte stehen in `GET config` unter `news` |
| `GET proof`, `POST proof`, `POST proof_now` | Prüfsatz: Stand, Film aufnehmen oder herausnehmen (`id`, `on`), jetzt nachrechnen |
| `GET doctor_english`, `GET packets` | Zum zuletzt geprüften Film: Bericht auf Englisch, Datenrate und Bilddauer |
| `POST signs`, `POST demo`, `POST with_ref` | Zu einem fertigen Film (`id`): Schilder ablesen, Vorher-Nachher-Clip, mit anderer Referenz (`ref`) neu aufbauen |
| `POST aside` | Film im Editor schließen, der Stand kommt ins Projekt. Ein wartender Auftrag beginnt, `POST resume` öffnet ihn wieder |
| `GET peek` | Zehn Sekunden aus einer Datei (`path`, `track`, `t`) |
| `GET setup`, `POST setup` | Einrichtung lesen und ändern: `lang` (gewünschte Sprache), `out` (fester Zielordner, leer löscht ihn), `auto`, `poster`, `imdb` (Filmdaten), `seen`. Nur Angegebenes ändert sich, geladen wird dabei nichts |
| `GET history_times` | Zuordnung eines fertigen Films (`id`) ohne Namen, Ordner und Ton. `whole=1`: das ganze Projekt mit Prüfpunkten und Antworten, ebenso ohne Namen |
| `POST seen` | Merken, bis wohin ein fertiger Film (`id`) geschaut wurde (`t`, 0 vergisst es) |
| `POST pins` | Lesezeichen eines fertigen Films setzen: `pins` = `[{t, note}]` |
| `GET report_look` | Fehlerbericht zusammenstellen und zeigen: `files` mit Name, Größe und Text. Mit `id` und `t` nur eine Stelle |
| `POST wish` | Wunsch an den Empfänger des Zugangscodes schicken (`title`, `text`, `who`) |
| `POST report_send` | Den gezeigten Bericht an den Empfänger des Zugangscodes schicken (`note`, `who`) |
| `POST overview` | Übersicht aller fertigen Filme als Seite schreiben und öffnen |
| `GET history_still` | Kleines Bild eines fertigen Films (`id`) an der Stelle `t` |
| `GET history_spot` | Stelle `t` eines fertigen Films (`id`) als Zahlen für einen Fehlerbericht, `note`: eigener Text |
| `POST studio` | Paket fürs Tonstudio zu einem fertigen Film (`id`, auf Wunsch `folder`). Ergebnis über `GET side`: `text` |
| `POST times` | Fremde Zuordnung (`data`: Text der Datei) auf `en_path` und `de_path` anwenden. Ergebnis über `GET side`: `project`, `spots`, `moved`, `text` |
| `POST history_take` | Ergänzte Fassung (`id`) an die Stelle der bisherigen setzen, diese kommt in den Papierkorb |
| `POST recut` | Bild eines fertigen Films (`id`) nach dem Schnitt der Synchronfassung neu zusammensetzen. `check`: nur nachsehen, `keep`: Zeiten mit eigenem Bild wie `0:00-1:52`. Ergebnis über `GET side`: `text`, `share`, `worth`, `name` |
| `POST history_fix` | Korrekturen an einem fertigen Film (`id`) zusammen einbauen: `places` = `[[von, bis], …]` mit Originalton, `shifts` = `[[Zeit, ms später], …]` je Szene |
| `GET history_lines` | Was in den zehn Sekunden um `t` gesagt wird: `dub`, `orig` |
| `POST tell` | Wofür Nachrichten kommen: `done`, `error`, `waiting`, `progress`, dazu Ruhezeit mit `quiet`, `from`, `to` |
| `POST mains` | `on`: nur am Strom rechnen, `anyway`: diesmal trotzdem weiter |
| `POST update_auto` | `on`: einmal in der Woche nach einer neuen Version sehen |
| `GET film_card` | Kurzinfos zu einem Film (`id` oder `path`): Regie, Darsteller, Genre, Inhalt |
| `GET film_posters`, `GET film_poster`, `POST film_poster` | Alle Plakate nennen, eines ansehen, eines nehmen (`path`) |
| `POST discs` | Viele DVDs: `what` = `list` (Titel aller Scheiben in `places`) oder `read` (`picks` = `[[Pfad, Nummer, [Tonspuren], [Untertitel]]]` nach `out` auslesen; die Nummern der Spuren nennen, was wegbleibt; `small`: nur der Ton zählt, das Bild wird klein) |
| `GET dvd_clip` | Ein paar Sekunden eines Titels als MP4: `path`, `title`, `part` (0 bis 1), `audio` (Nummer der Tonspur) |
| `POST even` | Aufnahme begradigen und den Film damit neu anpassen: `id` eines fertigen Films oder `job` eines geschlossenen Auftrags |
| `POST season` | Ganze Staffel: `what` = `plan` (Folgen in `folder` denen in den Ordnern `refs` zuordnen) oder `read` (die Folgen `codes` auslesen und nach `out` einreihen), `settings`, `names` (Folgentitel nachschlagen, danach benennen und in Staffelordner legen) |
| `POST clean`, `POST clean_drop` | Aufräumen: `what` = `scan` (was wird noch gebraucht?), `plan`, `sort` (Ordner je Titel), `group` (Projekt, Bericht und Hörproben je Film in den Unterordner), `offload` (gebrauchte Quellen aus `scan` nach `to` auf eine andere Platte), `folder`, `paths`, `to`. `clean_drop` legt Genanntes in den Papierkorb, nur was `scan` als frei gemeldet hat |
| `GET wishlist` | Suchliste fehlender Tonquellen als CSV (`lang`) |
| `POST marks` | Ab wann eine Note gut (`good`) und schwach (`weak`) ist |
| `POST odd` | Hinweise vor dem Start: dieselben Angaben wie bei `POST add`, Ergebnis `notes` |
| `GET needed` | Fertige Filme, die aus der Datei `path` entstanden |
| `POST memo` | Notiz zu einem fertigen Film (`id`, `text`) |
| `POST history_drop` | Fertige Filme (`ids`) aus der Liste nehmen, samt Protokoll des letzten Auftrags. Alle Dateien bleiben. Antwort: `n` |
| `POST history_move`, `POST history_find` | Film samt Zubehör nach `folder` verschieben, verschobene Filme in `folder` wiederfinden (über `GET side`) |
| `POST use_profile`, `POST limit` | Profil `name` für alle wartenden Aufträge, Höchstdauer in Stunden (`hours`, 0 = keine) |
| `POST refill` | Im zuletzt geprüften Film an `places` `[[von, bis], …]` den Originalton nehmen und ihn neu schreiben, ohne neue Analyse |
| `POST read_subs` | Bild-Untertitel in Text umwandeln (`film`, `track` ab 0). Ergebnis über `GET side`: `text`, `path` |
| `POST straighten` | Aufnahme mit schwankendem Tempo begradigen (`en_path`, `en_track`, `de_path`, `de_track`). Ergebnis über `GET side`: `text`, `path` (leer, wenn das Tempo gleichmäßig ist) |
| `POST surround` | 5.1-Spur zu einem fertigen Film (`id`). Ergebnis über `GET side` |
| `GET sentences?at=&odd=&text=` | Satzliste der offenen Kontrolle |
| `POST gapsubs` | Untertitel für Stellen im Original (`id`). Ergebnis über `GET side`, `look` enthält jede Zeile mit Zeit, Text und Original |
| `GET filetools`, `POST filetool` | Kleine Werkzeuge: Beschreibung aller mit ihren Feldern, und eines ausführen (`tool`, `path`, dazu die Felder). Ergebnis über `GET side` |
| `GET cover_find` | Film zu einer Datei bei TMDB suchen (`path`, `title`): Titel, Jahr, Kennungen, Plakate |
| `GET peaks` | Tonkurve einer Datei zwischen `a` und `b` Sekunden, `n` Werte von 0 bis 1 |
| `GET landing` | Wo ein Schnitt bei `t` ohne Neukodieren landet (`path`) |
| `GET flows`, `POST flow` | Abläufe: `what=save` (`name`, `steps`), `run` (`id`, `files` oder `folder`), `watch` und `unwatch` (`folder`), `drop` |
| `GET toolog`, `POST toolundo` | Was die Werkzeuge geschrieben haben, und einen Eintrag (`id`) in den Papierkorb legen |
| `POST tracks` | Spuren vieler Dateien ordnen. `what=plan` mit `folder`, `audio`, `subs`, `subs_mode`, `first`, `unknown`, `video`, `names`, `comments`, `doubles`, `clean` zeigt den Plan, `what=do` mit `paths` und `replace` führt ihn aus. Ergebnis über `GET side` |
| `POST refresh` | Eine Tonspur ohne Anpassen verbessern (`path`, `track`, `hum`, `whistle`, `clicks`, `clip`, `noise` leer, `light` oder `strong`, `tones` in Hz, `spans` wie `0:10:00-0:12:30`). Mit `trial` und `t` nur eine Hörprobe. Ergebnis über `GET side` |
| `GET fresh_wav` | Hörprobe dazu: `which` ist `vorher`, `nachher` oder `entfernt` |
| `GET gapsubs_look`, `POST gapsubs_save` | Diese Untertitel durchsehen (`id` oder `path`) und verbessert speichern (dazu `out` und `cues` mit `a`, `b`, `text`) |
| `POST long` | Langfassung zu einem fertigen Film (`id`, `sure`: nur bildgenau verortete Szenen, `what`: list oder shortlist nennt die Szenen für Lang- und Kurzfassung mit Nummer, short oder mend für Kurzfassung und Bild ausbessern, `adlist` vermutete Werbung, `titlelist` andere Schrift im Bild mit beiden Bildern, `titles` übernimmt die Stellen aus `spans`, `project` legt die Langfassung als Schnittprojekt an, `pick`: nur diese Nummern, `whole`: das ganze Bild neu kodieren, `trim`: von Hand nachgestellt, {Nummer: [Anfang, Ende, Stelle]} in Bildern). Ergebnis über `GET side` |
| `POST cuts` | Schnittbericht zu einem fertigen Film (`id`, `texts`) |
| `POST repair` | Den zuletzt geprüften Film als Auftrag zum Reparieren einreihen |
| `POST collection` | Werkzeuge für Ordner (`what`: archive, catalog, doctor, same, matrix, find; `folder`, `folder2`, `text`) |
| `GET stock`, `POST stock` | Filmbestand: Ordner darin; einlesen und Paare vorschlagen (`what`: read, pairs, news, versions, imdb; `folder`, `lang`, `eye`). Ergebnis über `GET side` |
| `POST stock_find`, `stock_forget` | Bestand durchsuchen (`text`), Ordner herausnehmen (`folder`) |
| `POST subs` | Untertitel ausrichten und prüfen (`film`, `paths`). Ergebnis über `GET side` |
| `POST markers` | Befunde als Marker-Datei (`id`, `kind`: audacity, edl oder csv) |

## Bescheid bekommen statt nachfragen

Unter „Medienserver Bescheid geben“ lässt sich eine eigene Adresse eintragen. Nach jedem Film kommt dorthin:

```json
{"event": "finished", "program": "DubSplice", "file": "Film.mkv", "light": "grün", "summary": "Alles in Ordnung, nichts zu tun.", "minutes": 5.2, "time": "2026-12-25T02:10:00"}
```

## MCP

`DubSplice.pyw --mcp` spricht JSON-RPC über Standard-Ein- und -Ausgabe, liest nur und ohne laufenden Browser-Dienst. Unterstützt werden 2026-07-28 und die älteren Fassungen mit `initialize`.

| Werkzeug | Zweck |
|---|---|
| `search_library` | Filmbestand durchsuchen (`words`, `limit`) |
| `library_advice` | Bestand auswerten: `kind` = `missing`, `series`, `second` oder `again`, dazu `language` |
| `finished_films` | Fertige Filme mit Kennung und Note (`words`, `worst_first`, `limit`) |
| `film_report` | Befunde, Ursachen und Empfehlungen zu einem Film (`film` = Kennung oder Teil des Namens) |
| `place_details` | Eine Stelle genauer (`film`, `time`): Quelle, Lautstärke, Versatz, Mitschrift, mit `pictures` auch Standbilder |
| `propose_change` | Vorschlag ablegen (`film`, `reason`, `places` wie `0:18:15-0:18:26`, `settings`). Ändert nichts, bis der Nutzer im Browser annimmt |
| `check_film` | Dub Doctor neu rechnen, etwa eine Minute (`path`, `picture`) |
