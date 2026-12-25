"""Regeln für die Spuren einer Filmdatei: Was macht der Player beim Öffnen, und worüber stolpern manche Geräte?"""
from . import translate as TR

HARD = {"flac": "FLAC", "dts": "DTS", "truehd": "TrueHD", "opus": "Opus", "pcm_s16le": "PCM", "pcm_s24le": "PCM"}


def check(info):
    """[dict(level, title, cause, advice, places=[])] – level wie in diagnose.py: 0 = gut zu wissen, 1 = anhören."""
    out = []
    A, S = info["audio"], info["subs"]
    name = lambda x: x["title"] or (TR.lang_name(TR.lang_from_tag(x["lang"])) if TR.lang_from_tag(x["lang"]) else f"Spur {x['rel'] + 1}")

    def add(level, title, cause, advice):
        out.append(dict(level=level, title=title, cause=cause, advice=advice, places=[]))
    std = [a for a in A if a["default"]]
    if any("comment" in a["flags"] or "visual_impaired" in a["flags"] for a in std):
        add(1, "Beim Öffnen läuft eine Kommentar- oder Hörfassung", "Sie ist als Standard eingetragen.", "Beim Schreiben eine andere Spur als Standard wählen (Spuren ordnen).")
    if len(std) > 1:
        add(0, f"{len(std)} Tonspuren sind Standard", "Welche läuft, entscheidet der Player: " + ", ".join(name(a) for a in std) + ".", "Beim Schreiben genau eine als Standard wählen.")
    if len(A) + len(S) > 1:
        no = [name(x) for x in A + S if not TR.lang_from_tag(x["lang"])]
        if no:
            add(0, f"{len(no)} Spur{'en' if len(no) > 1 else ''} ohne Sprachangabe", ", ".join(no[:6]) + ". Player können sie nicht nach Sprache auswählen.", "Sprache beim Schreiben eintragen.")
    fo = [s for s in S if "forced" in s["title"].lower() and not s["forced"]]
    if fo:
        add(0, "Forced-Untertitel ohne Kennzeichen", "Sie heißen so, sind aber nicht so markiert. Der Player blendet sie dann nicht von selbst ein.", "Beim Schreiben das Kennzeichen „Forced“ setzen.")
    seen, same = set(), set()
    for k, xs in (("a", A), ("s", S)):
        for x in xs:
            key = (k, x["lang"], x["title"], x.get("channels"), x["codec"], x.get("forced"), tuple(f for f in x["flags"] if f != "default"))
            (same if key in seen else seen).add(key)
    if same:
        add(0, "Mehrere Spuren heißen gleich", "In der Auswahl des Players sind sie nicht zu unterscheiden.", "Beim Schreiben Namen vergeben.")
    first = (std or A[:1])[:1]
    if first and first[0]["codec"] in HARD:
        c = HARD[first[0]["codec"]]
        add(0, f"Nicht jeder Fernseher spielt {c} ab", f"Computer und Mediaplayer können {c}, manche Fernseher bleiben stumm.", "Für den Fernseher beim Schreiben AC3 wählen.")
    if any(k in (info.get("format_name") or "") for k in ("mp4", "mov")) and any(s["codec"] in ("hdmv_pgs_subtitle", "dvd_subtitle") for s in S):
        add(0, "Bild-Untertitel in einer MP4", "Die meisten Player zeigen sie nicht.", "MKV verwenden.")
    return out
