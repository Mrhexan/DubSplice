"""Paket fürs Tonstudio: Bild, Originalton und Synchronfassung als einzelne, gleich lange Dateien, dazu ein fertiges Projekt zum Weiterarbeiten.

Schnittprogramme rechnen in ganzen Bildern. Ein Clip mit eigenem Versatz läge dort bis zu 20 ms daneben. Deshalb stehen die Stücke der Synchronfassung
schon auf den Abtastwert genau an ihrem Platz, abwechselnd in zwei durchgehenden Dateien und mit Überstand an beiden Enden: Jedes lässt sich ziehen, blenden und
verschieben. Der Ton ist unbearbeitet, die fertige Mischung liegt zum Vergleich dabei. Ordner und Pfade stehen in keinem der Projekte."""
import json
import os
import shutil
import subprocess
import zipfile
from fractions import Fraction
from xml.sax.saxutils import escape as x_

import numpy as np

from . import cutout as CO, diagnose as DG, doctor as DO, ff, issues as IS, losses as LS, projectfile as PF, tidyname as TN, titles as TT, translate as TR
from .jobs import Job, de_pre, safe_name

SR = 48000
HANDLE = 2.0            # s Überstand an jedem Ende
COPY = {"h264", "hevc"}                     # solches Bild passt unverändert in eine MP4-Datei


RED, YELLOW, GREY, BLUE = "#d93025", "#f6be1b", "#8a9097", "#3b7dd8"


# Schnittprogramme und ihre Projektdatei. Kürzel wie in jobs.Job.cutter. other: alles dabei, für jedes andere Programm
PROGRAMS = {"shotcut": ("Shotcut", "Projekt.mlt"), "shotcut1": ("Shotcut, alles auf einer Tonspur", "Projekt 1 Spur.mlt"), "resolve": ("DaVinci Resolve", "Projekt.xml"), "premiere": ("Premiere Pro", "Projekt.xml"),
            "nuendo": ("Nuendo oder Cubase, ab Version 14", "Projekt.dawproject"), "studioone": ("Studio One oder Bitwig", "Projekt.dawproject"), "reaper": ("Reaper", "Projekt.rpp"), "samplitude": ("Samplitude oder Sequoia", "Projekt.edl"),
            "other": ("Anderes Programm", "")}


def checklist(diag, pins=(), en=(), shift=0.0, off=0.0):
    """Prüfliste für die Zeitleiste: offene Befunde nummeriert, das Dringende rot und so benannt, der Hinweis als Kommentar. Dazu Szenen im Original und Lesezeichen.
    diag: Befunde, abgehakte (state) fallen weg. shift, off: so viel später liegen Film und Referenz auf der Zeitleiste. -> [dict(a, b, name, note, color)]"""
    # Zwei Befunde an derselben Stelle: nur nach der Zeit ordnen, Befunde selbst lassen sich nicht vergleichen
    todo = sorted(((p[0], max(p), x) for x in diag or () if x["level"] != DG.INFO and x.get("state", "open") in ("open", "later") for p in x["places"]), key=lambda t: t[:2])
    out = [dict(a=a + shift, b=b + shift, name=f"{i}/{len(todo)} " + ("Zuerst ansehen: " if x["level"] == DG.ACT else "") + x["title"], note=" ".join(t for t in (x.get("cause"), x.get("advice"), x.get("note")) if t), color=RED if x["level"] == DG.ACT else YELLOW) for i, (a, b, x) in enumerate(todo, 1)]
    out += [dict(a=a + off, b=b + off, name=f"Nicht synchronisiert, {b - a:.0f} s", note="", color=GREY) for a, b, _ in en if b - a >= 1]
    out += [dict(a=x["t"] + shift, b=x["t"] + shift, name="Lesezeichen" + (f": {x['note']}" if x["note"] else ""), note="", color=BLUE) for x in pins]
    return sorted((dict(m, a=max(0.0, m["a"]), b=max(0.0, m["b"])) for m in out), key=lambda m: m["a"])


class StudioError(ValueError):
    """Fehler, dessen Text der Nutzer sehen soll"""


def clips(segs):
    """Stücke der Synchronfassung, nahtlose mit gleichem Versatz als eines: [[a, b, d]], dazu Originalton [[a, b, dB]] und Stücke aus weiteren Fassungen [[a, b]]"""
    de, en, alt = [], [], []
    for s in segs:
        if s["src"] == "de":
            if de and abs(s["a"] - de[-1][1]) < 1e-3 and abs(s["d"] - de[-1][2]) < 5e-4:
                de[-1][1] = s["b"]
            else:
                de.append([s["a"], s["b"], s["d"]])
        elif s.get("alt"):
            alt.append([s["a"], s["b"]])
        elif s["src"] == "en":
            if en and abs(s["a"] - en[-1][1]) < 1e-3 and abs(s.get("gain", 0.0) - en[-1][2]) < 0.05:
                en[-1][1] = s["b"]
            else:
                en.append([s["a"], s["b"], s.get("gain") or 0.0])
    return de, en, alt


