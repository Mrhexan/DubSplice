"""Der Bericht des Dub Doctors auf Englisch, zum Beispiel für ein Forum: Noten, Befunde und Zeiten. Ursachen und Ratschläge bleiben dem deutschen Bericht vorbehalten.

Übersetzt wird nach festen Mustern, ohne Sprachmodell. Ein Test wacht darüber, dass jeder Befund ein Muster hat."""
import re

from . import diagnose as DG

PARTS = {"Synchronität": "Sync", "Vollständigkeit": "Completeness", "Klang": "Sound", "Übergänge": "Transitions", "Lautstärke": "Loudness", "Bild": "Picture", "Untertitel": "Subtitles", "Datei": "File"}
GRADES = {"sehr gut": "very good", "gut": "good", "brauchbar": "fair", "schwach": "poor"}
LEVELS = {DG.ACT: "fix", DG.LISTEN: "check", DG.INFO: "note"}
LANGS = {"Deutsch": "German", "Englisch": "English", "Französisch": "French", "Spanisch": "Spanish", "Italienisch": "Italian", "Niederländisch": "Dutch", "Polnisch": "Polish", "Portugiesisch": "Portuguese", "Türkisch": "Turkish", "Russisch": "Russian",
         "Ukrainisch": "Ukrainian", "Tschechisch": "Czech", "Slowakisch": "Slovak", "Ungarisch": "Hungarian", "Rumänisch": "Romanian", "Bulgarisch": "Bulgarian", "Griechisch": "Greek", "Schwedisch": "Swedish", "Dänisch": "Danish", "Norwegisch": "Norwegian",
         "Finnisch": "Finnish", "Arabisch": "Arabic", "Japanisch": "Japanese", "Koreanisch": "Korean", "Chinesisch": "Chinese", "ohne Sprache": "no language", "Tonspur": "track"}
