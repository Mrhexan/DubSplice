# Mithelfen

Schön, dass du etwas beitragen willst. Am meisten helfen gute Fehlerberichte zu echten Filmen.

## Einen Fehler melden

1. Prüfe, ob er mit der neuesten Fassung noch auftritt.
2. Öffne ein [Issue](https://github.com/Mrhexan/DubSplice/issues) und nenne Zeitangabe, Art der Quellen (DVD, VHS, TV) und was du erwartet hast.
3. Hänge den Fehlerbericht aus dem Programm an. Er enthält keinen Benutzernamen und keine Ordner, aber die Dateinamen der Filme.

**Lade nie Filme, Tonspuren oder Ausschnitte hoch**, auch keine kurzen. Oft reicht eine Beschreibung, um den Fall mit künstlichem Ton nachzubauen.

## Programmieren

```bash
git clone https://github.com/Mrhexan/DubSplice.git
cd DubSplice
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python tests
```

Wo was steht, erklärt [agent.md](agent.md). Warum etwas so ist, steht in [decision.md](decision.md).

- Ändert sich am Zuordnen, Schneiden oder Prüfen etwas, vorher `python tools/vergleich.py` laufen lassen. Kein Film darf schlechter werden.
- Oberfläche, Meldungen und Kommentare sind deutsch. Neue Texte der Oberfläche und Meldungen des Programms brauchen eine Zeile in `dubsplice/web/en.json`, was fehlt, zeigt `python tools/texte.py --offen`.
- Jeder behobene Fehler bekommt einen Test, der ohne die Änderung fehlschlägt.
- Testfilme werden im Test erzeugt, nie mitgeliefert.
- Was der Browser kann, kann auch die Kommandozeile, und umgekehrt.
- Alles läuft auf dem eigenen Rechner. Funktionen, die Filme oder Ton hochladen, werden nicht aufgenommen.
- Neue Abhängigkeiten nur, wenn es ohne nicht vernünftig geht.
- Ein Pull Request behandelt ein Thema. Vorher müssen alle Tests bestehen.

## Gute erste Aufgaben

- Einen Film mit einem Format prüfen, das in der [Qualitätsseite](QUALITAET.md) als ungeprüft steht (4K, HDR, DTS-HD, TrueHD)
- Die Oberfläche unter Windows oder Linux von Hand durchgehen
- Eine unverständliche Meldung verbessern
- Die Projektdatei `.dubsplice.json` beschreiben

Beiträge stehen wie das ganze Programm unter der GPL 3.