def lanes(de, end):
    """Abwechselnd auf zwei Spuren, mit so viel Überstand, wie der Nachbar derselben Spur lässt: je Spur [dict(a, b, lo, hi, d, n)]"""
    out = [[], []]
    for n, (a, b, d) in enumerate(de):
        out[n % 2].append(dict(a=a, b=b, d=d, n=n + 1))
    for lane in out:
        for i, c in enumerate(lane):
            before, after = lane[i - 1]["b"] if i else -1e9, lane[i + 1]["a"] if i + 1 < len(lane) else 1e9
            c["lo"], c["hi"] = max(0.0, c["a"] - min(HANDLE, (c["a"] - before) / 2)), min(end, c["b"] + min(HANDLE, (after - c["b"]) / 2))
    return out


def _writer(path, ch):
    return ff.popen([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-f", "f32le", "-ar", str(SR), "-ac", str(ch), "-i", "pipe:0", "-c:a", "pcm_s24le", "-rf64", "auto", path], stdin=subprocess.PIPE, stderr=subprocess.PIPE, **ff._POPEN_KW)


def _decode(cmd_in, rel, ch, out, total, say, pre=()):
    """Tonspur ganz als f32 in eine Datei lesen -> memmap[Werte, Kanäle]"""
    ff.run_progress([ff.FFMPEG, "-v", "error", "-nostdin", "-y", *cmd_in, "-map", f"0:a:{rel}", "-vn", "-sn", "-dn", "-af", ",".join([*pre, ff.resample_filter(SR), "aformat=sample_fmts=flt"]), "-ac", str(ch), "-f", "f32le", out], total, say)
    n = os.path.getsize(out) // (4 * ch)
    return np.memmap(out, np.float32, "r", shape=(n, ch)) if n else np.zeros((0, ch), np.float32)


def _place(path, ch, n, parts, say):
    """Datei mit n Werten schreiben. parts: [(Beginn im Ziel, Quelle, Beginn in der Quelle, Länge)] in Abtastwerten, nach Beginn geordnet und ohne Überschneidung"""
    p = _writer(path, ch)
    at, quiet = 0, np.zeros((SR * 10, ch), np.float32).tobytes()

    def still(k):
        while k > 0:
            m = min(k, SR * 10)
            p.stdin.write(quiet[:m * ch * 4])
            k -= m
    try:
        for to, src, frm, k in parts:
            if to < at:                         # sollte nicht vorkommen, Reihenfolge und Abstand sind vorher geklärt
                frm, k, to = frm + at - to, k - (at - to), at
            if frm < 0:
                to, k, frm = to - frm, k + frm, 0
            k = min(k, n - to, len(src) - frm)
            if k <= 0:
                continue
            still(to - at)
            for i in range(0, k, SR * 30):
                if ff.CANCEL.is_set():
                    raise ff.Cancelled()
                p.stdin.write(np.ascontiguousarray(src[frm + i:frm + min(k, i + SR * 30)]).tobytes())
            at = to + k
            say(at / n)
        still(n - at)
        p.stdin.close()
        if p.wait():
            raise StudioError("Eine Tondatei ließ sich nicht schreiben: " + p.stderr.read().decode(errors="replace")[:200])
    finally:
        if p.poll() is None:
            ff.kill(p)
            p.wait()


def _picture(src, v, out, dur, say):
    """Bild ohne Ton als MP4. H.264 und HEVC mit gleichmäßiger Bildfolge bleiben unverändert, alles andere wird neu kodiert."""
    fps = Fraction(v.get("fps") or "25")
    if v["codec"] in COPY:
        codec = ["-c:v", "copy", *(["-tag:v", "hvc1"] if v["codec"] == "hevc" else [])]
    else:
        codec = ["-vf", "yadif=deint=interlaced,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-r", str(fps), "-g", str(max(1, round(fps)))]
    ff.run_progress([ff.FFMPEG, "-v", "error", "-nostdin", "-y", *ff.inp(src), "-map", "0:V:0", "-an", "-sn", "-dn", "-map_chapters", "-1", *codec, "-video_track_timescale", str(fps.numerator if fps.numerator > 1000 else fps.numerator * 1000), "-movflags", "+faststart", out], dur, say)


def _rate(v):
    f = Fraction(v.get("fps") or "25") if v else Fraction(25)
    return f if 10 <= f <= 121 else Fraction(25)


def xmeml(title, fps, end, tracks, marks, size):
    """Projekt im Austauschformat von Final Cut Pro 7, das Premiere Pro und DaVinci Resolve öffnen. tracks: [dict(name, file, ch, on, video, clips=[(a, b, dB, Name)])], Zeiten in s.
    Ohne weitere Angabe liegt jeder Clip auf der Zeitleiste dort, wo er in seiner Datei steht. starts: wo die Clips in der Datei beginnen, secs: Länge der Datei"""
    base, ntsc = round(fps), "FALSE" if fps.denominator == 1 else "TRUE"
    rate, F, total = f"<rate><timebase>{base}</timebase><ntsc>{ntsc}</ntsc></rate>", lambda t: int(round(t * float(fps))), int(round(end * float(fps)))
    seen, ids = set(), {}

    def file(t):
        k = ids.setdefault(t["file"], f"file-{len(ids) + 1}")
        if k in seen:
            return f'<file id="{k}"/>'
        seen.add(k)
        media = f"<video><samplecharacteristics>{rate}<width>{size[0]}</width><height>{size[1]}</height></samplecharacteristics></video>" if t.get("video") else f"<audio><samplecharacteristics><depth>24</depth><samplerate>{SR}</samplerate></samplecharacteristics><channelcount>{t['ch']}</channelcount></audio>"
        return f'<file id="{k}"><name>{x_(t["file"])}</name><pathurl>{x_(t["file"])}</pathurl>{rate}<duration>{F(t["secs"]) if t.get("secs") else total}</duration><media>{media}</media></file>'
    n = [0]

    def clip(t, k, a, b, db, name, ch=1):
        n[0] += 1
        i, o = F(a), max(F(a) + 1, F(b))
        s = F(t["starts"][k]) if t.get("starts") else i
        whole = F(t["secs"]) if t.get("secs") else total
        level = f"<filter><effect><name>Audio Levels</name><effectid>audiolevels</effectid><effectcategory>audiolevels</effectcategory><effecttype>audiolevels</effecttype><mediatype>audio</mediatype><parameter><parameterid>level</parameterid><name>Level</name><valuemin>0</valuemin><valuemax>3.98109</valuemax><value>{min(3.98, 10 ** (db / 20)):.4f}</value></parameter></effect></filter>" if abs(db) > 0.05 and not t.get("video") else ""
        track = "" if t.get("video") else f"<sourcetrack><mediatype>audio</mediatype><trackindex>{ch}</trackindex></sourcetrack>"
        return (f'<clipitem id="clip-{n[0]}"><name>{x_(name)}</name><enabled>{"TRUE" if t["on"] else "FALSE"}</enabled><duration>{whole}</duration>{rate}<start>{i}</start><end>{o}</end><in>{s}</in><out>{s + o - i}</out>{file(t)}{track}{level}</clipitem>')
    video = "".join(f"<track>{''.join(clip(t, q, *c) for q, c in enumerate(t['clips']))}</track>" for t in tracks if t.get("video"))
    # Jeder Kanal einer Datei ist hier eine eigene Spur, so verlangt es das Format
    audio = "".join(f"<track>{''.join(clip(t, q, *c, ch=k + 1) for q, c in enumerate(t['clips']))}<enabled>{'TRUE' if t['on'] else 'FALSE'}</enabled></track>" for t in tracks if not t.get("video") for k in range(t["ch"]))
    mk = "".join(f"<marker><name>{x_(m['name'])}</name><comment>{x_(m['note'])}</comment><in>{F(m['a'])}</in><out>{F(m['b']) if m['b'] > m['a'] else -1}</out></marker>" for m in marks)
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n<xmeml version="4"><sequence id="sequence-1"><name>{x_(title)}</name><duration>{total}</duration>{rate}<timecode>{rate}<string>00:00:00:00</string><frame>0</frame><displayformat>NDF</displayformat></timecode>'
            f"<media><video><format><samplecharacteristics>{rate}<width>{size[0]}</width><height>{size[1]}</height></samplecharacteristics></format>{video}</video><audio><format><samplecharacteristics><depth>24</depth><samplerate>{SR}</samplerate></samplecharacteristics></format>{audio}</audio></media>{mk}</sequence></xmeml>\n")


def reaper(tracks, marks, fps):
    """Projekt für Reaper: dieselben Spuren und Clips, auf den Abtastwert genau"""
    q = lambda t: '"' + str(t).replace('"', "'").replace("\n", " ") + '"'
    out = ["<REAPER_PROJECT 0.1 \"6.0\" 0", f"  SAMPLERATE {SR} 0 0", f"  TIMEMODE 5 5 -1 {round(fps)} 0 0 -1"]
    out += [f"  MARKER {n} {m['a']:.6f} {q(m['name'])} 0" for n, m in enumerate(marks, 1)]
    for t in tracks:
        out += ["  <TRACK", f"    NAME {q(t['name'])}", f"    MUTESOLO {0 if t['on'] else 1} 0 0", f"    NCHAN {max(2, t.get('ch', 2) + t.get('ch', 2) % 2)}"]
        for a, b, db, name in t["clips"]:
            fade = 0 if t.get("video") or len(t["clips"]) == 1 else 0.01
            out += ["    <ITEM", f"      POSITION {a:.6f}", f"      LENGTH {b - a:.6f}", f"      SOFFS {a:.6f}", f"      FADEIN 1 {fade} 0", f"      FADEOUT 1 {fade} 0", f"      VOLPAN {10 ** (db / 20):.6f} 0 1 -1", f"      NAME {q(name)}",
                    f"      <SOURCE {'VIDEO' if t.get('video') else 'WAVE'}", f"        FILE {q(t['file'])}", "      >", "    >"]
        out.append("  >")
    return "\n".join([*out, ">"]) + "\n"


def samplitude(title, tracks):
    """Schnittliste von Samplitude. Zeiten in Abtastwerten, Datei und Zeitleiste sind bei uns gleich."""
    q, S = lambda t: str(t).replace('"', "'"), lambda t: int(round(t * SR))
    tracks = [t for t in tracks if not t.get("video")]
    files = list(dict.fromkeys(t["file"] for t in tracks))
    out = ["Samplitude EDL File Format Version 1.5", f'Title: "{q(title)}"', f"Sample Rate: {SR}", "Output Channels: 2", "", f"Source Table Entries: {len(files)}", *(f'   {i} "{q(f)}"' for i, f in enumerate(files, 1)), ""]
    for n, t in enumerate(tracks, 1):
        out += [f'Track {n}: "{q(t["name"])}" Solo: 0 Mute: {0 if t["on"] else 1}',
                "#Source Track Play-In     Play-Out    Record-In   Record-Out  Vol(dB)  MT LK FadeIn       %     CurveType                          FadeOut      %     CurveType                          Name",
                "#------ ----- ------------ ------------ ------------ ------------ -------- -- -- ------------ ----- ---------------------------------- ------------ ----- ---------------------------------- -----"]
        for a, b, db, name in t["clips"]:
            i, o, fade = S(a), S(b), 0 if len(t["clips"]) == 1 else min(480, S(b - a) // 2)
            out.append(f'{files.index(t["file"]) + 1:7d} {n:5d} {i:12d} {o:12d} {i:12d} {o:12d} {db:8.2f}  0  0 {fade:12d}     0 {chr(34)}*default{chr(34):<27} {fade:12d}     0 {chr(34)}*default{chr(34):<27} "{q(name)}"')
        out.append("")
    return "\r\n".join(out) + "\r\n"


def shotcut(title, fps, end, tracks, marks, size):
    """Projekt für Shotcut (MLT). Zeiten in Bildern, der Ton bleibt dabei genau: Datei und Zeitleiste haben denselben Nullpunkt"""
    F, total = lambda t: int(round(t * float(fps))), max(1, int(round(end * float(fps))))
    tc = lambda t: (lambda ms: f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}")(int(round(t * 1000)))
    prop = lambda k, v: f'<property name="{k}">{x_(str(v))}</property>'
    w, h = size
    shape = Fraction(w, h)
    top, lists, rows, mix = [], [], ['<track producer="background"/>'], []
    for n, t in enumerate(tracks, 1):
        at, items = 0, []
        for k, (a, b, db, name, *own) in enumerate(t["clips"]):              # own: Datei dieses Stücks, wenn sie nicht für die ganze Spur gilt
            i, o, me = max(at, F(a)), min(total, max(F(a) + 1, F(b))), f"c{n}_{k}"
            if o <= i:
                continue
            gain = f"<filter>{prop('level', f'{db:.2f}')}{prop('mlt_service', 'volume')}{prop('shotcut:filter', 'audioGain')}</filter>" if abs(db) > 0.05 and not t.get("video") else ""
            whole = max(1, F(t["secs"])) if t.get("secs") else total
            s = min(F(t["starts"][k]), whole - 1) if t.get("starts") else i
            only = prop("audio_index", -1) if t.get("video") else prop("video_index", -1)
            top.append(f'<chain id="{me}" out="{whole - 1}">{prop("length", whole)}{prop("eof", "pause")}{prop("resource", own[0] if own else t["file"])}{prop("mlt_service", "avformat-novalidate")}{only}{prop("shotcut:caption", name)}{gain}</chain>')
            items.append((f'<blank length="{i - at}"/>' if i > at else "") + f'<entry producer="{me}" in="{s}" out="{min(whole, s + o - i) - 1}"/>')
            at = o
        lists.append(f'<playlist id="playlist{n}">{prop("shotcut:video" if t.get("video") else "shotcut:audio", 1)}{prop("shotcut:name", t["name"])}{"".join(items)}</playlist>')
        rows.append(f'<track producer="playlist{n}"' + ("/>" if t.get("video") else f' hide="{"video" if t["on"] else "both"}"/>'))
        mix.append(f'<transition>{prop("a_track", 0)}{prop("b_track", n)}{prop("mlt_service", "mix")}{prop("always_active", 1)}{prop("sum", 1)}</transition>')
        if t.get("video"):
            mix.append(f'<transition>{prop("a_track", 0)}{prop("b_track", n)}{prop("mlt_service", "qtblend")}{prop("compositing", 0)}{prop("threads", 0)}{prop("disable", 1)}</transition>')
    mk = "".join(f'<properties name="{n}">{prop("text", m["name"])}{prop("start", tc(m["a"]))}{prop("end", tc(max(m["a"], m["b"])))}{prop("color", m["color"])}</properties>' for n, m in enumerate(marks))
    ch = 6 if any(t.get("ch", 0) > 2 for t in tracks) else 2
    return (f'<?xml version="1.0" encoding="utf-8" standalone="no"?>\n<mlt LC_NUMERIC="C" version="7.0.0" title="{x_(title, {chr(34): "&quot;"})}" producer="main_bin">'
            f'<profile description="" width="{w}" height="{h}" progressive="1" sample_aspect_num="1" sample_aspect_den="1" display_aspect_num="{shape.numerator}" display_aspect_den="{shape.denominator}" frame_rate_num="{fps.numerator}" frame_rate_den="{fps.denominator}" colorspace="709"/>'
            f'<playlist id="main_bin">{prop("xml_retain", 1)}</playlist><producer id="black" in="0" out="{total - 1}">{prop("length", total)}{prop("eof", "pause")}{prop("resource", 0)}{prop("aspect_ratio", 1)}{prop("mlt_service", "color")}{prop("mlt_image_format", "rgba")}{prop("set.test_audio", 0)}</producer>'
            f'<playlist id="background"><entry producer="black" in="0" out="{total - 1}"/></playlist>{"".join(top)}{"".join(lists)}<tractor id="tractor0" in="0" out="{total - 1}">{prop("shotcut", 1)}{prop("shotcut:projectAudioChannels", ch)}{prop("shotcut:projectFolder", 0)}'
            + (f'<properties name="shotcut:markers">{mk}</properties>' if mk else "") + f'{"".join(rows)}{"".join(mix)}</tractor></mlt>\n')


def one_track(tracks, name="Tonstücke"):
    """Bild und eine einzige Tonspur: alle hörbaren Stücke der Reihe nach. Sie stoßen aneinander, Überstand gibt es nur in den Dateien, dort lassen sie sich weiter aufziehen"""
    pic, on = [t for t in tracks if t.get("video")], [t for t in tracks if t["on"] and not t.get("video")]
    rows = sorted((a, b, db, n, t["file"]) for t in on for a, b, db, n in t["clips"])
    return pic + ([dict(name=name, file=on[0]["file"], ch=max(t["ch"] for t in on), on=True, clips=rows)] if rows else [])


def dawproject(title, tracks, marks):
    """Offenes Austauschformat für Nuendo und Cubase (ab 14), Studio One und Bitwig: (project.xml, metadata.xml). Die Tondateien liegen daneben, nicht darin"""
    from .version import VERSION
    q, tracks = lambda t: x_(str(t), {chr(34): "&quot;"}), [t for t in tracks if not t.get("video")]
    end = max(b for t in tracks for _, b, _, _ in t["clips"])
    build = [f'<Track contentType="audio" loaded="true" id="t{n}" name="{q(t["name"])}"><Channel audioChannels="{t["ch"]}" destination="summe" role="regular" solo="false" id="k{n}"><Mute value="{"false" if t["on"] else "true"}" id="m{n}" name="Mute"/>'
             f'<Pan max="1" min="0" unit="normalized" value="0.5" id="p{n}" name="Pan"/><Volume max="2" min="0" unit="linear" value="1" id="v{n}" name="Volume"/></Channel></Track>' for n, t in enumerate(tracks, 1)]
    build.append(f'<Track contentType="audio" loaded="true" id="t0" name="Summe"><Channel audioChannels="{max(t["ch"] for t in tracks)}" role="master" solo="false" id="summe"><Volume max="2" min="0" unit="linear" value="1" id="v0" name="Volume"/></Channel></Track>')
    lanes_ = []
    for n, t in enumerate(tracks, 1):
        one = len(t["clips"]) == 1
        cs = "".join(f'<Clip time="{a:.6f}" duration="{b - a:.6f}" contentTimeUnit="seconds" playStart="{a:.6f}" fadeTimeUnit="seconds" fadeInTime="{0 if one else 0.01}" fadeOutTime="{0 if one else 0.01}" name="{q(name)}">'
                     f'<Audio channels="{t["ch"]}" duration="{t["secs"]:.6f}" sampleRate="{SR}"><File path="{q(t["file"])}" external="true"/></Audio></Clip>' for a, b, _, name in t["clips"])
        loud = ""
        if any(abs(c[2]) > 0.05 for c in t["clips"]):       # einzelne Clips kennen hier keinen Pegel, deshalb als Automation der Spur
            loud = f'<Points unit="linear"><Target parameter="v{n}"/>' + "".join(f'<RealPoint time="{a:.6f}" value="{min(2.0, 10 ** (db / 20)):.4f}" interpolation="hold"/>' for a, _, db, _ in t["clips"]) + "</Points>"
        lanes_.append(f'<Lanes track="t{n}"><Clips>{cs}</Clips>{loud}</Lanes>')
    mk = f'<Markers timeUnit="seconds">{"".join(f"""<Marker time="{m['a']:.6f}" name="{q(m['name'])}" comment="{q(m['note'])}" color="{m['color']}"/>""" for m in marks)}</Markers>' if marks else ""
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    return (head + f'<Project version="1.0"><Application name="DubSplice" version="{VERSION}"/><Transport><Tempo max="666" min="20" unit="bpm" value="120" id="tempo" name="Tempo"/><TimeSignature denominator="4" numerator="4" id="takt"/></Transport>'
            f'<Structure>{"".join(build)}</Structure><Arrangement id="zeit"><Lanes timeUnit="seconds" id="spuren">{"".join(lanes_)}</Lanes>{mk}</Arrangement><Scenes/></Project>\n',
            head + f"<MetaData><Title>{x_(title)}</Title><Comment>DubSplice, {end:.0f} s</Comment></MetaData>\n")


HELP = ("Projekt.xml: für DaVinci Resolve und Premiere Pro (auch CS5 und CS6), dort importieren. Fragt das Programm nach den Dateien, diesen Ordner wählen.", "Projekt.mlt: für Shotcut, einfach öffnen.", "Projekt 1 Spur.mlt: ebenfalls für Shotcut. Dort liegen nur das Bild und eine Tonspur, auf der alle Stücke hintereinander stehen.", "Projekt.dawproject: für Nuendo und Cubase ab Version 14, Studio One und Bitwig. Importieren unter Datei, Importieren, DAWproject, die WAV-Dateien müssen im selben Ordner bleiben. Das Bild kommt in Nuendo und Cubase nicht von selbst mit: Danach Datei, Importieren, Videodatei wählen, Bild.mp4 nehmen, „Audio aus Video extrahieren“ auslassen und das Bild an den Anfang legen.",
        "Projekt.rpp: für Reaper, einfach öffnen.", "Projekt.edl: Schnittliste für Samplitude und Sequoia, dort in ein leeres Projekt importieren. Das Bild danach von Hand an den Anfang legen.",
        "Magix Video deluxe, TMPGEnc, Pro Tools und andere: alle WAV-Dateien und das Bild an den Anfang der Zeitleiste legen, sie sind gleich lang. Die Marker stehen in Marker.csv.", "",
        "Die Marker sind deine Prüfliste: offene Stellen mit Nummer, Dringendes mit „Zuerst ansehen“, dazu Szenen im Originalton und Lesezeichen. Was du in DubSplice abgehakt hast, fehlt hier.", "Die Stücke der Synchronfassung liegen abwechselnd auf A und B, mit bis zu 2 Sekunden Überstand an jedem Ende.", "Ihr Ton ist unbearbeitet, nur das Tempo ist angeglichen.", "Die fertige Mischung ist im Projekt stumm geschaltet.", "Alle WAV-Dateien: 48 kHz, 24 Bit.")


def paper(name, marks):
    """Prüfliste zum Ansehen, Ausdrucken und Abhaken: dieselben Stellen wie die Marker im Projekt"""
    rows = "".join(f'<tr><td class="b"></td><td>{ff.fmt_time(m["a"], ms=False)}</td><td>{x_(m["name"])}</td><td>{x_(m["note"])}</td></tr>' for m in marks)
    return ('<!DOCTYPE html>\n<html lang="de"><meta charset="utf-8"><title>' + x_(name) + '</title><style>body{font:14px/1.4 system-ui,sans-serif;margin:2em;color:#111}h1{font-size:1.4em}table{border-collapse:collapse;width:100%}'
            'th,td{text-align:left;vertical-align:top;padding:.4em .6em;border-bottom:1px solid #ccc}td:nth-child(2){white-space:nowrap;font-weight:600}.b{width:1em}.b::before{content:"";display:block;width:.9em;height:.9em;border:1.5px solid #111;margin-top:.2em}tr{break-inside:avoid}</style>'
            f"<h1>{x_(name)}</h1><p>Prüfliste, {len(marks)} Stellen. Dieselben Zeiten stehen als Marker im Projekt.</p><table><tr><th></th><th>Zeit</th><th>Was</th><th>Hinweis</th></tr>{rows}</table></html>\n")


def build(project, film="", out=None, diag=(), pins=(), start=0.0, say=lambda f, t="": None, only="", segs=None):
    """Paket schreiben. film: der fertige Film, für die Mischung. start: so viel fehlt ihm am Anfang der Referenz. only: nur für dieses Programm, siehe PROGRAMS.
    segs: Schnittliste, sonst die der Projektdatei. -> dict(folder, main, clips, original, size, text)"""
    with open(project, encoding="utf-8") as f:
        pj = json.load(f)
    try:
        CO.refuse(pj)
    except CO.CutError as e:
        raise StudioError(str(e)) from None
    j = pj["job"]
    en, de = TN.now(j["en_path"]), TN.now(j["de_path"])
    for p in (en, de):
        if not os.path.isfile(p):
            raise StudioError("Diese Quelle ist nicht mehr da, wo sie war: " + os.path.basename(p))
    pic = TN.now(j.get("video_path") or "") or en
    ei, gi, pi = ff.probe(en), ff.probe(de), ff.probe(pic)
    ea, ga, r = ei["audio"][j["en_track"]], gi["audio"][j["de_track"]], Fraction(*pj["ratio"])
    v = pi["video"][0] if pi["video"] else None
    fps = _rate(v)
    # Zeitachse des Pakets ist die des Bildes: Beginnt der Ton der Referenz später, rücken alle Stücke mit
    off = ea["start_time"] - (v.get("start_time") if v and v.get("start_time") is not None else ei["start_time"]) if pic == en and v else 0.0
    end = max(pj["E_dur"] + off, v.get("duration") or 0.0 if v else 0.0)
    n = int(round(end * SR))
    title, year = TT.label(os.path.basename(film or project))
    name = (safe_name(title) or "Film") + (f" ({year})" if year else "")
    ce, cg = min(ea["channels"], 8), min(ga["channels"], 8)
    mix = None
    if film and os.path.isfile(film):
        fi = ff.probe(film)
        k = DO.tracks(fi)[0]
        mix = (fi, k, min(fi["audio"][k]["channels"], 8))
    base = out or (os.path.dirname(os.path.abspath(film)) if film else PF.home(project))
    kind = PROGRAMS[only][0].split(",")[0].split(" oder ")[0] if only and only != "other" else "Schnittprojekt" if only else "Tonstudio"
    folder, k = os.path.join(base, f"{name} - {kind}"), 1
    while os.path.exists(folder):
        k += 1
        folder = os.path.join(base, f"{name} - {kind} {k}")
    need = n * 3 * (ce + 2 * cg + (mix[2] if mix else 0)) + n * 4 * max(ce, cg) + (os.path.getsize(pic) if v else 0)
    if shutil.disk_usage(base).free < need * 1.05 + 1e9:
        raise StudioError(f"Dafür braucht es etwa {need / 1e9:.0f} GB freien Platz. Wähle einen anderen Ordner oder räume auf.")
    de_, en_, alt = clips(pj["segs"] if segs is None else segs)
    if alt and not mix:                     # Ohne fertigen Film gibt es dafür keine Tondatei: Dort läuft das Original
        en_ = sorted([*en_, *([a, b, 0.0] for a, b in alt)])
    AB = lanes(de_, pj["E_dur"])
    ref, adj = TR.lang_name(j.get("ref_lang", "en")), TR.lang_name(j.get("adj_lang", "de"))
    names = dict(pic="Bild.mp4", ref=f"Original {ref}.wav", a=f"Synchron {adj} A.wav", b=f"Synchron {adj} B.wav", mix="Fertige Mischung.wav")
    made = False
    os.makedirs(folder)
    try:
        with ff.workdir("dubsplice_studio_", None) as tmp:
            E = G = M = None
            try:
                for side, key, x in ((en, j["en_track"], "en"), (de, j["de_track"], "de")):
                    for s_, k_, secs in pj.get("filled") or []:
                        if s_ == x and k_ == key:
                            ff.GAPS[ff._cache_key(side, key)] = secs
                fill = lambda p, k: ff.gap_filter(p, k)
                o = int(round(off * SR))
                raw = os.path.join(tmp, "ton.f32")
                E = _decode(ff.inp(en), j["en_track"], ce, raw, end, lambda f: say(0.12 * f, "Originalton"), fill(en, j["en_track"]))
                _place(os.path.join(folder, names["ref"]), ce, n, [(o, E, 0, len(E))], lambda f: say(0.12 + 0.08 * f, "Originalton"))
                E = None
                src, rel = de, j["de_track"]
                if pj.get("patched") and (h := LS.avi_holes(de, gi, ga)):
                    src, rel = os.path.join(tmp, "ganz.flac"), 0
                    LS.patch(de, ga, h, src, lambda f: say(0.2 + 0.05 * f, "Synchronfassung"))
                pre = [*fill(de, j["de_track"]), *de_pre(Job(en_path=en, en_track=0, de_path=de, de_track=j["de_track"], out_dir="", keep_pitch=bool(j.get("keep_pitch")), channel_map=j.get("channel_map") or ""), r, ga)]
                G = _decode(ff.inp(src), rel, cg, raw, end, lambda f: say(0.25 + 0.15 * f, "Synchronfassung"), pre)
                S = lambda t: int(round(t * SR))
                for q, (k, lane) in enumerate(zip("ab", AB)):
                    _place(os.path.join(folder, names[k]), cg, n, [(S(c["lo"]) + o, G, S(c["a"] + c["d"]) - (S(c["a"]) - S(c["lo"])), S(c["hi"]) - S(c["lo"])) for c in lane], lambda f, q=q: say(0.4 + 0.1 * (q + f), "Synchronfassung"))
                G = None
                if mix:
                    fi, k, cm = mix
                    M = _decode(ff.inp(film), k, cm, raw, end, lambda f: say(0.6 + 0.08 * f, "Fertige Mischung"))
                    fv = fi["video"][0] if fi["video"] else None
                    at = S(start) + S(fi["audio"][k]["start_time"] - (fv.get("start_time") if fv and fv.get("start_time") is not None else fi["start_time"]))
                    _place(os.path.join(folder, names["mix"]), cm, n, [(at, M, 0, len(M))], lambda f: say(0.68 + 0.07 * f, "Fertige Mischung"))
                    M = None
                if v:
                    _picture(pic, v, os.path.join(folder, names["pic"]), end, lambda f: say(0.75 + 0.24 * f, "Bild"))
            finally:
                E = G = M = None                            # sonst bliebe nach einem Abbruch die Tondatei offen, und Windows löscht sie dann nicht
        tr = []
        if v:
            tr.append(dict(name="Bild", file=names["pic"], ch=0, on=True, video=True, clips=[(0.0, end, 0.0, "Bild")]))
        for k, lane in zip("ab", AB):
            tr.append(dict(name=f"Synchron {adj} {k.upper()}", file=names[k], ch=cg, on=True, clips=[(max(0.0, c["a"] + off), c["b"] + off, 0.0, f"{adj} {c['n']}") for c in lane]))
        tr.append(dict(name=f"{ref}, wo nicht synchronisiert", file=names["ref"], ch=ce, on=True, clips=[(max(0.0, a + off), b + off, g, f"{ref} {i}") for i, (a, b, g) in enumerate(en_, 1)]))
        if alt and mix:
            tr.append(dict(name="Aus weiterer Fassung", file=names["mix"], ch=mix[2], on=True, clips=[(a + off, b + off, 0.0, "Weitere Fassung") for a, b in alt]))
        tr.append(dict(name=f"Original {ref}, ganz", file=names["ref"], ch=ce, on=False, clips=[(0.0, end, 0.0, f"Original {ref}")]))
        if mix:
            tr.append(dict(name="Fertige Mischung, zum Vergleich", file=names["mix"], ch=mix[2], on=False, clips=[(0.0, end, 0.0, "Fertige Mischung")]))
        found = DG.merge(list(diag))
        marks = checklist(IS.annotate(film, found) if film and os.path.isfile(film) else found, pins, en_, start + off, off)
        size = (int(v.get("width") or 1920), int(v.get("height") or 1080)) if v else (1920, 1080)

        def put(f, t):
            with open(os.path.join(folder, f), "w", encoding="utf-8", newline="") as g:
                g.write(t)
        main = PROGRAMS[only][1] if only else ""
        want = lambda f: not main or f == main
        for f, make in (("Projekt.xml", lambda: xmeml(name, fps, end, tr, marks, size)), ("Projekt.edl", lambda: samplitude(name, tr)), ("Projekt.rpp", lambda: reaper(tr, marks, fps)),
                        ("Projekt.mlt", lambda: shotcut(name, fps, end, tr, marks, size)), ("Projekt 1 Spur.mlt", lambda: shotcut(name, fps, end, one_track(tr), marks, size))):
            if want(f):
                put(f, make())
        put("Prüfliste.html", paper(name, marks))
        if want("Projekt.dawproject"):
            with zipfile.ZipFile(os.path.join(folder, "Projekt.dawproject"), "w", zipfile.ZIP_DEFLATED) as z:
                for f, t in zip(("project.xml", "metadata.xml"), dawproject(name, [dict(t, secs=end) for t in tr], marks)):
                    z.writestr(f, t)
        tc = lambda t: (lambda k: f"{k // (3600 * round(fps)):02d}:{k // (60 * round(fps)) % 60:02d}:{k // round(fps) % 60:02d}:{k % round(fps):02d}")(int(round(t * float(fps))))
        cell = lambda t: '"' + t.replace('"', "'").replace("\n", " ") + '"'
        put("Marker.csv", "\ufeffZeit;Timecode;Text;Hinweis\r\n" + "".join(f"{ff.fmt_time(m['a'])};{tc(m['a'])};{cell(m['name'])};{cell(m['note'])}\r\n" for m in marks))
        what = dict(pic="Das Bild ohne Ton", ref="Der ganze Originalton", a="Stücke der Synchronfassung, jedes zweite", b="Stücke der Synchronfassung, die übrigen", mix="So klingt der fertige Film")
        from .wording import english
        there = [(names[k], t) for k, t in what.items() if os.path.exists(os.path.join(folder, names[k]))]
        for f, tell in (("Liesmich.txt", str), ("Readme.txt", english)):
            put(f, "\r\n".join([name, "", *(tell(t) if t else "" for t in HELP if not main or not t.startswith("Projekt") and not t.startswith("Magix") and "fertige Mischung" not in t or t.startswith(main + ":")), "", *(f"{n}: {tell(t)}" for n, t in there), "", "DubSplice", ""]))
        made = True
    finally:
        if not made:
            ff.remove_tree(folder)
    total = sum(os.path.getsize(os.path.join(folder, f)) for f in os.listdir(folder))
    say(1.0, "Fertig")
    return dict(folder=folder, main=os.path.join(folder, main or "Liesmich.txt"), clips=len(de_), original=len(en_), marks=len(marks), size=total, text=f"{len(de_)} Stücke der Synchronfassung, {len(en_)} im Original, {len(marks)} Marker, {total / 1e9:.1f} GB".replace(".", ","))