N = r"(einer|eine|ein|einmal|\d+)"
AT = rf"an {N} stellen?"
# (Muster, Englisch). Die Klammern des Musters stehen als {0}, {1} … bereit, die erste Zahl als {n}
RULES = [
    (r"Gewählte Stellen werden herausgeschnitten(?: \((\d+) %\))?", "Cutting out the chosen places ({0} %)"),
    (r"Herausgeschnitten: (\d+) Stellen?, zusammen (.+?)\. Zeitangaben im Bericht zählen im ganzen Film\.", "Cut out: {0} place(s), {1} in total. Times in the report refer to the whole film."),
    (r"Herausschneiden geht nur, wenn DubSplice den ganzen Film schreibt\. Die Tonspur ist vollständig\.", "Cutting out only works when DubSplice writes the whole film. The audio track is complete."),
    (r"Herausschneiden hat nicht geklappt, der Film ist vollständig: (.+)", "Cutting out failed, the film is complete: {0}"),
    (r"Nicht herausgeschnitten: (\S+) bis (\S+)\. Kurz davor oder dahinter fehlt das Schlüsselbild, an dem es ohne Neukodieren weitergehen könnte\.", "Not cut out: {0} to {1}. There is no keyframe nearby where the film could go on without re-encoding."),
    (rf"{N} stellen? (?:ist|sind) übersteuert", "Clipping in {n} place(s)"),
    (r"Knistern: etwa (\d+) Knackser je Stunde", "Crackle: about {0} clicks per hour"),
    (rf"{N} deutlicher? Knackser", "{n} loud click(s)"),
    (rf"{AT} läuft ein kurzes Stück Sprache doppelt", "A short piece of speech plays twice in {n} place(s)"),
    (rf"{N} Aussetzer, zusammen (.+)", "{n} dropout(s), {1} in total"),
    (rf"{AT} sind die Stimmen schlecht zu verstehen", "Dialogue hard to understand in {n} place(s)"),
    (rf"{N}(?: mal)? wechselt der Ton zwischen Mono und Stereo", "Switches between mono and stereo {n} time(s)"),
    (rf"{N}(?: mal)? ändert sich der Klang der neuen Spur dauerhaft", "Tone of the new track changes for good {n} time(s)"),
    (r"Links und rechts sind vertauscht", "Left and right are swapped"),
    (r"Die neue Spur klingt ([\d.,]+) Halbtöne zu (hoch|tief)", "Pitch of the new track is {0} semitones too {1}"),
    (r"Die Aufnahme leiert, die Tonhöhe schwankt um etwa ([\d.,]+) %", "Wow and flutter, pitch varies by about {0} %"),
    (r"Die ganze Spur liegt (\d+) ms zu (spät|früh)", "The whole track is {0} ms {1}"),
    (rf"{AT} liegt der Ton (leicht )?daneben, bis zu (\d+) ms", "Audio {1}out of sync in {n} place(s), up to {2} ms"),
    (rf"{AT} liegt der Ton weit daneben, bis zu ([\d.,]+) s", "Audio far out of sync in {n} place(s), up to {1} s"),
    (rf"{AT} weicht der Ton leicht ab, bis zu (\d+) ms", "Audio slightly off in {n} place(s), up to {1} ms, usually not noticeable"),
    (r"Über einen Verstärker spielt die neue Spur (\d+) dB (leiser|lauter) als gemessen", "On an amplifier the new track plays {0} dB {1} than measured (dialnorm)"),
    (rf"{AT} läuft der Originalton mitsamt Stimmen, zusammen (\d+) s", "Original audio with voices in {n} place(s), {1} s in total"),
    (rf"{AT} ist schon in der anderen Fassung der Originalton zu hören, zusammen (\d+) s", "The dub itself uses the original audio in {n} place(s), {1} s in total (songs, credits)"),
    (rf"{AT} fehlen Stimmen", "Missing voices in {n} place(s)"),
    (rf"{AT} wird (.+) gesprochen", "{1} is spoken in {n} place(s)"),
    (rf"{AT} liegen Musik oder Geräusche anders als im Original", "Music or sounds are laid differently than in the original in {n} place(s)"),
    (rf"{AT} liegt der Dialog daneben, (?:um|bis zu) (.+)", "Dialogue is out of sync in {n} place(s), by up to {1}"),
    (rf"{AT} setzt der Dialog zu anderen Zeiten ein als im Original", "Dialogue starts at different times than in the original in {n} place(s)"),
    (rf"{AT} läuft andere Musik als im Original", "Different music than in the original in {n} place(s)"),
    (rf"{N} stellen? (?:ist|sind) bis zu (\d+) dB (leiser|lauter) als der übrige Film", "{n} place(s) up to {1} dB {2} than the rest of the film"),
    (r"Die neue Spur ist insgesamt (\d+) dB (leiser|lauter) als das Original", "The new track is {0} dB {1} than the original overall"),
    # Klang der ganzen Spur
    (r"Die Spur ist \(fast\) stumm", "The track is (almost) silent"),
    (r"Es fehlen ([\d.,]+ s) Ton", "{0} of audio are missing"),
    (r"Stimmen nur bis ([\d.,]+ kHz), Musik und Geräusche bis ([\d.,]+ kHz)", "Voices only up to {0}, music and effects up to {1}"),
    (r"Klang (?:nur )?bis ([\d.,]+ kHz)", "Treble ends at {0}"),
    (r"Deutliches Rauschen", "Clearly audible hiss"), (r"Leichtes Rauschen", "Slight hiss"),
    (r"Stark übersteuert", "Heavily clipped"), (r"Laute Stellen sind abgeschnitten", "Loud passages are clipped"),
    (r"Die Kanäle sind gegeneinander verdreht", "Channels are out of phase"),
    (r"(Links|Rechts) ist (\d+) dB lauter", "{0} is {1} dB louder"),
    (r"Schiefer Tonkopf: (links|rechts) liegt ([\d.,]+) ms zurück", "Azimuth error: {0} lags by {1} ms"),
    (r"Die Kanäle der 5\.1-Spur sind vermutlich vertauscht", "Channels of the 5.1 track are probably swapped"),
    (r"Der mittlere Kanal ist fast leer", "The center channel is almost empty"),
    (r"Beim Mischen auf Stereo geht Ton verloren", "Audio is lost when downmixing to stereo"),
    (r"Netzbrummen bei (\d+) Hz", "Mains hum at {0} Hz"),
    (r"Dauernder Pfeifton bei ([\d,]+) kHz", "Constant whistling tone at {0} kHz"),
    (r"Stark komprimiert \((\d+) kbit/s\)", "Low bit rate ({0} kbit/s)"),
    (r"Kaum Unterschied zwischen laut und leise", "Hardly any dynamic range"),
    # Bild
    (r"Durchlaufendes Bild in (.+)", "Rolling picture in {0}"), (r"Standbild in (.+)", "Frozen picture in {0}"), (r"Langes Schwarzbild in (.+)", "Long black screen in {0}"),
    (r"Das Seitenverhältnis wechselt in (.+)", "Aspect ratio changes in {0}"), (r"Das Bild in (.+) ist vermutlich hochgerechnet", "The picture in {0} is probably upscaled"),
    (r"Klötzchen im Bild in (.+)", "Compression blocks in {0}"), (r"In (.+) lassen sich Bilder nicht fehlerfrei lesen", "Some frames in {0} have decoding errors"), (r"In (.+) fehlen (\d+) Bilder", "{1} frames are missing in {0}"),
    # Spuren
    (r"Beim Öffnen läuft eine Kommentar- oder Hörfassung", "A commentary or audio description track is the default"), (r"(\d+) Tonspuren sind Standard", "{0} audio tracks are flagged as default"),
    (r"Forced-Untertitel ohne Kennzeichen", "Forced subtitles without the forced flag"), (r"Mehrere Spuren heißen gleich", "Several tracks share the same name"), (r"Nicht jeder Fernseher spielt (.+) ab", "Not every TV plays {0}"),
    (r"Bild-Untertitel in einer MP4", "Bitmap subtitles in an MP4"), (r"(\d+) Spur(?:en)? ohne Sprachangabe", "{0} track(s) without a language tag"),
    # Untertitel
    (r"Umlaute oder Sonderzeichen sind kaputt", "Broken special characters"), (r"Der Text ist (.+), angegeben ist (.+)", "The text is {0} but tagged {1}"), (r"(\d+) Untertitel überlappen sich", "{0} subtitles overlap"),
    (r"(\d+) Untertitel stehen sehr kurz", "{0} subtitles are shown very briefly"), (rf"{N} Untertitel (?:liegt|liegen) hinter dem Ende des Films", "{n} subtitle(s) start after the end of the film"),
    (rf"{AT} fehlen Untertitel über längere Zeit", "Subtitles are missing for a longer time in {n} place(s)"),
]
WORDS = {"hoch": "high", "tief": "low", "spät": "late", "früh": "early", "leiser": "quieter", "lauter": "louder", "leicht ": "slightly ", "links": "left", "rechts": "right", "Links": "Left", "Rechts": "Right", "der Referenz": "the reference", "der anzupassenden Fassung": "the dubbed version", "diesem Film": "this film", "der Datei": "the file"}


def title(t):
    """Ein Befund auf Englisch, oder None, wenn kein Muster passt"""
    m = re.fullmatch(r"Untertitel (\d+) \((.+?)\): (.+)", t)
    if m:
        rest = title(m[3])
        return rest and f"Subtitles {m[1]} ({LANGS.get(m[2], m[2])}): {rest}"
    for p, en in RULES:
        m = re.fullmatch(p, t, re.I)
        if not m:
            continue
        g = [WORDS.get(x, x) if x else "" for x in m.groups()]
        g = [re.sub(r"(\d),(\d)", r"\1.\2", " and ".join(LANGS.get(w, w) for w in x.split(" und "))) for x in g]
        n = "1" if g and re.fullmatch(r"ein(e|er|mal)?", g[0], re.I) else g[0] if g else ""
        out = en.format(*g, n=n)
        one = n == "1"
        return re.sub(r"\(s\)", "" if one else "s", out)
    return None


def lines(r):
    """Bericht als Text, r wie aus doctor.check"""
    of = lambda x: LANGS.get(x, x)
    n = re.match(r"(\d+|eine) ", r["grade"])
    found = GRADES.get(r["grade"]) or (f"{1 if n[1] == 'eine' else n[1]} place(s) to listen to" if n else "nothing to listen to")
    own = r.get("own")
    out = [f"{r['name']}: {found if own else str(r['total']) + '/100 (' + found + ')'}, checked: {of(r['dub_name'])}" + (f", original: {of(r['orig_name'])}" if r["orig_name"] else "")]
    out += [] if own else [f"  {PARTS[p['name']]:<14}{'  -' if p['points'] is None else format(p['points'], '3d')}" for p in r["parts"]]
    for x in r["items"]:
        t = title(x["title"])
        if t:
            out.append(f"  [{LEVELS[x['level']]}] {t}" + (f" (at {DG.where(x['places'], 12)})".replace(" und ", " and ").replace("weitere", "more") if x["places"] else ""))
    return out + ["  Checked with DubSplice Dub Doctor"]
