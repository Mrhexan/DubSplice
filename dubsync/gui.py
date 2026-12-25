"""Fenster-Oberfläche (tkinter) mit Warteschlange."""
import json
import time
import os
import sys
import queue
import subprocess
import threading
import traceback
import webbrowser

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk, filedialog, messagebox

from . import ff, output as O, speech as SP, translate as TR, branding as B, tray as TRAY, theme as TH, mac as M
from .pipeline import Job, run_job

from .version import VERSION
APP = B.APP                 # „DubSplice“ – überall im Programm
APP_FULL = B.APP_FULL       # nur im Über-Fenster
CLOSE_MODES = {"Jedes Mal fragen": "ask", M.t("In die Taskleiste verkleinern"): "taskbar",
               "In den Infobereich verkleinern (neben der Uhr)": "tray", "DubSplice beenden": "quit"}
if M.MAC:                   # kein Infobereich (siehe tray.py)
    CLOSE_MODES = {k: v for k, v in CLOSE_MODES.items() if v != "tray"}
MEDIA_TYPES = [
    ("Video- und Audiodateien", "*.mkv *.mp4 *.m4v *.avi *.mov *.ts *.m2ts *.mts *.vob *.mpg *.mpeg *.wmv "
                                "*.webm *.flv *.ogm *.ogv *.3gp *.ac3 *.eac3 *.ec3 *.dts *.dtshd *.thd *.truehd "
                                "*.mlp *.mka *.mp3 *.mp2 *.aac *.m4a *.flac *.wav *.w64 *.opus *.ogg *.wma "
                                "*.aiff *.aif *.ape *.wv *.tta *.mpa"),
    ("Alle Dateien", "*.*"),
]
CHANNEL_CHOICES = {"Wie anzupassende Spur": "auto", "Stereo (2.0)": "stereo", "5.1": "5.1", "7.1": "7.1",
                   "Mono": "mono"}
SR_CHOICES = {"Automatisch": 0, "48000 Hz": 48000, "44100 Hz": 44100, "96000 Hz": 96000}
NAME_CHOICES = {"Namen lassen, neue Spur „… (angepasst)“": "", "Nach Sprache: Deutsch, Englisch …": "german",
                "Nach Sprache, jeweils in ihr selbst: Deutsch, English …": "native"}
BOOST_CHOICES = {"Unverändert": "", "So laut wie der Originalton": "ref", "Fernsehnorm, −23 LUFS (EBU R128)": "lufs-23",
                 "So laut wie möglich, ohne zu übersteuern": "max", "3 dB lauter": "3",
                 "6 dB lauter": "6", "9 dB lauter": "9"}
RESTORE_CHOICES = {"Nein": "", "Vorsichtig": "light", "Kräftig, für sehr verrauschte Aufnahmen": "strong"}
DYNAMICS_CHOICES = {"Lassen, wie sie sind": "", "Anheben": "speech", "Anheben und laute Stellen zurücknehmen": "night"}
from .subsync import IMAGE as IMAGE_SUBS     # noqa: E402
CONTAINERS = {"MKV": "mkv", "MP4": "mp4"}
CHANNEL_MAPS = {"Lassen, wie sie sind": "", "Links und rechts tauschen": "1,0", "Nur links, auf beiden Seiten": "0,0", "Nur rechts, auf beiden Seiten": "1,1",
                "5.1 aus der Kino-Reihenfolge (L C R)": "0,2,1,5,3,4"}
PLEASE = "— bitte wählen —"
SENS_MODES = {"Normal": "normal",
              "Tolerant – alte Filme, schwankende Geschwindigkeit, andere Abmischung": "tolerant"}
ERR_MODES = {"übernehmen (zeitlich exakt)": "keep", "durch Referenz-Ton ersetzen": "bridge",
             "glätten (kurze Fehler überblenden)": "smooth"}
AUTO_SUBS = "Automatisch erstellen (Spracherkennung + Übersetzung)"


def settings_path():
    return os.path.join(B.data_dir(), "einstellungen.json")


def _early_setting(key, default):
    """Einstellung schon vor dem Aufbau des Fensters lesen (Darstellung, Schriftgröße)."""
    try:
        with open(settings_path(), encoding="utf-8") as f:
            v = json.load(f).get(key, default)
    except Exception:       # noqa: BLE001
        return default
    if key == "theme_mode":
        return TH.MODES.get(v, v if v in ("light", "dark", "system") else default)
    return v


def open_path(p):
    try:
        if os.name == "nt":
            os.startfile(p)  # noqa
        elif M.MAC:
            subprocess.run(["/usr/bin/open", p], check=True)
        else:
            webbrowser.open("file://" + os.path.abspath(p))
    except Exception as e:
        messagebox.showerror(APP, str(e))


class TitleDialog(tk.Toplevel):
    """Fragt, welcher Titel einer DVD gelesen werden soll (Serienfolgen, Doppelprogramme, Fassungen)."""

    def __init__(self, master, titles):
        super().__init__(master)
        self.title("DVD-Titel wählen")
        self.result, self.titles = None, titles
        self.transient(master)
        self.grab_set()
        ttk.Label(self, text="Auf dieser DVD gibt es mehrere Titel. Welcher soll ausgelesen werden?", padding=10).pack(anchor="w")
        self.tree = ttk.Treeview(self, columns=("dur", "chap", "audio", "subs"), height=min(12, len(titles)), selectmode="browse")
        for c, t, w in (("#0", "Titel", 150), ("dur", "Länge", 80), ("chap", "Kapitel", 70), ("audio", "Ton", 330),
                        ("subs", "Untertitel", 200)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, stretch=c in ("audio", "subs"))
        for t in titles:
            self.tree.insert("", "end", iid=str(t["no"]), text=f"{t['no']}" + (" (Hauptfilm)" if t["main"] else ""), values=(
                ff.fmt_time(t["duration"], ms=False), t["chapters"], ", ".join(t["audio"]) or "–", ", ".join(t["subs"]) or "–"))
        self.tree.pack(fill="both", expand=True, padx=10)
        self.tree.selection_set(str(next(t["no"] for t in titles if t["main"])))
        self.tree.bind("<Double-1>", lambda e: self.ok())
        b = ttk.Frame(self, padding=10)
        b.pack(fill="x")
        ttk.Button(b, text="Auslesen", command=self.ok).pack(side="right")
        ttk.Button(b, text="Abbrechen", command=self.destroy).pack(side="right", padx=6)
        self.wait_window(self)

    def ok(self):
        if self.tree.selection():
            self.result = int(self.tree.selection()[0])
            self.destroy()


class RulesDialog(tk.Toplevel):
    """Angaben für Name, NFO und Spurdaten nach release.py. result: Angaben, {} = ausschalten, None = abgebrochen."""

    def __init__(self, master, opt, on):
        super().__init__(master)
        from . import release as RL
        self.RL, self.result, self.app = RL, None, master
        self.title("Name nach Release-Regeln")
        self.transient(master)
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text="Der Dateiname folgt den „DL / Multi Audio Release Rules“. Neben die MKV kommen eine NFO und die Spurdaten (JSON).\n"
                          "Was unbekannt ist, bleibt im Namen weg und steht in der NFO als „unknown“.").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        found = {"video_source": RL.video_source(master._sub_source()["path"], master._sub_source()),
                 "audio_source": RL.audio_source(master.de_path.get().strip(), master.de_info),
                 "audio_source2": RL.audio_source(master.de2_path.get().strip(), master.de2_info)}
        self.v, self.auto = {}, {}
        rows = [("video_source", "Videoquelle:", RL.VIDEO_SOURCES), ("audio_source", "Ursprüngliche Tonquelle:", RL.AUDIO_SOURCES),
                ("dub_type", "Art der Synchronfassung:", RL.DUB_TYPES)]
        if master.de2_path.get().strip():
            rows += [("audio_source2", "Tonquelle der zweiten Fassung:", RL.AUDIO_SOURCES), ("dub_type2", "Synchronfassung der zweiten:", RL.DUB_TYPES)]
        rows += [("group", "Gruppe:", None), ("title", "Titel (leer = Dateiname):", None), ("year", "Jahr (leer = Dateiname):", None),
                 ("edition", "Edition:", None), ("template", "Aufbau des Namens:", None)]
        for i, (k, text, choices) in enumerate(rows, 1):
            ttk.Label(f, text=text).grid(row=i, column=0, sticky="w", pady=2)
            self.auto[k] = f"Erkannt: {found[k]}" if found.get(k) else "Unbekannt"
            v = self.v[k] = tk.StringVar(value=opt.get(k) or (RL.TEMPLATE if k == "template" else self.auto[k] if choices else ""))
            w = ttk.Combobox(f, textvariable=v, values=[self.auto[k], *choices], state="readonly") if choices else ttk.Entry(f, textvariable=v, width=80)
            w.grid(row=i, column=1, sticky="ew", padx=(8, 0), pady=2)
            v.trace_add("write", lambda *a: self._show())
        self.lbl = ttk.Label(f, text="", wraplength=760, justify="left")
        self.lbl.grid(row=20, column=0, columnspan=2, sticky="w", pady=(10, 0))
        b = ttk.Frame(self, padding=(12, 0, 12, 12))
        b.pack(fill="x")
        ttk.Button(b, text="Verwenden", command=self.ok).pack(side="right")
        ttk.Button(b, text="Abbrechen", command=self.destroy).pack(side="right", padx=6)
        if on:
            ttk.Button(b, text="Ausschalten", command=lambda: (setattr(self, "result", {}), self.destroy())).pack(side="left")
        self._show()
        self.grab_set()
        self.wait_window(self)

    def _get(self):
        return self.RL.check({k: "" if v.get() == self.auto[k] else v.get() for k, v in self.v.items()})

    def _show(self):
        try:
            r = self.app._rules_name(self._get(), full=True)
            self.lbl.config(text=f"Name: {r['name']}" + (f"\nNoch unbekannt: {', '.join(r['missing'])}" if r["missing"] else ""))
        except ValueError as e:
            self.lbl.config(text=str(e))

    def ok(self):
        try:
            self.result = self._get()
        except ValueError as e:
            messagebox.showwarning(APP, str(e), parent=self)
            return
        self.destroy()


class TracksDialog(tk.Toplevel):
    """Track Manager: Spuren der neuen Datei wählen, ordnen, benennen und kennzeichnen. result: Auswahl für
    output.plan_tracks, () = Vorgabe, None = abgebrochen."""

    def __init__(self, master, info, chosen, keep_orig, default_audio):
        super().__init__(master)
        self.title("Spuren der neuen Datei")
        self.result, self.info, self.busy = None, info, False
        self.transient(master)
        self.start = (keep_orig, default_audio)
        self.names = {c: n for n, c, *_ in TR.LANGS}
        self._fill(chosen)
        ttk.Label(self, text="Häkchen setzen mit Doppelklick oder Leertaste. Ton steht in der Datei immer vor den Untertiteln.",
                  padding=(10, 10, 10, 4)).pack(anchor="w")
        self.tree = ttk.Treeview(self, columns=("what", "name", "lang", "flags"), height=min(14, len(self.rows) + 1), selectmode="browse")
        for c, t, w in (("#0", "Übernehmen", 90), ("what", "Spur", 250), ("name", "Name", 230), ("lang", "Sprache", 110), ("flags", "Kennzeichen", 230)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, stretch=c in ("name", "flags"))
        self.tree.pack(fill="both", expand=True, padx=10)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._show())
        self.tree.bind("<Double-1>", lambda e: self._toggle())
        self.tree.bind("<space>", lambda e: self._toggle())
        f = ttk.Frame(self, padding=10)
        f.pack(fill="x")
        f.columnconfigure(1, weight=1)
        self.v_name, self.v_lang = tk.StringVar(), tk.StringVar()
        ttk.Label(f, text="Name:").grid(row=0, column=0, sticky="w")
        self.e_name = ttk.Entry(f, textvariable=self.v_name)
        self.e_name.grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Label(f, text="Sprache:").grid(row=0, column=2, padx=(8, 0))
        self.c_lang = ttk.Combobox(f, textvariable=self.v_lang, values=list(self.names.values()), state="readonly", width=16)
        self.c_lang.grid(row=0, column=3, padx=4)
        ttk.Button(f, text="Nach oben", command=lambda: self._move(-1)).grid(row=0, column=4, padx=(8, 2))
        ttk.Button(f, text="Nach unten", command=lambda: self._move(1)).grid(row=0, column=5)
        g = ttk.Frame(f)
        g.grid(row=1, column=0, columnspan=6, sticky="w", pady=(6, 0))
        self.v_flags = {}
        for k, t in (("default", "Standard im Player"), *O.FLAG_NAMES.items()):
            self.v_flags[k] = tk.BooleanVar()
            ttk.Checkbutton(g, text=t, variable=self.v_flags[k], command=lambda k=k: self._flag(k)).pack(side="left", padx=(0, 12))
        self.v_name.trace_add("write", lambda *a: self._edit(title=self.v_name.get()))
        self.c_lang.bind("<<ComboboxSelected>>", lambda e: self._edit(
            lang=next((c for c, n in self.names.items() if n == self.v_lang.get()), "")))
        b = ttk.Frame(self, padding=(10, 0, 10, 10))
        b.pack(fill="x")
        ttk.Button(b, text="Zurück zur Vorgabe", command=self._reset).pack(side="left")
        ttk.Button(b, text="Übernehmen", command=self.ok).pack(side="right")
        ttk.Button(b, text="Abbrechen", command=self.destroy).pack(side="right", padx=6)
        self._draw(0)
        self.grab_set()
        self.wait_window(self)

    def _fill(self, chosen):
        keep, dflt = self.start
        rows = [dict(kind="new", rel=0, text="", title="", lang="", flags=[], default=dflt == 0, on=True)]
        rows += [dict(t, flags=list(t["flags"]), on=keep, default=t["default"] if t["kind"] == "sub" else dflt == t["rel"] + 1)
                 for t in O.track_list(self.info)]
        self.orig = {(r["kind"], r["rel"]): dict(r, flags=list(r["flags"])) for r in rows}
        if chosen:
            by, first = {(r["kind"], r["rel"]): r for r in rows}, []
            for t in chosen:
                r = by.pop((t["kind"], t["rel"]))
                r.update(on=True, default=t["default"], title=r["title"] if t.get("title") is None else t["title"],
                         lang=TR.lang_from_tag(t["lang"]) if t.get("lang") else r["lang"],
                         flags=r["flags"] if t.get("flags") is None else [f for f in t["flags"] if f in O.FLAG_NAMES])
                first.append(r)
            for r in by.values():
                r.update(on=False, default=False)
            rows = first + list(by.values())
        self.rows = [r for r in rows if r["kind"] != "sub"] + [r for r in rows if r["kind"] == "sub"]

    def _draw(self, sel=None):
        sel = self._i() if sel is None else sel
        self.busy = True
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.rows):
            what = "Neue Tonspur" if r["kind"] == "new" else f"{'Untertitel' if r['kind'] == 'sub' else 'Originalton'} {r['rel'] + 1}: {r['text']}"
            marks = (["Standard"] if r["default"] and r["on"] else []) + [O.FLAG_NAMES[f] for f in r["flags"]]
            self.tree.insert("", "end", iid=str(i), text="☑" if r["on"] else "☐", values=(
                what, r["title"] or ("(wie eingestellt)" if r["kind"] == "new" else ""), self.names.get(r["lang"], ""), ", ".join(marks)))
        self.tree.selection_set(str(sel))
        self.tree.focus(str(sel))
        self.busy = False
        self._show()

    def _i(self):
        return int(self.tree.selection()[0]) if self.tree.selection() else 0

    def _show(self):
        if self.busy or not self.tree.selection():
            return
        r = self.rows[self._i()]
        self.busy = True
        if self.v_name.get() != r["title"]:
            self.v_name.set(r["title"])
        self.v_lang.set(self.names.get(r["lang"], ""))
        self.c_lang.config(state="disabled" if r["kind"] == "new" else "readonly")
        for k, v in self.v_flags.items():
            v.set(r["default"] if k == "default" else k in r["flags"])
        self.busy = False

    def _edit(self, **k):
        if not self.busy:
            self.rows[self._i()].update(k)
            self._draw()

    def _toggle(self):
        r = self.rows[self._i()]
        if r["kind"] != "new":              # die neue Tonspur ist immer dabei
            r["on"] = not r["on"]
            if not r["on"] and r["default"]:
                r["default"] = False
                if r["kind"] == "audio":
                    next(x for x in self.rows if x["kind"] == "new")["default"] = True
            self._draw()
        return "break"

    def _flag(self, k):
        r = self.rows[self._i()]
        if k == "default":
            sub, on = r["kind"] == "sub", not r["default"] or r["kind"] != "sub"        # beim Ton ist immer genau eine Standard
            for x in self.rows:
                if (x["kind"] == "sub") == sub:
                    x["default"] = False
            r["default"], r["on"] = on, r["on"] or on
        elif r["kind"] != "new":
            r["flags"] = [f for f in r["flags"] if f != k] if k in r["flags"] else r["flags"] + [k]
        self._draw()

    def _move(self, d):
        i = self._i()
        j = i + d
        if 0 <= j < len(self.rows) and (self.rows[i]["kind"] == "sub") == (self.rows[j]["kind"] == "sub"):
            self.rows[i], self.rows[j] = self.rows[j], self.rows[i]
            self._draw(j)

    def _reset(self):
        self.result = ()
        self.destroy()

    def ok(self):
        out = []
        for r in self.rows:
            if r["on"]:
                o, new = self.orig[(r["kind"], r["rel"])], r["kind"] == "new"
                out.append(dict(kind=r["kind"], rel=r["rel"], default=r["default"],
                                title=(r["title"] or None) if new else None if r["title"] == o["title"] else r["title"],
                                lang=None if r["lang"] == o["lang"] else r["lang"], flags=None if r["flags"] == o["flags"] else r["flags"]))
        self.result = O.clean_tracks(out, self.info)
        self.destroy()


class FormatDialog(tk.Toplevel):
    """Fragt nach dem Zielformat."""

    def __init__(self, master, current):
        super().__init__(master)
        self.title("Zielformat wählen")
        self.result = None
        self.transient(master)
        self.grab_set()
        ttk.Label(self, text="In welchem Format soll die neue Tonspur gespeichert werden?",
                  padding=10).pack(anchor="w")
        self.var = tk.StringVar(value=current if current in O.FORMAT_NAMES else O.FORMAT_NAMES[1])
        info = {
            O.SAME_AS_GERMAN: "gleicher Codec wie die anzupassende Quelle (TrueHD/DTS-HD → FLAC)",
            "FLAC (verlustfrei, empfohlen)": "keine Qualitätsverluste, bis 7.1 – ideal für MKV",
            "AC3 (Dolby Digital)": "läuft auf praktisch jedem Gerät, bis 5.1",
            "E-AC3 (Dolby Digital Plus)": "bessere Qualität als AC3, bis 5.1",
            "DTS (Kern, experimentell)": "DTS-Kern, Encoder experimentell, bis 5.1",
            "AAC": "klein, gut für MP4/Handy, bis 7.1",
            "Opus": "sehr effizient, bis 7.1",
            "MP3": "nur Stereo",
            "WAV (PCM 24 Bit)": "unkomprimiert, sehr groß",
        }
        for name in O.FORMAT_NAMES:
            f = ttk.Frame(self, padding=(16, 2))
            f.pack(fill="x")
            ttk.Radiobutton(f, text=name, variable=self.var, value=name).pack(side="left")
            ttk.Label(f, text="  " + info.get(name, ""), style="Hint.TLabel").pack(side="left")
        b = ttk.Frame(self, padding=10)
        b.pack(fill="x")
        ttk.Button(b, text="OK", command=self.ok).pack(side="right")
        ttk.Button(b, text="Abbrechen", command=self.destroy).pack(side="right", padx=6)
        self.wait_window(self)

    def ok(self):
        self.result = self.var.get()
        self.destroy()


class UpdateDialog(tk.Toplevel):
    """Fenster „Neue Version verfügbar“ mit der Liste, was neu ist."""

    def __init__(self, app, info):
        super().__init__(app)
        self.app, self.info = app, info
        self.title(f"{APP} – neue Version")
        self.transient(app)
        self.resizable(True, True)
        self.minsize(520, 360)
        fr = ttk.Frame(self, padding=14)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, text=f"Neue Version {info['version']} ist da!", font="DSTitle") \
            .pack(anchor="w")
        sub = f"Du hast {VERSION}."
        if info.get("date"):
            sub += f"   Veröffentlicht: {info['date']}"
        ttk.Label(fr, text=sub, style="Hint.TLabel").pack(anchor="w", pady=(2, 8))
        ttk.Label(fr, text="Was ist neu?", font="DSHead").pack(anchor="w")
        box = ttk.Frame(fr)
        box.pack(fill="both", expand=True, pady=(4, 10))
        txt = tk.Text(box, wrap="word", height=14, width=70, relief="solid", borderwidth=1, padx=8, pady=6,
                      font="DSNormal", cursor="arrow")
        TH.style_text(txt)
        sb = ttk.Scrollbar(box, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        txt.tag_configure("h", font="DSHead", spacing1=6, spacing3=2)
        txt.tag_configure("li", lmargin1=6, lmargin2=20, spacing1=1)
        for v, items in info.get("changes") or [(info["version"], [info.get("text", "")])]:
            txt.insert("end", f"Version {v}\n", "h")
            for it in items:
                if it.strip():
                    txt.insert("end", f"•  {it.strip()}\n", "li")
        txt.configure(state="disabled")
        bf = ttk.Frame(fr)
        bf.pack(fill="x")
        ttk.Button(bf, text="Zur Download-Seite", command=self._open).pack(side="right")
        ttk.Button(bf, text="Später", command=self.destroy).pack(side="right", padx=6)
        ttk.Button(bf, text="Diese Version überspringen", command=self._skip).pack(side="left")
        self.bind("<Escape>", lambda e: self.destroy())
        self.update_idletasks()
        x = app.winfo_rootx() + max(0, (app.winfo_width() - self.winfo_width()) // 2)
        y = app.winfo_rooty() + max(0, (app.winfo_height() - self.winfo_height()) // 3)
        self.geometry(f"+{x}+{y}")
        try:
            self.wait_visibility()
            self.grab_set()
        except tk.TclError:
            pass
        self.focus_set()

    def _open(self):
        webbrowser.open(self.info.get("url") or "https://github.com/Mrhexan/DubSplice")
        self.destroy()

    def _skip(self):
        self.app.skip_version = self.info["version"]
        self.app._save_settings()
        self.destroy()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(B.title())
        B.set_icon(self)
        M.fit(self, 1160 if M.MAC else 1060, 980)
        self.minsize(900, 700)
        TH.init_fonts(self)
        mode0 = _early_setting("theme_mode", "light")
        self.theme_mode = tk.StringVar(value=next((k for k, v in TH.MODES.items() if v == mode0), "Hell"))
        self.font_step = tk.IntVar(value=int(_early_setting("font_step", 0) or 0))
        try:
            TH.apply(self, mode0)
            TH.set_step(self, self.font_step.get())
        except Exception as e:      # noqa: BLE001
            ff.dbg(f"[Hinweis] Darstellung: {e}")
        TH.on_change(self._fit_tree_rows)
        for seq in (f"<{M.CMD}-plus>", f"<{M.CMD}-KP_Add>", f"<{M.CMD}-equal>"):
            self.bind_all(seq, lambda e: self._font(+1))
        for seq in (f"<{M.CMD}-minus>", f"<{M.CMD}-KP_Subtract>"):
            self.bind_all(seq, lambda e: self._font(-1))
        for seq in (f"<{M.CMD}-Key-0>", f"<{M.CMD}-KP_0>"):
            self.bind_all(seq, lambda e: self._font(0))
        self.msgs = queue.Queue()
        self.jobs = []        # [Job, status, result]
        self.worker = None
        self.en_info = self.de_info = self.vid_info = None
        self.last_dirs = {}      # zuletzt benutzter Ordner je Feld (en, de, video, subs, out)
        self.skip_version = ""   # „Diese Version überspringen“
        self.extra_tracks = []   # weitere Spuren der anzupassenden Datei
        self.project_file = ""   # geladene Analyse
        self.adj_subs_file = ""
        self._auto_name = ""
        self._build_menu()
        self._build()
        self._load_settings()
        self._update_default_choices()
        self._install_context_menu()
        self.tray = TRAY.Tray(self._restore, self._quit)
        self._tray_hint = False
        self.after(100, self._poll)
        self.protocol("WM_DELETE_WINDOW", self._close)
        M.install_app_menu(self, self._quit, self._about, self._restore)
        if not ff.FFMPEG or not ff.FFPROBE:
            messagebox.showwarning(APP, M.t("ffmpeg wurde nicht gefunden.\n\nBitte DubSplice_starten.bat verwenden "
                                        "(lädt ffmpeg automatisch) oder ffmpeg.exe und ffprobe.exe in den "
                                        "Unterordner 'ffmpeg\\bin' legen."))

    # ------------------------------------------------------------------ Menü
    def _build_menu(self):
        mb = tk.Menu(self)
        m = tk.Menu(mb, tearoff=0)
        m.add_command(label="DVD-Ordner als Referenz wählen …", command=lambda: self._pick_dvd("en"))
        m.add_command(label="DVD-Ordner als anzupassende Fassung wählen …", command=lambda: self._pick_dvd("de"))
        m.add_command(label="DVD-Abbild (ISO) als Referenz wählen …", command=lambda: self._pick_dvd("en", True))
        m.add_command(label="DVD-Abbild (ISO) als anzupassende Fassung wählen …", command=lambda: self._pick_dvd("de", True))
        m.add_command(label="Mehrteilige Aufnahme (CD1, CD2 …) als anzupassende Fassung …", command=self._join_parts)
        m.add_separator()
        m.add_command(label="Projekt (gespeicherte Analyse) laden …", command=self._load_project)
        m.add_command(label="Staffel / Ordner hinzufügen …", command=self._add_season)
        m.add_command(label="Filmordner hinzufügen …", command=self._add_films)
        m.add_separator()
        m.add_command(label="Verlauf fertiger Filme …", command=self._history)
        m.add_command(label="Technischer Vergleich der Quellen …", command=self._show_tech)
        m.add_command(label="Schnelltest: Ist das derselbe Film? …", command=self._check_pair)
        m.add_command(label="Fertige Datei prüfen und reparieren …", command=self._check_file)
        m.add_command(label="Dub Doctor: fertigen Film prüfen …", command=self._doctor)
        m.add_command(label="Tonspuren bewerten …", command=self._rate)
        m.add_command(label="Untertitel an einen Film anpassen …", command=self._fit_subs)
        m.add_command(label="Zwei fertige Fassungen vergleichen …", command=self._compare)
        m.add_command(label="Medienserver Bescheid geben …", command=self._server)
        m.add_separator()
        m.add_command(label="Beenden", command=self._quit)
        mb.add_cascade(label="Datei", menu=m)
        self.profile_menu = pm = tk.Menu(mb, tearoff=0, postcommand=self._fill_profiles)
        mb.add_cascade(label="Profile", menu=pm)
        a = tk.Menu(mb, tearoff=0)
        for k in TH.MODES:
            a.add_radiobutton(label=k, value=k, variable=self.theme_mode, command=self._set_theme)
        a.add_separator()
        a.add_command(label="Schrift größer", accelerator=M.acc("+"), command=lambda: self._font(+1))
        a.add_command(label="Schrift kleiner", accelerator=M.acc("−"), command=lambda: self._font(-1))
        a.add_command(label="Normale Schriftgröße", accelerator=M.acc("0"), command=lambda: self._font(0))
        mb.add_cascade(label="Ansicht", menu=a)
        h = tk.Menu(mb, tearoff=0)
        h.add_command(label="Anleitung", command=lambda: open_path(ff.doc_path("LIESMICH.txt")))
        h.add_command(label="Selbsttest …", command=self._selftest)
        h.add_command(label="Fehlerbericht erstellen …", command=self._bugreport)
        h.add_command(label="Nach neuer Version suchen", command=lambda: self._check_update(manual=True))
        h.add_command(label="Projektseite auf GitHub", command=lambda: webbrowser.open("https://github.com/Mrhexan/DubSplice"))
        h.add_command(label="Fehler melden (GitHub)", command=lambda: webbrowser.open("https://github.com/Mrhexan/DubSplice/issues"))
        h.add_separator()
        h.add_command(label=f"Über {APP_FULL}", command=self._about)
        mb.add_cascade(label="Hilfe", menu=h)
        for menu in (mb, m, pm, a, h):
            TH.register(menu, background="win", foreground="fg", activebackground="sel", activeforeground="selfg")
        self.config(menu=mb)
        self.after(3000, self._check_update)
        self.after(700, self._restore_queue)
        self.after(1200, self._check_python)

    def _check_python(self):
        """Hinweis, wenn eine nicht empfohlene Python-Version läuft (einmal pro Version)."""
        v = sys.version_info
        if (v.major, v.minor) in ((3, 11), (3, 12), (3, 13)):
            return
        pv = f"{v.major}.{v.minor}"
        if getattr(self, "py_warned", "") == pv:
            return
        self.py_warned = pv
        self._save_settings()
        messagebox.showwarning(APP, M.t(f"DubSplice läuft mit Python {pv}.\n\nEmpfohlen ist Python 3.12 – nur dafür gibt es "
                               "alle Zusatzpakete fertig (Spracherkennung, Offline-Übersetzung der Untertitel). "
                               "Mit anderen Versionen kann z. B. die Übersetzung fehlen.\n\nAbhilfe: DubSplice schließen und "
                               "DubSplice_starten.bat neu starten – sie richtet die Umgebung dann selbst mit "
                               "Python 3.12 neu ein (wird bei Bedarf automatisch heruntergeladen)."),
                               parent=self)

    # ------------------------------------------------------------------ Zusatzfunktionen
    def _check_update(self, manual=False):
        from . import version as V
        if not V.UPDATE_URL:
            if manual:
                messagebox.showinfo(APP, "Für diese Version ist keine Update-Adresse eingetragen.\n"
                                         "Neue Versionen gibt es im Forum-Thema.")
            return

        def work():
            try:
                r = V.check_update()
            except Exception as e:
                r = e
            self.msgs.put(("ui", lambda: self._update_result(r, manual), threading.Event(), {}))
        threading.Thread(target=work, daemon=True).start()

    def _update_result(self, r, manual):
        if isinstance(r, Exception):
            if manual:
                messagebox.showwarning(APP, f"Update-Prüfung nicht möglich: {r}")
        elif r:
            if not manual and r["version"] == self.skip_version:
                return
            UpdateDialog(self, r)
        elif manual:
            messagebox.showinfo(APP, f"Du hast die neueste Version ({VERSION}).")

    def _load_project(self, path=None):
        p = path or filedialog.askopenfilename(title="Projekt laden", initialdir=self._initial_dir("out"),
                                       filetypes=[("DubSplice-Projekt", "*.dubsync.json"), ("Alle Dateien", "*.*")])
        if not p:
            return
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            j = data["job"]
            self._loading_project = True
            for which, var, key in (("en", self.en_path, "en_path"), ("de", self.de_path, "de_path")):
                var.set(j[key])
                self._probe(which, j[key])
            self.en_track.current(j["en_track"])
            self.de_track.current(j["de_track"])
            for var, key in ((self.ref_lang, "ref_lang"), (self.adj_lang, "adj_lang")):
                var.set(TR.lang_name(j.get(key, "en" if key == "ref_lang" else "de")))
            self.out_name.set(j.get("out_name") or "")
            self.mkv_title.set(j.get("mkv_title") or "")
            self.mkv_ids = tuple(tuple(x) for x in (j.get("mkv_ids") or ()))
            self._show_mkv_meta()
            self.extra_tracks = list(j.get("extra_tracks") or [])
            self.project_file = p
            self._update_info()
            messagebox.showinfo(APP, "Projekt geladen. Die Analyse wird übernommen – du kannst jetzt z. B. ein "
                                     "anderes Zielformat wählen und auf Start drücken.")
        except Exception as e:
            messagebox.showerror(APP, f"Projekt kann nicht geladen werden:\n{e}")
        finally:
            self._loading_project = False

    def _add_season(self):
        from . import season
        a = filedialog.askdirectory(title="Ordner mit den Folgen der REFERENZ-Fassung", initialdir=self._initial_dir("en"))
        if not a:
            return
        b = filedialog.askdirectory(title="Ordner mit den Folgen der ANZUPASSENDEN Fassung",
                                    initialdir=self._initial_dir("de"))
        if not b:
            return
        self.last_dirs["en"], self.last_dirs["de"] = a, b
        pairs, only_a, only_b = season.pair(a, b)
        if not pairs:
            messagebox.showwarning(APP, "Keine passenden Folgen gefunden. Die Dateinamen brauchen eine Kennung "
                                        "wie S01E02, 1x02 oder Folge 2.")
            return
        self._pick_pairs(pairs, [f"S{k[0]:02d}E{k[1]:02d}" for k, *_ in pairs], only_a, only_b, "Staffel hinzufügen", "Folgen", "Folge")

    def _add_films(self):
        """Filme zweier Ordner einander zuordnen (library.pair) und einreihen."""
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(APP, "Bitte warten, bis der laufende Auftrag fertig ist.")
            return
        a = filedialog.askdirectory(title="Ordner mit den Filmen der REFERENZ-Fassung", initialdir=self._initial_dir("en"))
        b = a and filedialog.askdirectory(title="Ordner mit den Filmen der ANZUPASSENDEN Fassung", initialdir=self._initial_dir("de"))
        if not b:
            return
        if os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b)):
            messagebox.showwarning(APP, "Beide Fassungen müssen in verschiedenen Ordnern liegen.", parent=self)
            return
        self.last_dirs["en"], self.last_dirs["de"] = a, b
        from . import library as LI
        from .pipeline import check_pair
        self.log_txt.insert("end", "\n=== Filme zuordnen ===\n")
        ff.CANCEL.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")

        def show(pairs, ra, rb):
            if not pairs:
                messagebox.showinfo(APP, "Keine zusammengehörigen Filme gefunden.", parent=self)
                return
            self._pick_pairs([(None, p["ref"], p["adj"]) for p in pairs], ["ja" if p["sure"] else "unsicher" for p in pairs], ra, rb, "Filme hinzufügen", "Filme", "Bestätigt",
                             [i for i, p in enumerate(pairs) if p["sure"]])

        def work():
            try:
                r = LI.pair(LI.films(a), LI.films(b), lambda x, y: check_pair(x, 0, y, 0)["verdict"], progress=lambda f, t="": self.msgs.put(("prog", dict(
                    overall=f, step_no=1, n_steps=1, step="Filme zuordnen", step_frac=f, detail=t, eta_step=None, eta_total=None), 1, 1)))
                self.msgs.put(("ui", lambda: show(*r), threading.Event(), {}))
            except ff.Cancelled:
                self.msgs.put(("log", "Zuordnen abgebrochen."))
            except Exception as e:      # noqa: BLE001
                self.msgs.put(("log", f"FEHLER beim Zuordnen: {e}"))
                self.msgs.put(("ui", lambda e=e: messagebox.showerror(APP, str(e), parent=self), threading.Event(), {}))
            self.msgs.put(("done",))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _pick_pairs(self, pairs, keys, only_a, only_b, title, what, head, chosen=None):
        """Gefundene Paare zeigen, auswählen lassen und einreihen."""
        if self.fmt.get() not in O.FORMAT_NAMES:
            d = FormatDialog(self, self.fmt.get())
            if not d.result:
                return
            self.fmt.set(d.result)
            self._fmt_changed()
        d = tk.Toplevel(self)
        d.title(title)
        d.transient(self)
        d.grab_set()
        ttk.Label(d, text=f"{len(pairs)} {what} zugeordnet. Markierung entfernen, um einzelne auszulassen.\n"
                          "Es werden die aktuellen Einstellungen verwendet.", padding=8).pack(anchor="w")
        tv = ttk.Treeview(d, columns=("ep", "a", "b"), show="headings", height=min(18, len(pairs)), selectmode="extended")
        for c, t, w in (("ep", head, 80), ("a", "Referenz", 360), ("b", "Anzupassen", 360)):
            tv.heading(c, text=t)
            tv.column(c, width=w)
        for n, (_, pa, pb) in enumerate(pairs):
            tv.insert("", "end", iid=str(n), values=(keys[n], os.path.basename(pa), os.path.basename(pb)))
        tv.selection_set([str(n) for n in (range(len(pairs)) if chosen is None else chosen)])
        tv.pack(fill="both", expand=True, padx=8)
        if only_a or only_b:
            ttk.Label(d, text=f"Ohne Gegenstück: {len(only_a)} Referenz-, {len(only_b)} anzupassende Datei(en).",
                      style="Warn.TLabel", padding=(8, 4)).pack(anchor="w")

        def ok():
            sel = [int(x) for x in tv.selection()]
            d.destroy()
            self._enqueue_pairs([pairs[i] for i in sel])
        bf = ttk.Frame(d, padding=8)
        bf.pack(fill="x")
        ttk.Button(bf, text="Ausgewählte zur Warteschlange", command=ok).pack(side="right")
        ttk.Button(bf, text="Abbrechen", command=d.destroy).pack(side="right", padx=6)

    def _enqueue_pairs(self, pairs):
        from .pipeline import default_name
        added = 0
        rc, ac = self._code(self.ref_lang), self._code(self.adj_lang)
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            for k, pa, pb in pairs:
                try:
                    ia, ib = ff.probe(pa), ff.probe(pb)
                except Exception as e:
                    self.log_txt.insert("end", f"Übersprungen ({os.path.basename(pa)}): {e}\n")
                    continue
                if not ia["audio"] or not ib["audio"]:
                    continue
                ta = next((x["rel"] for x in ia["audio"] if TR.lang_from_tag(x["lang"]) == rc), 0)
                tb = next((x["rel"] for x in ib["audio"] if TR.lang_from_tag(x["lang"]) == ac), 0)
                job = self._make_job(override=dict(
                    en_path=pa, en_track=ta, de_path=pb, de_track=tb, out_name=default_name(pa, ac, pb),
                    out_dir=self.out_dir.get() or os.path.dirname(pa)))
                if job is None:
                    break
                iid = self.tree.insert("", "end", values=(job.label(), job.fmt, "wartet"))
                self.jobs.append({"job": job, "iid": iid, "status": "wartet", "result": None})
                added += 1
        finally:
            self.config(cursor="")
        if added and self.review_var.get():
            if messagebox.askyesno(APP, f"{added} Aufträge eingereiht.\n\n„Vor dem Schreiben prüfen“ ist eingeschaltet – "
                                        "dann wartet jeder auf deine Bestätigung.\nFür diese Aufträge abschalten, "
                                        "damit alles ohne Unterbrechung durchläuft?"):
                for j in self.jobs[-added:]:
                    j["job"].review = False
        self._save_settings()
        self._keep_queue()

    def _selftest(self):
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(APP, "Bitte warten, bis der laufende Auftrag fertig ist.")
            return
        from . import selftest
        self.log_txt.insert("end", "\n=== Selbsttest ===\n")
        self.start_btn.config(state="disabled")

        def work():
            try:
                ok, lines = selftest.run(lambda m: self.msgs.put(("log", m)),
                                         progress=lambda f: self.msgs.put(("prog", dict(
                                             overall=f, step_no=1, n_steps=1, step="Selbsttest", step_frac=f,
                                             detail="", eta_step=None, eta_total=None), 1, 1)),
                                         debug=lambda m: self.msgs.put(("dbg", m)))
            except Exception as e:
                ok, lines = False, [f"✗ {e}"]
            for l in lines:
                self.msgs.put(("log", l))
            self.msgs.put(("log", "Selbsttest BESTANDEN – alles funktioniert." if ok else
                           "Selbsttest NICHT bestanden – bitte Fehlerbericht erstellen und im Forum melden."))
            self.msgs.put(("ui", lambda: (messagebox.showinfo(APP, ("Selbsttest bestanden ✓\n\n" if ok else
                                                                     "Selbsttest NICHT bestanden ✗\n\n") +
                                                                    "\n".join(lines)),
                                          self.start_btn.config(state="normal")), threading.Event(), {}))
            self.msgs.put(("done",))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _check_file(self):
        """Eine fertige MKV-Datei prüfen (Verzahnung, Zeitstempel, Coverbilder) und bei Bedarf reparieren."""
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(APP, "Bitte warten, bis der laufende Auftrag fertig ist.")
            return
        p = filedialog.askopenfilename(title="Fertige Datei prüfen", initialdir=self._initial_dir("out"),
                                       filetypes=[("MKV-Videos", "*.mkv"), ("Alle Dateien", "*.*")])
        if not p:
            return
        from . import filecheck
        self.log_txt.insert("end", "\n=== Fertige Datei prüfen ===\n")
        ff.CANCEL.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")

        def prog(f, txt=""):
            self.msgs.put(("prog", dict(overall=f, step_no=1, n_steps=1, step="Datei prüfen", step_frac=f,
                                        detail=txt, eta_step=None, eta_total=None), 1, 1))

        def work():
            try:
                r = filecheck.check_file(p, lambda m: self.msgs.put(("log", m)), prog,
                                         ask_repair=lambda t: self._ui_call(
                                             lambda: messagebox.askyesno(APP, t, parent=self)))
                if r["ok"]:
                    txt = "Die Datei ist in Ordnung ✓"
                    if r["repaired"]:
                        txt = ("Reparatur erfolgreich ✓\n\nDie reparierte Datei heißt:\n" +
                               os.path.basename(r["repaired"]) + "\n\nDie Original-Datei ist unverändert; "
                               "du kannst sie löschen, wenn die neue Datei gut läuft.")
                else:
                    txt = "Probleme gefunden ✗\n\n• " + "\n• ".join(r["problems"])
                    if r["repaired"]:
                        txt += "\n\nDie Datei „" + os.path.basename(r["repaired"]) + "“ bitte prüfen oder löschen."
                self.msgs.put(("ui", lambda: messagebox.showinfo(APP, txt, parent=self), threading.Event(), {}))
            except ff.Cancelled:
                self.msgs.put(("log", "Prüfung abgebrochen."))
            except Exception as e:
                self.msgs.put(("log", f"FEHLER bei der Prüfung: {e}"))
                self.msgs.put(("ui", lambda e=e: messagebox.showerror(APP, f"Prüfung nicht möglich:\n{e}", parent=self),
                               threading.Event(), {}))
            self.msgs.put(("done",))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _bugreport(self, job=None):
        from . import bugreport
        j = job or (self._selected() or {}).get("job")
        out_dir = (j.out_dir if j else None) or self._initial_dir("out")
        name = f"DubSplice_Fehlerbericht_{time.strftime('%Y%m%d_%H%M')}.zip"
        p = filedialog.asksaveasfilename(title="Fehlerbericht speichern", initialdir=out_dir, initialfile=name,
                                         defaultextension=".zip", filetypes=[("ZIP", "*.zip")])
        if not p:
            return
        files = []
        if j:
            from .pipeline import safe_name, default_name
            stem = safe_name(j.out_name) or default_name(j.en_path, j.adj_lang, j.de_path)
            for suf in ("_Debug.log", "_Bericht.html", ".dubsync.json"):
                files.append(os.path.join(j.out_dir, stem + suf))
        try:
            from . import learn
            files += learn.recent(5)       # Lern-Daten (nur Zahlen) helfen bei der Fehlersuche
            files += B.crash_logs()        # Absturz-Protokoll(e), falls vorhanden
        except Exception as e:      # noqa: BLE001
            ff.dbg(f"[Lernen] Lern-Daten nicht beigelegt: {e}")
        settings = {k: v.get() for k, v in self._settings_vars().items()}
        try:
            bugreport.make_zip(p, self.log_txt.get("1.0", "end"), settings, files)
            messagebox.showinfo(APP, "Fehlerbericht gespeichert. Benutzername und persönliche Ordner wurden "
                                     "entfernt, der DeepL-Schlüssel ist nicht enthalten.\n\nDie ZIP-Datei kannst du "
                                     "im Forum anhängen.")
            open_path(os.path.dirname(p))
        except Exception as e:
            messagebox.showerror(APP, f"Fehlerbericht konnte nicht erstellt werden: {e}")

    # ------------------------------------------------------------------ UI
    def _build(self):
        outer = ttk.Frame(self, padding=8)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)

        # Quellen
        src = ttk.LabelFrame(outer, text=" 1. Quellen ", padding=8)
        src.grid(row=0, column=0, sticky="ew")
        src.columnconfigure(1, weight=1)
        self.en_path = tk.StringVar()
        self.de_path = tk.StringVar()
        lang_names = [l[0] for l in TR.LANGS]
        self.ref_lang = tk.StringVar(value="Englisch")
        self.adj_lang = tk.StringVar(value="Deutsch")
        ttk.Label(src, text="Referenz-Fassung\n(bestimmt Länge und Bild):").grid(row=0, column=0, sticky="w")
        ttk.Entry(src, textvariable=self.en_path).grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Button(src, text="Durchsuchen …", command=lambda: self._pick("en")).grid(row=0, column=2)
        ttk.Label(src, text="  Sprache:").grid(row=0, column=3)
        cb = ttk.Combobox(src, textvariable=self.ref_lang, values=lang_names, state="readonly", width=14)
        cb.grid(row=0, column=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._langs_sel_changed())
        ttk.Label(src, text="Tonspur:").grid(row=1, column=0, sticky="e")
        self.en_track = ttk.Combobox(src, state="readonly")
        self.en_track.grid(row=1, column=1, columnspan=4, sticky="ew", padx=4, pady=(2, 8))
        ttk.Label(src, text="Anzupassende Fassung\n(kürzer / andere Schnittfassung):").grid(row=2, column=0, sticky="w")
        ttk.Entry(src, textvariable=self.de_path).grid(row=2, column=1, sticky="ew", padx=4)
        ttk.Button(src, text="Durchsuchen …", command=lambda: self._pick("de")).grid(row=2, column=2)
        ttk.Label(src, text="  Sprache:").grid(row=2, column=3)
        cb = ttk.Combobox(src, textvariable=self.adj_lang, values=lang_names, state="readonly", width=14)
        cb.grid(row=2, column=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._langs_sel_changed())
        ttk.Label(src, text="Tonspur:").grid(row=3, column=0, sticky="e")
        self.de_track = ttk.Combobox(src, state="readonly")
        self.de_track.grid(row=3, column=1, columnspan=2, sticky="ew", padx=4, pady=2)
        ttk.Button(src, text="Weitere Spuren …", command=self._pick_extra).grid(row=3, column=3, columnspan=2,
                                                                               sticky="ew", padx=(4, 0))
        self.de2_path, self.de2_info = tk.StringVar(), None
        ttk.Label(src, text="Zweite Fassung (optional,\nfüllt fehlende Szenen):").grid(row=4, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(src, textvariable=self.de2_path).grid(row=4, column=1, sticky="ew", padx=4, pady=(6, 0))
        ttk.Button(src, text="Durchsuchen …", command=self._pick_second).grid(row=4, column=2, pady=(6, 0))
        self.de2_track = ttk.Combobox(src, state="readonly")
        self.de2_track.grid(row=4, column=3, sticky="ew", padx=(4, 0), pady=(6, 0))
        self.de_more = []                       # Fassungen nach der zweiten: [(Pfad, Spur)]
        self.more_btn = ttk.Button(src, text="Weitere …", command=self._pick_more)
        self.more_btn.grid(row=4, column=4, sticky="ew", padx=(4, 0), pady=(6, 0))
        self.src_info = ttk.Label(src, text="", style="Hint.TLabel")
        self.src_info.grid(row=6, column=0, columnspan=5, sticky="w", pady=(4, 0))

        # Ausgabe
        self.nb = ttk.Notebook(outer)
        self.nb.grid(row=1, column=0, sticky="ew", pady=6)
        out = ttk.Frame(self.nb, padding=8)
        self.nb.add(out, text="  2. Ausgabe  ")
        for c in (1, 3):
            out.columnconfigure(c, weight=1)
        self.fmt = tk.StringVar(value=PLEASE)
        self.bitrate = tk.StringVar(value="Automatisch")
        self.channels = tk.StringVar(value="Wie anzupassende Spur")
        self.srate = tk.StringVar(value="Automatisch")
        ttk.Label(out, text="Zielformat:").grid(row=0, column=0, sticky="w")
        cb = ttk.Combobox(out, textvariable=self.fmt, values=O.FORMAT_NAMES, state="readonly")
        cb.grid(row=0, column=1, sticky="ew", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._fmt_changed())
        ttk.Label(out, text="Bitrate:").grid(row=0, column=2, sticky="w", padx=(12, 0))
        self.br_cb = ttk.Combobox(out, textvariable=self.bitrate, values=["Automatisch"], state="readonly")
        self.br_cb.grid(row=0, column=3, sticky="ew", padx=4)
        ttk.Label(out, text="Kanäle:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Combobox(out, textvariable=self.channels, values=list(CHANNEL_CHOICES), state="readonly") \
            .grid(row=1, column=1, sticky="ew", padx=4)
        ttk.Label(out, text="Abtastrate:").grid(row=1, column=2, sticky="w", padx=(12, 0))
        ttk.Combobox(out, textvariable=self.srate, values=list(SR_CHOICES), state="readonly") \
            .grid(row=1, column=3, sticky="ew", padx=4)

        self.mux = tk.BooleanVar(value=True)
        self.keep_orig = tk.BooleanVar(value=True)
        self.default_track = tk.StringVar()
        self.track_title = tk.StringVar(value="")
        self.out_name = tk.StringVar()
        self.video_path = tk.StringVar()
        self.container, self.film_folder, self.checksum = tk.StringVar(value="MKV"), tk.BooleanVar(value=False), tk.BooleanVar(value=False)
        f = ttk.Frame(out)
        f.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Checkbutton(f, text="Mit Video ausgeben als", variable=self.mux).pack(side="left")
        ttk.Combobox(f, textvariable=self.container, values=list(CONTAINERS), state="readonly", width=6).pack(side="left", padx=4)
        ttk.Checkbutton(f, text="Eigener Ordner „Titel (Jahr)“", variable=self.film_folder).pack(side="left", padx=12)
        ttk.Checkbutton(f, text="Prüfsumme dazu", variable=self.checksum).pack(side="left")
        self.trim = tk.BooleanVar(value=False)
        self.manifest, self.channel_map = tk.BooleanVar(value=False), tk.StringVar(value=list(CHANNEL_MAPS)[0])
        ttk.Checkbutton(f, text="Manifest dazu", variable=self.manifest).pack(side="left", padx=(12, 0))
        self.azimuth, self.dub_subs = tk.BooleanVar(value=False), tk.BooleanVar(value=False)
        self.keep_langs, self.gentle = tk.StringVar(), tk.BooleanVar(value=False)
        f = ttk.Frame(out)
        f.grid(row=30, column=0, columnspan=5, sticky="w", pady=(6, 0))
        ttk.Label(f, text="Nur diese Sprachen aus der Referenz (z. B. de,en):").pack(side="left")
        ttk.Entry(f, textvariable=self.keep_langs, width=12).pack(side="left", padx=4)
        ttk.Checkbutton(f, text="Andere Programme vorlassen (halbe Kerne)", variable=self.gentle).pack(side="left", padx=12)
        ttk.Checkbutton(f, text="Fremden Anfang und Schluss abschneiden", variable=self.trim).pack(side="left", padx=12)
        ttk.Checkbutton(out, text="Original-Ton und -Untertitel behalten", variable=self.keep_orig,
                        command=lambda: (self._set_tracks(()), self._update_default_choices())) \
            .grid(row=2, column=2, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(out, text="Video aus:").grid(row=3, column=0, sticky="w")
        vf = ttk.Frame(out)
        vf.grid(row=3, column=1, columnspan=3, sticky="ew")
        vf.columnconfigure(0, weight=1)
        ttk.Entry(vf, textvariable=self.video_path).grid(row=0, column=0, sticky="ew", padx=4)
        ttk.Button(vf, text="Andere Datei …", command=lambda: self._pick("video")).grid(row=0, column=1)
        ttk.Label(vf, text="(leer = Referenz-Fassung)", style="Hint.TLabel").grid(row=0, column=2, padx=4)
        ttk.Label(out, text="Name der neuen Spur\n(leer = automatisch):").grid(row=4, column=0, sticky="w", pady=(4, 0))
        te = ttk.Entry(out, textvariable=self.track_title)
        te.grid(row=4, column=1, sticky="ew", padx=4, pady=(4, 0))
        self.track_title.trace_add("write", lambda *a: self._update_default_choices())
        ttk.Label(out, text="Haupt-Tonspur\n(Standard im Player):").grid(row=4, column=2, sticky="w",
                                                                         padx=(12, 0), pady=(4, 0))
        self.default_cb = ttk.Combobox(out, textvariable=self.default_track, state="readonly")
        self.default_cb.grid(row=4, column=3, sticky="ew", padx=4, pady=(4, 0))
        self.tracks = ()            # eigene Auswahl aus dem Track Manager, leer = Vorgabe
        self.tracks_btn = ttk.Button(out, text="Spuren auswählen …", command=self._pick_tracks)
        self.video_path.trace_add("write", lambda *a: self._set_tracks(()))      # die Auswahl gilt für eine bestimmte Datei
        self.tracks_btn.grid(row=7, column=3, sticky="ew", padx=4, pady=(6, 0))
        ttk.Label(out, text="Dateiname:").grid(row=6, column=0, sticky="w", pady=(6, 0))
        nf = ttk.Frame(out)
        nf.grid(row=6, column=1, columnspan=3, sticky="ew", pady=(6, 0))
        nf.columnconfigure(0, weight=1)
        ttk.Entry(nf, textvariable=self.out_name).grid(row=0, column=0, sticky="ew", padx=4)
        ttk.Button(nf, text="Name suchen …", command=self._name_search).grid(row=0, column=1, padx=(0, 4))
        self.release = None         # Angaben nach den Release-Regeln, None = aus
        self.release_saved = {}     # Gruppe und Vorlage bleiben für den nächsten Film
        self.rules_btn = ttk.Button(nf, text="Release-Regeln …", command=self._pick_rules)
        self.rules_btn.grid(row=0, column=2, padx=(0, 4))
        self.mkv_title = tk.StringVar(value="")
        self.mkv_ids = ()
        self.name_settings = {}
        self.name_states = {}      # (Referenz, anzupassende Datei) → Zustand des Namensfensters
        self.mkv_lbl = ttk.Label(nf, text="", style="Hint.TLabel")
        self.mkv_lbl.grid(row=1, column=0, columnspan=3, sticky="w", padx=4)
        self.out_dir = tk.StringVar()
        ttk.Label(out, text="Zielordner:").grid(row=5, column=0, sticky="w", pady=(6, 0))
        of = ttk.Frame(out)
        of.grid(row=5, column=1, columnspan=3, sticky="ew", pady=(6, 0))
        of.columnconfigure(0, weight=1)
        ttk.Entry(of, textvariable=self.out_dir).grid(row=0, column=0, sticky="ew", padx=4)
        ttk.Button(of, text="Durchsuchen …", command=self._pick_dir).grid(row=0, column=1)

        ttk.Label(out, text="Tonspuren benennen:").grid(row=7, column=0, sticky="w", pady=(6, 0))
        self.track_names = tk.StringVar(value=list(NAME_CHOICES)[0])
        tn = ttk.Combobox(out, textvariable=self.track_names, values=list(NAME_CHOICES), state="readonly")
        tn.grid(row=7, column=1, columnspan=2, sticky="ew", padx=4, pady=(6, 0))
        tn.bind("<<ComboboxSelected>>", lambda e: self._update_default_choices())

        # Optionen
        opt = ttk.Frame(self.nb, padding=8)
        self.nb.add(opt, text="  3. Optionen  ")
        spf = ttk.Frame(self.nb, padding=8)
        self.nb.add(spf, text="  4. Sprache & Untertitel  ")
        self._build_speech_tab(spf)
        opt.columnconfigure(1, weight=1)
        self.loud = tk.BooleanVar(value=True)
        self.match_sound = tk.BooleanVar(value=True)
        self.extra_db = tk.DoubleVar(value=0.0)
        self.tempo = tk.BooleanVar(value=True)
        self.keep_pitch = tk.BooleanVar(value=False)
        self.chapters = tk.BooleanVar(value=True)
        self.previews = tk.BooleanVar(value=True)
        self.review_var = tk.BooleanVar(value=True)
        self.xfade = tk.IntVar(value=20)
        self.maxshift = tk.IntVar(value=15)
        r = 0
        f = ttk.Frame(opt)
        f.grid(row=r, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(f, text="Lautstärke der eingefügten Stellen an die angepasste Spur angleichen (EBU R128)",
                        variable=self.loud).pack(side="left")
        ttk.Label(f, text="   zusätzlich:").pack(side="left")
        ttk.Spinbox(f, from_=-12, to=12, increment=0.5, width=5, textvariable=self.extra_db).pack(side="left")
        ttk.Label(f, text="dB").pack(side="left")
        r += 1
        ttk.Checkbutton(opt, text="Eingefügte Stellen auch in Klangfarbe und Rauschen angleichen", variable=self.match_sound).grid(row=r, column=0, columnspan=2, sticky="w")
        r += 1
        self.boost = tk.StringVar(value=list(BOOST_CHOICES)[0])
        f = ttk.Frame(opt)
        f.grid(row=r, column=0, columnspan=2, sticky="w", pady=2)
        ttk.Label(f, text="Lautstärke der ganzen neuen Spur:").pack(side="left")
        ttk.Combobox(f, textvariable=self.boost, values=list(BOOST_CHOICES), state="readonly", width=34) \
            .pack(side="left", padx=4)
        ttk.Label(f, text="   verschieben um:").pack(side="left")
        self.shift = tk.StringVar(value="0")
        ttk.Spinbox(f, from_=-2000, to=2000, increment=10, width=6, textvariable=self.shift).pack(side="left", padx=2)
        ttk.Label(f, text="ms (+ = später)").pack(side="left")
        self.dialog_check = tk.BooleanVar(value=True)
        self._dialog_box = lambda parent: ttk.Checkbutton(parent, text="Dialoge und Stellen nachprüfen", variable=self.dialog_check)
        r += 1
        self.restore = tk.StringVar(value=list(RESTORE_CHOICES)[0])
        f = ttk.Frame(opt)
        f.grid(row=r, column=0, columnspan=2, sticky="w", pady=2)
        ttk.Label(f, text="Alten Ton auffrischen (Rauschen, Brummen):").pack(side="left")
        ttk.Combobox(f, textvariable=self.restore, values=list(RESTORE_CHOICES), state="readonly", width=30) \
            .pack(side="left", padx=4)
        ttk.Button(f, text="Vorher", command=lambda: self._hear_restore(0)).pack(side="left", padx=(4, 0))
        ttk.Button(f, text="Nachher", command=lambda: self._hear_restore(1)).pack(side="left", padx=4)
        self._dialog_box(f).pack(side="left", padx=12)
        r += 1
        self.dynamics, self.declip, self.de2_better = tk.StringVar(value=list(DYNAMICS_CHOICES)[0]), tk.BooleanVar(value=False), tk.BooleanVar(value=False)
        f = ttk.Frame(opt)
        f.grid(row=r, column=0, columnspan=2, sticky="w", pady=2)
        ttk.Label(f, text="Leise Dialoge:").pack(side="left")
        ttk.Combobox(f, textvariable=self.dynamics, values=list(DYNAMICS_CHOICES), state="readonly", width=36).pack(side="left", padx=4)
        ttk.Checkbutton(f, text="Übersteuerung mindern", variable=self.declip).pack(side="left", padx=12)
        ttk.Checkbutton(f, text="Bessere Stellen aus der zweiten Fassung nehmen", variable=self.de2_better).pack(side="left")
        r += 1
        f = ttk.Frame(opt)
        f.grid(row=r, column=0, columnspan=2, sticky="w", pady=2)
        ttk.Label(f, text="Kanäle der anzupassenden Spur:").pack(side="left")
        ttk.Combobox(f, textvariable=self.channel_map, values=list(CHANNEL_MAPS), state="readonly", width=36).pack(side="left", padx=4)
        ttk.Checkbutton(f, text="Schiefen Tonkopf ausgleichen", variable=self.azimuth).pack(side="left", padx=12)
        ttk.Checkbutton(f, text="Dialog als Untertitel mitschreiben", variable=self.dub_subs).pack(side="left")
        r += 1
        f = ttk.Frame(opt)
        f.grid(row=r, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(f, text="Tempo automatisch erkennen und angleichen (PAL u. a.)",
                        variable=self.tempo).pack(side="left")
        ttk.Checkbutton(f, text="dabei Tonhöhe unverändert lassen (sonst wird sie korrigiert)",
                        variable=self.keep_pitch).pack(side="left", padx=12)
        r += 1
        f = ttk.Frame(opt)
        f.grid(row=r, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(f, text="Kapitelmarken an den eingefügten Stellen", variable=self.chapters).pack(side="left")
        ttk.Checkbutton(f, text="Vor dem Schreiben prüfen (Kontrollfenster mit Player und Timeline)",
                        variable=self.review_var).pack(side="left", padx=12)
        ttk.Checkbutton(f, text="Hörproben der Übergänge + Bericht", variable=self.previews).pack(side="left", padx=12)
        r += 1
        f = ttk.Frame(opt)
        f.grid(row=r, column=0, columnspan=2, sticky="w", pady=(2, 0))
        ttk.Label(f, text="Überblendung an Schnitten:").pack(side="left")
        ttk.Spinbox(f, from_=0, to=200, increment=5, width=5, textvariable=self.xfade).pack(side="left")
        ttk.Label(f, text="ms      Max. Versatz-Suche:").pack(side="left")
        ttk.Spinbox(f, from_=2, to=120, increment=1, width=5, textvariable=self.maxshift).pack(side="left")
        ttk.Label(f, text="Minuten").pack(side="left")
        r += 1
        self.reorder = tk.BooleanVar(value=True)
        self.detect_err = tk.BooleanVar(value=True)
        self.err_mode = tk.StringVar(value=list(ERR_MODES)[0])
        f = ttk.Frame(opt)
        f.grid(row=r, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Checkbutton(f, text="Umgestellte Szenen erkennen (im ganzen Film suchen)",
                        variable=self.reorder).pack(side="left")
        ttk.Checkbutton(f, text="Empfangsfehler suchen (fragt beim Start: TV-Aufnahme?), dann:",
                        variable=self.detect_err).pack(side="left", padx=(16, 4))
        ttk.Combobox(f, textvariable=self.err_mode, values=list(ERR_MODES), state="readonly", width=34) \
            .pack(side="left")
        r += 1
        self.video_match = tk.BooleanVar(value=True)
        self.video_hw = tk.BooleanVar(value=True)
        f = ttk.Frame(opt)
        f.grid(row=r, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Checkbutton(f, text="Bildabgleich (wenn beide Dateien ein Video haben – findet Schnitte auch in "
                                "Dialogszenen)", variable=self.video_match).pack(side="left")
        ttk.Checkbutton(f, text="Grafikkarte zum Dekodieren nutzen", variable=self.video_hw) \
            .pack(side="left", padx=(16, 0))
        r += 1
        self.sensitivity = tk.StringVar(value=list(SENS_MODES)[0])
        f = ttk.Frame(opt)
        f.grid(row=r, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(f, text="Empfindlichkeit:").pack(side="left")
        ttk.Combobox(f, textvariable=self.sensitivity, values=list(SENS_MODES), state="readonly", width=58) \
            .pack(side="left", padx=(6, 0))
        r += 1
        self.close_mode = tk.StringVar(value=list(CLOSE_MODES)[0])
        f = ttk.Frame(opt)
        f.grid(row=r, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(f, text="Beim Schließen (X):").pack(side="left")
        ttk.Combobox(f, textvariable=self.close_mode, values=list(CLOSE_MODES), state="readonly", width=44) \
            .pack(side="left", padx=(6, 0))
        ttk.Label(f, text="   Darstellung:").pack(side="left")
        cb = ttk.Combobox(f, textvariable=self.theme_mode, values=list(TH.MODES), state="readonly", width=12)
        cb.pack(side="left", padx=(6, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: self._set_theme())
        ttk.Label(f, text=M.t("  Schrift: Strg + / Strg − / Strg 0"), style="Hint.TLabel").pack(side="left")
        r += 1
        self.tmdb_key = tk.StringVar()
        self.custom_tags = tk.StringVar()
        f = ttk.Frame(opt)
        f.grid(row=r, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text="TMDB-Schlüssel (für „Name suchen“):").grid(row=0, column=0, sticky="w")
        self.tmdb_entry = ttk.Entry(f, textvariable=self.tmdb_key, show="•")
        self.tmdb_entry.grid(row=0, column=1, sticky="ew", padx=4)
        self.show_tmdb = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="anzeigen", variable=self.show_tmdb,
                        command=lambda: self.tmdb_entry.config(show="" if self.show_tmdb.get() else "•")) \
            .grid(row=0, column=2)
        ttk.Button(f, text="Kostenlosen Schlüssel holen …",
                   command=lambda: __import__("webbrowser").open("https://www.themoviedb.org/settings/api")) \
            .grid(row=0, column=3, padx=4)
        ttk.Label(f, text="Eigene Kennzeichen (mit Komma getrennt):").grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Entry(f, textvariable=self.custom_tags).grid(row=1, column=1, columnspan=3, sticky="ew", padx=4,
                                                         pady=(4, 0))

        # Warteschlange
        qf = ttk.LabelFrame(outer, text=" 5. Warteschlange ", padding=8)
        qf.grid(row=3, column=0, sticky="nsew", pady=(0, 6))
        outer.rowconfigure(3, weight=1)
        qf.columnconfigure(0, weight=1)
        qf.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(qf, columns=("job", "fmt", "status"), show="headings", height=4)
        self.tree.heading("job", text="Auftrag")
        self.tree.heading("fmt", text="Format")
        self.tree.heading("status", text="Status")
        self.tree.column("job", width=430, stretch=True)
        self.tree.column("fmt", width=190, stretch=False)
        self.tree.column("status", width=150, stretch=False)
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<Double-1>", lambda e: self._open_report())
        bf = ttk.Frame(qf)
        bf.grid(row=1, column=0, sticky="w", pady=(4, 0))
        for txt, cmd in (("Hinzufügen", self._add), ("Testclip …", self._add_clip), ("Entfernen", self._remove), ("▲", lambda: self._shift(-1)), ("▼", lambda: self._shift(1)), ("Bericht öffnen", self._open_report),
                         ("Ordner öffnen", self._open_folder)):
            ttk.Button(bf, text=txt, command=cmd, width=16 if len(txt) > 1 else 3).pack(side="left", padx=(0, 6))

        # Start / Fortschritt / Protokoll
        pf = ttk.Frame(outer)
        pf.grid(row=4, column=0, sticky="ew")
        pf.columnconfigure(1, weight=1)
        self.start_btn = ttk.Button(pf, text="▶  Start", command=self._start, width=14)
        self.start_btn.grid(row=0, column=0, rowspan=4, sticky="ns")
        self.stop_btn = ttk.Button(pf, text="■  Abbrechen", command=self._stop, width=14, state="disabled")
        self.stop_btn.grid(row=0, column=3, rowspan=4, sticky="ns")
        self.pause_btn = ttk.Button(pf, text="Pause", command=self._pause, width=14)
        self.pause_btn.grid(row=0, column=2, rowspan=4, sticky="ns", padx=(0, 6))
        self.status_total = ttk.Label(pf, text="Gesamt: bereit.", font="DSNormalBold")
        self.status_total.grid(row=0, column=1, sticky="w", padx=8)
        self.pbar_total = ttk.Progressbar(pf, maximum=1000)
        self.pbar_total.grid(row=1, column=1, sticky="ew", padx=8)
        self.status = ttk.Label(pf, text="Aktueller Schritt: –")
        self.status.grid(row=2, column=1, sticky="w", padx=8, pady=(4, 0))
        self.pbar = ttk.Progressbar(pf, maximum=1000)
        self.pbar.grid(row=3, column=1, sticky="ew", padx=8)
        df = ttk.Frame(outer)
        df.grid(row=5, column=0, sticky="ew", pady=(6, 0))
        self.debug = tk.BooleanVar(value=False)
        ttk.Label(df, text="Protokoll:").pack(side="left")
        ttk.Checkbutton(df, text="Debug-Modus (zeigt jeden Arbeitsschritt im Detail und speichert "
                                 "<Name>_Debug.log)", variable=self.debug,
                        command=self._debug_toggled).pack(side="left", padx=8)
        ttk.Button(df, text="Protokoll speichern …", command=self._save_log).pack(side="right")
        ttk.Button(df, text="Anleitung", command=lambda: open_path(ff.doc_path("LIESMICH.txt"))) \
            .pack(side="right", padx=4)
        ttk.Button(df, text="Leeren", command=lambda: self.log_txt.delete("1.0", "end")).pack(side="right", padx=4)
        lf = ttk.Frame(outer)
        lf.grid(row=6, column=0, sticky="nsew", pady=(2, 0))
        outer.rowconfigure(6, weight=1)
        lf.columnconfigure(0, weight=1)
        lf.rowconfigure(0, weight=1)
        self.log_txt = tk.Text(lf, height=8, wrap="word", font="DSMono")
        TH.style_text(self.log_txt)
        self.log_txt.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(lf, command=self.log_txt.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.log_txt.configure(yscrollcommand=sb.set)
        def _log_colors():
            self.log_txt.tag_configure("dbg", foreground=TH.c("log_dbg"))
            self.log_txt.tag_configure("warn", foreground=TH.c("log_warn"))
            self.log_txt.tag_configure("err", foreground=TH.c("log_err"))
        _log_colors()
        TH.on_change(_log_colors)
        self.log_txt.tag_configure("dbg", elide=True)
        self._prog = None

    def _build_speech_tab(self, sp):
        sp.columnconfigure(1, weight=1)
        self.speech_cuts = tk.BooleanVar(value=True)
        self.speech_ext = tk.DoubleVar(value=3.0)
        self.wmodel = tk.StringVar(value=list(SP.MODELS)[0])
        self.subs_langs = []
        self.deepl_key = tk.StringVar()
        ok = SP.whisper_available()
        f = ttk.Frame(sp)
        f.grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Checkbutton(f, text="Übergänge zwischen den Sprachen in Sprechpausen legen (nicht mitten im Wort)",
                        variable=self.speech_cuts).pack(side="left")
        ttk.Label(f, text="   eingefügte Stelle max. verlängern um").pack(side="left")
        ttk.Spinbox(f, from_=0, to=15, increment=0.5, width=5, textvariable=self.speech_ext).pack(side="left")
        ttk.Label(f, text="s je Seite").pack(side="left")
        ttk.Label(sp, text="Spracherkennung:").grid(row=1, column=0, sticky="w", pady=(6, 0))
        f = ttk.Frame(sp)
        f.grid(row=1, column=1, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Combobox(f, textvariable=self.wmodel, values=list(SP.MODELS), state="readonly", width=34) \
            .pack(side="left")
        ttk.Label(f, text=("  ✓ Whisper installiert (Modell wird beim ersten Mal geladen: 0,5–3 GB)" if ok else
                           "  ✗ Whisper nicht installiert – nur einfache Pausenerkennung, keine Untertitel. "
                           + M.t("DubSplice_starten.bat erneut ausführen.")),
                  style="Ok.TLabel" if ok else "Err.TLabel").pack(side="left")
        self.wdevice = tk.StringVar(value=list(SP.DEVICES)[0])
        ttk.Label(sp, text="Rechnen auf:").grid(row=2, column=0, sticky="w", pady=(6, 0))
        f = ttk.Frame(sp)
        f.grid(row=2, column=1, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Combobox(f, textvariable=self.wdevice, values=list(SP.DEVICES), state="readonly", width=52) \
            .pack(side="left")
        self.gpu_lbl = ttk.Label(f, text="  Grafikkarte wird geprüft …", style="Hint.TLabel", wraplength=480)
        self.gpu_lbl.pack(side="left")
        if ok:
            threading.Thread(target=lambda: self.msgs.put(("gpu", SP.gpu_info())), daemon=True).start()
        else:
            self.gpu_lbl.config(text="")
        ttk.Separator(sp).grid(row=3, column=0, columnspan=3, sticky="ew", pady=8)
        ttk.Label(sp, text="Forced-Untertitel\nfür eingefügte Stellen:").grid(row=4, column=0, sticky="w")
        self.subs = tk.StringVar(value="Keine")
        self.subs_cb = ttk.Combobox(sp, textvariable=self.subs, values=["Keine"], state="readonly")
        self.subs_cb.grid(row=4, column=1, columnspan=2, sticky="ew", padx=4)
        self.subs_cb.bind("<<ComboboxSelected>>", lambda e: self._subs_changed())
        self.subs_file = ""
        ttk.Label(sp, text="Sprachen (automatisch):").grid(row=5, column=0, sticky="w", pady=(6, 0))
        f = ttk.Frame(sp)
        f.grid(row=5, column=1, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(f, text="Sprachen wählen …", command=self._pick_langs).pack(side="left", padx=4)
        self.langs_lbl = ttk.Label(f, text="")
        self.langs_lbl.pack(side="left", padx=6)
        ttk.Label(sp, text="DeepL-Schlüssel (optional):").grid(row=6, column=0, sticky="w", pady=(6, 0))
        f = ttk.Frame(sp)
        f.grid(row=6, column=1, columnspan=2, sticky="ew", pady=(6, 0))
        f.columnconfigure(0, weight=1)
        self.deepl_entry = ttk.Entry(f, textvariable=self.deepl_key, show="•")
        self.deepl_entry.grid(row=0, column=0, sticky="ew", padx=4)
        self.show_key = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="anzeigen", variable=self.show_key,
                        command=lambda: self.deepl_entry.config(show="" if self.show_key.get() else "•")) \
            .grid(row=0, column=1)
        ttk.Label(f, text="leer = kostenlose Offline-Übersetzung", style="Hint.TLabel").grid(row=0, column=2, padx=6)
        ttk.Separator(sp).grid(row=7, column=0, columnspan=3, sticky="ew", pady=8)
        ttk.Label(sp, text="Untertitel der anzupassenden\nFassung mit übertragen:").grid(row=8, column=0, sticky="w")
        self.adj_subs = tk.StringVar(value="Keine")
        self.adj_subs_cb = ttk.Combobox(sp, textvariable=self.adj_subs, values=["Keine"], state="readonly")
        self.adj_subs_cb.grid(row=8, column=1, columnspan=2, sticky="ew", padx=4)
        self.adj_subs_cb.bind("<<ComboboxSelected>>", lambda e: self._adj_subs_changed())
        self._langs_changed()

    def _update_adj_subs(self):
        vals = ["Keine"]
        if self.de_info:
            vals += [f"Spur {ff.describe_sub(x)}" for x in self.de_info["subs"] if x["text"] or x["codec"] in IMAGE_SUBS]
        vals.append("Externe SRT-Datei …")
        if self.adj_subs_file:
            vals.insert(-1, f"Datei: {os.path.basename(self.adj_subs_file)}")
        self.adj_subs_cb["values"] = vals
        if self.adj_subs.get() not in vals:
            self.adj_subs.set("Keine")

    def _adj_subs_changed(self):
        if self.adj_subs.get().startswith("Externe"):
            p = filedialog.askopenfilename(title="Untertitel der anzupassenden Fassung",
                                           initialdir=self._initial_dir("subs"),
                                           filetypes=[("SRT-Untertitel", "*.srt"), ("Alle Dateien", "*.*")])
            if p:
                self.adj_subs_file = os.path.normpath(p)
                self.last_dirs["subs"] = os.path.dirname(p)
                self._update_adj_subs()
                self.adj_subs.set(f"Datei: {os.path.basename(p)}")
            else:
                self.adj_subs.set("Keine")

    def _pick_extra(self):
        if not self.de_info:
            messagebox.showinfo(APP, "Bitte zuerst die anzupassende Fassung wählen.")
            return
        main = self.de_track.current()
        others = [a for a in self.de_info["audio"] if a["rel"] != main]
        if not others:
            messagebox.showinfo(APP, "Die anzupassende Datei hat keine weiteren Tonspuren.")
            return
        d = tk.Toplevel(self)
        d.title("Weitere Spuren anpassen")
        d.transient(self)
        d.grab_set()
        ttk.Label(d, text="Diese Spuren derselben Datei werden mit derselben Schnittliste angepasst\n"
                          "(z. B. Stereo-Fassung oder Kommentar) und als zusätzliche Spuren ausgegeben:",
                  padding=10).pack(anchor="w")
        vs = {}
        for a in others:
            v = tk.BooleanVar(value=a["rel"] in self.extra_tracks)
            vs[a["rel"]] = v
            ttk.Checkbutton(d, text=ff.describe_audio(a), variable=v).pack(anchor="w", padx=14)

        def ok():
            self.extra_tracks = [k for k, v in vs.items() if v.get()]
            self._update_info()
            d.destroy()
        b = ttk.Frame(d, padding=10)
        b.pack(fill="x")
        ttk.Button(b, text="OK", command=ok).pack(side="right")
        ttk.Button(b, text="Abbrechen", command=d.destroy).pack(side="right", padx=6)

    def _langs_changed(self):
        self.langs_lbl.config(text=", ".join(TR.lang_name(c) for c in self.subs_langs)
                              or f"{self.adj_lang.get()} (Zielsprache)")

    def _pick_langs(self):
        d = tk.Toplevel(self)
        d.title("Untertitel-Sprachen")
        d.transient(self)
        d.grab_set()
        ttk.Label(d, text="Für welche Sprachen sollen Untertitel der eingefügten Stellen erstellt werden?\n"
                          "Jede Sprache wird eine eigene Untertitelspur (die erste ist Standard).",
                  padding=10).grid(row=0, column=0, columnspan=4, sticky="w")
        vars_ = {}
        for n, (name, code, *_x) in enumerate(TR.LANGS):
            v = tk.BooleanVar(value=code in self.subs_langs)
            vars_[code] = v
            ttk.Checkbutton(d, text=name, variable=v).grid(row=1 + n // 4, column=n % 4, sticky="w", padx=10)

        def ok():
            chosen = [c for c in self.subs_langs if vars_.get(c) and vars_[c].get()]
            chosen += [c for _, c, *_x in TR.LANGS if vars_[c].get() and c not in chosen]
            if chosen == [self._code(self.adj_lang)]:
                chosen = []   # = immer die Zielsprache
            self.subs_langs = chosen
            self._langs_changed()
            d.destroy()
        b = ttk.Frame(d, padding=10)
        b.grid(row=99, column=0, columnspan=4, sticky="e")
        ttk.Button(b, text="OK", command=ok).pack(side="right")
        ttk.Button(b, text="Abbrechen", command=d.destroy).pack(side="right", padx=6)

    # ------------------------------------------------------------- Rechtsklick-Menü
    def _install_context_menu(self):
        """Ausschneiden/Kopieren/Einfügen/Alles markieren per Rechtsklick in allen Eingabefeldern."""
        menu = tk.Menu(self, tearoff=0)
        self._ctx_menu = menu
        for cls in ("TEntry", "Entry", "TCombobox", "TSpinbox", "Spinbox", "Text"):
            for seq in M.RIGHT_CLICK:
                self.bind_class(cls, seq, self._show_context_menu, add="+")
            self.bind_class(cls, f"<{M.CMD}-a>", self._select_all, add="+")
            self.bind_class(cls, f"<{M.CMD}-A>", self._select_all, add="+")

    def _readonly(self, w):
        try:
            if isinstance(w, tk.Text):
                return w is self.log_txt
            return "readonly" in str(w.cget("state")) or str(w.cget("state")) == "disabled"
        except tk.TclError:
            return False

    def _select_all(self, event):
        w = event.widget
        try:
            if isinstance(w, tk.Text):
                w.tag_add("sel", "1.0", "end-1c")
            else:
                w.selection_range(0, "end")
                w.icursor("end")
        except tk.TclError:
            pass
        return "break"

    def _show_context_menu(self, event):
        w = event.widget
        try:
            w.focus_set()
        except tk.TclError:
            pass
        ro = self._readonly(w)
        if isinstance(w, tk.Text):
            has_sel = bool(w.tag_ranges("sel"))
        else:
            try:
                has_sel = w.selection_present()
            except (tk.TclError, AttributeError):
                has_sel = False
        if not has_sel and not isinstance(w, tk.Text):
            try:  # nichts markiert -> ganzes Feld markieren, damit "Kopieren" sofort klappt
                w.selection_range(0, "end")
                has_sel = bool(w.get())
            except (tk.TclError, AttributeError):
                pass
        try:
            clip = bool(self.clipboard_get())
        except tk.TclError:
            clip = False
        m = self._ctx_menu
        m.delete(0, "end")
        st = lambda ok: "normal" if ok else "disabled"
        m.add_command(label="Ausschneiden", accelerator=M.acc("X"), state=st(has_sel and not ro),
                      command=lambda: w.event_generate("<<Cut>>"))
        m.add_command(label="Kopieren", accelerator=M.acc("C"), state=st(has_sel),
                      command=lambda: self._copy(w))
        m.add_command(label="Einfügen", accelerator=M.acc("V"), state=st(clip and not ro),
                      command=lambda: self._paste(w))
        m.add_separator()
        m.add_command(label="Alles markieren", accelerator=M.acc("A"),
                      command=lambda: self._select_all(type("E", (), {"widget": w})()))
        if not ro and not isinstance(w, tk.Text):
            m.add_command(label="Feld leeren", command=lambda: w.delete(0, "end"))
        m.tk_popup(event.x_root, event.y_root)
        m.grab_release()
        return "break"

    def _copy(self, w):
        try:
            txt = w.get("sel.first", "sel.last") if isinstance(w, tk.Text) else w.selection_get()
        except tk.TclError:
            txt = w.get() if not isinstance(w, tk.Text) else ""
        if txt:
            self.clipboard_clear()
            self.clipboard_append(txt)

    def _paste(self, w):
        try:
            txt = self.clipboard_get()
        except tk.TclError:
            return
        if isinstance(w, tk.Text):
            w.insert("insert", txt)
            return
        txt = txt.strip().strip('"').replace("\r", "").replace("\n", " ")  # z. B. "Als Pfad kopieren"
        try:
            if w.selection_present():
                w.delete("sel.first", "sel.last")
        except tk.TclError:
            pass
        w.insert("insert", txt)
        w.icursor("insert")
        w.focus_set()
        self._path_pasted(w)

    def _path_pasted(self, w):
        """Wurde ein Dateipfad in ein Quellenfeld eingefügt, die Datei gleich einlesen."""
        for which, var in (("en", self.en_path), ("de", self.de_path), ("video", self.video_path)):
            if str(w.cget("textvariable")) == str(var) and os.path.isfile(var.get()):
                p = os.path.normpath(var.get())
                var.set(p)
                self.last_dirs[which] = os.path.dirname(p)
                if which == "en":
                    if not self.out_dir.get():
                        self.out_dir.set(os.path.dirname(p))
                    self._reset_mkv_meta()
                if which in ("en", "de"):
                    self._refresh_auto_name()
                self._probe(which, p)

    # ------------------------------------------------------------- Dateien
    def _initial_dir(self, which, current=""):
        if current and os.path.isdir(os.path.dirname(current)):
            return os.path.dirname(current)
        d = self.last_dirs.get(which)
        if d and os.path.isdir(d):
            return d
        for other in ("en", "de", "video", "out"):
            d = self.last_dirs.get(other)
            if d and os.path.isdir(d):
                return d
        return os.path.expanduser("~")

    def _pick(self, which):
        titles = {"en": "Referenz-Fassung wählen", "de": "Anzupassende Fassung wählen",
                  "video": "Videodatei wählen"}
        cur = {"en": self.en_path, "de": self.de_path, "video": self.video_path}[which].get()
        p = filedialog.askopenfilename(title=titles[which], filetypes=MEDIA_TYPES,
                                       initialdir=self._initial_dir(which, cur))
        if not p:
            return
        self._take(which, os.path.normpath(p))

    def _pick_dvd(self, which, iso=False):
        p = filedialog.askopenfilename(title="DVD-Abbild wählen", filetypes=[("DVD-Abbild", "*.iso *.img")], initialdir=self._initial_dir(which)) if iso else filedialog.askdirectory(title="DVD-Ordner wählen (enthält den Ordner VIDEO_TS)", mustexist=True,
                                    initialdir=self._initial_dir(which))
        if p:
            self._read_dvd(which, os.path.normpath(p))

    def _join_parts(self):
        """Teile einer Aufnahme verbinden und als anzupassende Fassung nehmen."""
        from . import parts as PA
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(APP, "Bitte warten, bis der laufende Auftrag fertig ist.")
            return
        ps = [os.path.normpath(p) for p in filedialog.askopenfilenames(title="Einen Teil oder alle Teile der Reihe nach wählen", filetypes=MEDIA_TYPES, initialdir=self._initial_dir("de")) or ()]
        ps = PA.siblings(ps[0]) if len(ps) == 1 else sorted(ps)
        if not ps:
            return
        self.start_btn.config(state="disabled")

        def work():
            try:
                p = PA.join(ps, lambda m: self.msgs.put(("log", m)), lambda f, t="": self.msgs.put(("prog", dict(overall=f, step_no=1, n_steps=1, step="Teile verbinden", step_frac=f, detail=t, eta_step=None, eta_total=None), 1, 1)))
                self.msgs.put(("ui", lambda: (self.de_path.set(p), self._probe("de", p)), threading.Event(), {}))
            except Exception as e:      # noqa: BLE001
                self.msgs.put(("ui", lambda e=e: messagebox.showerror(APP, str(e), parent=self), threading.Event(), {}))
            self.msgs.put(("done",))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _pick_second(self):
        p = filedialog.askopenfilename(title="Zweite anzupassende Fassung wählen", filetypes=MEDIA_TYPES,
                                       initialdir=self._initial_dir("de", self.de2_path.get()))
        if p:
            self.de2_path.set(os.path.normpath(p))
            self._probe_second()

    def _pick_more(self):
        """Dritte und weitere Fassungen wählen (mehrere auf einmal). Abbrechen leert die Liste auf Nachfrage."""
        if not self.de2_path.get().strip():
            messagebox.showinfo(APP, "Wähle zuerst die zweite Fassung.", parent=self)
            return
        ps = filedialog.askopenfilenames(title="Weitere Fassungen wählen", filetypes=MEDIA_TYPES, initialdir=self._initial_dir("de", self.de2_path.get()))
        if not ps and self.de_more and messagebox.askyesno(APP, "Die weiteren Fassungen entfernen?", parent=self):
            self.de_more = []
        have = {os.path.normcase(os.path.abspath(p)) for p in (self.en_path.get(), self.de_path.get(), self.de2_path.get()) if p} | {os.path.normcase(p) for p, _ in self.de_more}
        for p in ps:
            p = os.path.normpath(p)
            try:
                au = ff.probe(p)["audio"]
            except Exception:      # noqa: BLE001
                au = []
            if not au or os.path.normcase(p) in have:
                messagebox.showwarning(APP, f"{os.path.basename(p)} ist schon dabei oder hat keinen Ton.", parent=self)
                continue
            self.de_more.append((p, next((a["rel"] for a in au if TR.lang_from_tag(a["lang"]) == self._code(self.adj_lang)), 0)))
        self.more_btn.config(text=f"Weitere ({len(self.de_more)})" if self.de_more else "Weitere …")

    def _probe_second(self):
        """Zweite Fassung einlesen. True, wenn sie leer oder brauchbar ist."""
        p = self.de2_path.get().strip().strip('"')
        if not p:
            self.de2_info, self.de2_track["values"] = None, []
            self.de2_track.set("")
            return True
        if self.de2_info and os.path.normcase(self.de2_info["path"]) == os.path.normcase(p):
            return True
        try:
            info = ff.probe(p)
        except Exception as e:      # noqa: BLE001
            messagebox.showerror(APP, f"Die zweite Fassung kann nicht gelesen werden:\n{e}")
            return False
        if not info["audio"]:
            messagebox.showerror(APP, "Die zweite Fassung enthält keine Tonspur.")
            return False
        self.de2_path.set(p)
        self.de2_info = info
        self.de2_track["values"] = [ff.describe_audio(a) for a in info["audio"]]
        self.de2_track.current(next((a["rel"] for a in info["audio"] if TR.lang_from_tag(a["lang"]) == self._code(self.adj_lang)), 0))
        return True

    def _hear_restore(self, after):
        """Hörprobe der anzupassenden Fassung vor bzw. nach dem Auffrischen."""
        import tempfile
        from . import restore as RS
        from .review import play_wav
        if not self.de_info:
            messagebox.showinfo(APP, "Bitte zuerst die anzupassende Fassung wählen.")
            return
        rel = max(0, self.de_track.current())
        level = RESTORE_CHOICES.get(self.restore.get()) or "light"
        key = (self.de_info["path"], rel, level)
        if getattr(self, "_restore_key", None) != key:
            self.config(cursor="watch")
            self.update_idletasks()
            try:
                td = getattr(self, "_restore_dir", None) or tempfile.TemporaryDirectory(prefix="dubsync_")
                self._restore_dir = td          # wird beim Beenden gelöscht
                self._restore_wavs = RS.sample(self.de_info["path"], rel, self.de_info["audio"][rel], level,
                                               self.de_info["duration"] * 0.3, td.name)
                self._restore_key = key
            except Exception as e:      # noqa: BLE001
                messagebox.showerror(APP, f"Hörprobe nicht möglich:\n{e}")
                return
            finally:
                self.config(cursor="")
        play_wav(self._restore_wavs[after])

    def _show_tech(self):
        """Technische Daten beider Quellen nebeneinander."""
        if not self.en_info or not self.de_info:
            messagebox.showinfo(APP, "Bitte zuerst die Referenz und die anzupassende Fassung wählen.")
            return
        from . import techinfo as TI
        try:
            c = TI.compare(TI.read(self.en_info["path"]), TI.read(self.de_info["path"]), max(0, self.en_track.current()), max(0, self.de_track.current()))
        except (RuntimeError, ValueError, KeyError) as e:
            messagebox.showerror(APP, f"Vergleich nicht möglich:\n{e}")
            return
        d = tk.Toplevel(self)
        d.title("Technischer Vergleich der Quellen")
        d.transient(self)
        tv = ttk.Treeview(d, columns=("a", "b"), height=len(c["rows"]), selectmode="none")
        for col, t, w in (("#0", "", 180), ("a", "Referenz", 340), ("b", "Anzupassende Fassung", 340)):
            tv.heading(col, text=t)
            tv.column(col, width=w)
        for r in c["rows"]:
            tv.insert("", "end", text=("" if r["same"] else "≠ ") + r["label"], values=(r["a"], r["b"]))
        tv.pack(fill="both", expand=True, padx=10, pady=10)
        for n in c["notes"]:
            ttk.Label(d, text=n, wraplength=840, padding=(12, 2)).pack(anchor="w")
        ttk.Button(d, text="Schließen", command=d.destroy).pack(anchor="e", padx=10, pady=10)
        return d

    # ---- Profile (gemeinsam mit der Browser-Version)
    def _profile_vars(self):
        """Feld in Job -> (Variable, {Beschriftung: Wert} oder None)"""
        return dict(fmt=(self.fmt, None), channels=(self.channels, CHANNEL_CHOICES), boost=(self.boost, BOOST_CHOICES), restore=(self.restore, RESTORE_CHOICES),
                    container=(self.container, CONTAINERS), film_folder=(self.film_folder, None), checksum=(self.checksum, None), manifest=(self.manifest, None), azimuth=(self.azimuth, None), dub_subs=(self.dub_subs, None), trim=(self.trim, None), gentle=(self.gentle, None), keep_langs=(self.keep_langs, None),
                    dynamics=(self.dynamics, DYNAMICS_CHOICES), declip=(self.declip, None), de2_better=(self.de2_better, None),
                    loudness=(self.loud, None), match_sound=(self.match_sound, None), mux_mkv=(self.mux, None), keep_orig=(self.keep_orig, None), track_names=(self.track_names, NAME_CHOICES),
                    sensitivity=(self.sensitivity, SENS_MODES), video_match=(self.video_match, None), speech_cuts=(self.speech_cuts, None),
                    dialog_check=(self.dialog_check, None), review=(self.review_var, None))

    def _fill_profiles(self):
        from . import store as ST
        m, ps = self.profile_menu, ST.profiles()
        m.delete(0, "end")
        for n in ps:
            m.add_command(label=n, command=lambda n=n: self._apply_profile(n))
        if ps:
            m.add_separator()
        for n in ST.TEMPLATES:
            m.add_command(label=n, command=lambda n=n: self._apply_profile(n))
        m.add_separator()
        m.add_command(label="Profile in Datei sichern …", command=self._export_profiles, state="normal" if ps else "disabled")
        m.add_command(label="Profile aus Datei laden …", command=self._import_profiles)
        m.add_command(label="Einstellungen als Profil speichern …", command=self._save_profile)
        if ps:
            d = tk.Menu(m, tearoff=0)
            for n in ps:
                d.add_command(label=n, command=lambda n=n: messagebox.askyesno(APP, f"Das Profil „{n}“ löschen?", parent=self) and ST.drop_profile(n))
            m.add_cascade(label="Profil löschen", menu=d)

    def _apply_profile(self, name):
        from . import store as ST
        p = ST.offers().get(name)
        if p is None:
            return
        for k, (var, names) in self._profile_vars().items():
            if k in p:
                v = next((n for n, x in names.items() if x == p[k]), None) if names else p[k]
                if v is not None and (k != "fmt" or v in O.FORMAT_NAMES):
                    var.set(v)
        if p.get("subs_mode") in ("none", "auto"):
            self.subs.set(AUTO_SUBS if p["subs_mode"] == "auto" else "Keine")
        self._set_tracks(())
        self._set_release(dict(p["release"]) if p["release"] else None)
        if p["release"]:
            self.release_saved = dict(p["release"])
        self._fmt_changed()
        self._update_default_choices()
        self._refresh_auto_name()
        self.log_txt.insert("end", f"Profil „{name}“ angewendet.\n")

    def _export_profiles(self):
        import json
        from . import store as ST
        p = filedialog.asksaveasfilename(title="Profile sichern", defaultextension=".json", initialfile="DubSplice-Profile.json", filetypes=[("Profile", "*.json")])
        if p:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(ST.export_profiles(), f, ensure_ascii=False, indent=1)

    def _import_profiles(self):
        import json
        from . import store as ST
        p = filedialog.askopenfilename(title="Profile laden", filetypes=[("Profile", "*.json"), ("Alle Dateien", "*.*")])
        if not p:
            return
        try:
            with open(p, encoding="utf-8") as f:
                n = ST.import_profiles(json.load(f))
            messagebox.showinfo(APP, f"{len(n)} Profil(e) übernommen: " + ", ".join(n), parent=self)
        except (OSError, ValueError) as e:
            messagebox.showerror(APP, str(e) if "Profil-Datei" in str(e) else "Diese Datei lässt sich nicht lesen.", parent=self)

    def _save_profile(self):
        from tkinter import simpledialog
        from . import store as ST
        name = simpledialog.askstring(APP, "Name des Profils, zum Beispiel „VHS auf DVD“:", parent=self)
        if not name or not name.strip():
            return
        if " ".join(name.split()) in ST.profiles() and not messagebox.askyesno(APP, "Dieses Profil gibt es schon. Überschreiben?", parent=self):
            return
        v = {k: names.get(var.get(), "") if names else var.get() for k, (var, names) in self._profile_vars().items()}
        if v["fmt"] not in O.FORMAT_NAMES:
            v.pop("fmt")                    # noch nicht gewählt: gehört dann nicht zum Profil
        v["subs_mode"] = "auto" if self.subs.get() == AUTO_SUBS else "none"
        v["release"] = self.release
        ST.save_profile(name, v)

    def _check_pair(self):
        """Schnelltest der beiden gewählten Dateien."""
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(APP, "Bitte warten, bis der laufende Auftrag fertig ist.")
            return
        if not self.en_info or not self.de_info:
            messagebox.showinfo(APP, "Bitte zuerst die Referenz und die anzupassende Fassung wählen.")
            return
        from .pipeline import check_pair
        a = (self.en_info["path"], max(0, self.en_track.current()), self.de_info["path"], max(0, self.de_track.current()))
        ff.CANCEL.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")

        def work():
            try:
                r = check_pair(*a, lambda f, t="": self.msgs.put(("prog", dict(
                    overall=f, step_no=1, n_steps=1, step="Schnelltest", step_frac=f, detail=t, eta_step=None, eta_total=None), 1, 1)))
                self.msgs.put(("log", "Schnelltest: " + r["text"]))
                show = messagebox.showwarning if r["verdict"] == "different" else messagebox.showinfo
                self.msgs.put(("ui", lambda: show(APP, r["text"], parent=self), threading.Event(), {}))
            except ff.Cancelled:
                self.msgs.put(("log", "Schnelltest abgebrochen."))
            except Exception as e:      # noqa: BLE001
                self.msgs.put(("log", f"FEHLER beim Schnelltest: {e}"))
                self.msgs.put(("ui", lambda e=e: messagebox.showerror(APP, str(e), parent=self), threading.Event(), {}))
            self.msgs.put(("done",))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _doctor(self):
        """Fertigen Film prüfen und den Bericht öffnen."""
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(APP, "Bitte warten, bis der laufende Auftrag fertig ist.")
            return
        p = filedialog.askopenfilename(title="Fertigen Film wählen", filetypes=MEDIA_TYPES, initialdir=self._initial_dir("out"))
        if not p:
            return
        pic = messagebox.askyesnocancel(APP, "Auch jedes einzelne Bild prüfen?\n\nDas findet Standbilder, Schwarzbilder und durchlaufende Bilder, dauert aber ein bis zwei Minuten länger.", parent=self)
        if pic is None:
            return
        from . import doctor as DO
        self.log_txt.insert("end", "\n=== Dub Doctor ===\n")
        ff.CANCEL.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")

        def work():
            try:
                r = DO.check(os.path.normpath(p), progress=lambda f, t="": self.msgs.put(("prog", dict(
                    overall=f, step_no=1, n_steps=1, step="Dub Doctor", step_frac=f, detail=t, eta_step=None, eta_total=None), 1, 1)),
                    log=lambda m: self.msgs.put(("log", m)), picture=pic)
                rep = DO.write_report(r)
                self.msgs.put(("ui", lambda: (messagebox.showinfo(APP, f"{r['name']}\n\n{r['total']} von 100, {r['grade']}\n\n" + "\n".join(
                    f"{x['name']}: {'–' if x['points'] is None else x['points']}" for x in r["parts"]) + "\n\nDer Bericht öffnet sich jetzt.", parent=self), open_path(rep), self._offer_repair(r)), threading.Event(), {}))
            except ff.Cancelled:
                self.msgs.put(("log", "Prüfung abgebrochen."))
            except Exception as e:      # noqa: BLE001
                self.msgs.put(("log", f"FEHLER beim Prüfen: {e}"))
                self.msgs.put(("ui", lambda e=e: messagebox.showerror(APP, str(e), parent=self), threading.Event(), {}))
            self.msgs.put(("done",))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _offer_repair(self, r):
        """Nach dem Dub Doctor: Was sich durch Neuausrichten beheben lässt, gleich einreihen."""
        from . import repair as RP
        todo = RP.fixable(r["items"])
        if not todo or r["orig"] is None or not messagebox.askyesno(APP, "Das lässt sich vielleicht beheben:\n\n– " + "\n– ".join(todo[:6]) + "\n\nDie Synchronspur neu am Originalton ausrichten? Der Film "
                                                                     "bleibt unverändert, das Ergebnis liegt daneben.", parent=self):
            return
        try:
            job = RP.job(r["path"], r["items"], r["dub"], r["orig"])
        except (RuntimeError, ValueError) as e:
            messagebox.showerror(APP, str(e), parent=self)
            return
        iid = self.tree.insert("", "end", values=(job.label(), job.fmt, "wartet"))
        self.jobs.append({"job": job, "iid": iid, "status": "wartet", "result": None})
        self._keep_queue()
        self.msgs.put(("log", f"In die Warteschlange gestellt: {job.out_name}. Zum Beginnen auf „Start“ klicken."))

    def _rate(self):
        """Tonspuren einer oder mehrerer Dateien bewerten, die beste zuerst."""
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(APP, "Bitte warten, bis der laufende Auftrag fertig ist.")
            return
        ps = filedialog.askopenfilenames(title="Dateien mit Ton wählen (mehrere mit Cmd oder Strg)", filetypes=MEDIA_TYPES, initialdir=self._initial_dir("de"))
        if not ps:
            return
        from . import quality as QL
        self.log_txt.insert("end", "\n=== Tonspuren bewerten ===\n")
        ff.CANCEL.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")

        def work():
            try:
                items = [(os.path.normpath(p), k) for p in ps for k in range(len(ff.probe(p)["audio"]))]
                text = "\n".join(QL.lines(QL.rate(items, lambda f, t="": self.msgs.put(("prog", dict(
                    overall=f, step_no=1, n_steps=1, step="Tonspuren bewerten", step_frac=f, detail=t, eta_step=None, eta_total=None), 1, 1)))))
                self.msgs.put(("log", text))
                self.msgs.put(("ui", lambda: messagebox.showinfo(APP, text, parent=self), threading.Event(), {}))
            except ff.Cancelled:
                self.msgs.put(("log", "Bewertung abgebrochen."))
            except Exception as e:      # noqa: BLE001
                self.msgs.put(("log", f"FEHLER beim Bewerten: {e}"))
                self.msgs.put(("ui", lambda e=e: messagebox.showerror(APP, str(e), parent=self), threading.Event(), {}))
            self.msgs.put(("done",))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _fit_subs(self):
        """Untertitel-Dateien am Sprechrhythmus eines Films ausrichten und prüfen."""
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(APP, "Bitte warten, bis der laufende Auftrag fertig ist.")
            return
        p = filedialog.askopenfilename(title="Film wählen", filetypes=MEDIA_TYPES, initialdir=self._initial_dir("out"))
        ps = p and filedialog.askopenfilenames(title="Untertitel wählen (mehrere mit Cmd oder Strg)", filetypes=[("Untertitel (SRT)", "*.srt")], initialdir=os.path.dirname(p))
        if not ps:
            return
        from . import subcheck as SK
        self.log_txt.insert("end", "\n=== Untertitel anpassen ===\n")
        ff.CANCEL.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")

        def work():
            try:
                rs = SK.fit_files(os.path.normpath(p), [os.path.normpath(x) for x in ps], 0, lambda f, t="": self.msgs.put(("prog", dict(
                    overall=f, step_no=1, n_steps=1, step="Untertitel anpassen", step_frac=f, detail=t, eta_step=None, eta_total=None), 1, 1)))
                text = "\n\n".join("\n".join([r["name"], r["text"]] + (["Berichtigt gespeichert: " + os.path.basename(r["out"])] if r["out"] else []) + [f"– {x['title']}" for x in r["items"]]) for r in rs)
                self.msgs.put(("log", text))
                self.msgs.put(("ui", lambda: messagebox.showinfo(APP, text, parent=self), threading.Event(), {}))
            except ff.Cancelled:
                self.msgs.put(("log", "Abgebrochen."))
            except Exception as e:      # noqa: BLE001
                self.msgs.put(("log", f"FEHLER bei den Untertiteln: {e}"))
                self.msgs.put(("ui", lambda e=e: messagebox.showerror(APP, str(e), parent=self), threading.Event(), {}))
            self.msgs.put(("done",))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _compare(self):
        """Zwei fertige Fassungen vergleichen und den Bericht öffnen."""
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(APP, "Bitte warten, bis der laufende Auftrag fertig ist.")
            return
        ps = []
        for n in "AB":
            p = filedialog.askopenfilename(title=f"Fassung {n} wählen", filetypes=MEDIA_TYPES,
                                           initialdir=os.path.dirname(ps[0]) if ps else self._initial_dir("out"))
            if not p:
                return
            ps.append(os.path.normpath(p))
        if os.path.normcase(ps[0]) == os.path.normcase(ps[1]):
            messagebox.showinfo(APP, "Das ist zweimal dieselbe Datei.")
            return
        from . import compare as CP
        self.log_txt.insert("end", "\n=== Zwei Fassungen vergleichen ===\n")
        ff.CANCEL.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")

        def work():
            try:
                r = CP.compare(ps[0], ps[1], lambda m: self.msgs.put(("log", m)), lambda f, t="": self.msgs.put(("prog", dict(
                    overall=f, step_no=1, n_steps=1, step="Fassungen vergleichen", step_frac=f, detail=t, eta_step=None,
                    eta_total=None), 1, 1)))
                self.msgs.put(("ui", lambda: (messagebox.showinfo(APP, f"A: {r['names'][0]}\nB: {r['names'][1]}\n\n{r['summary']}",
                                                                  parent=self), open_path(r["report"])), threading.Event(), {}))
            except ff.Cancelled:
                self.msgs.put(("log", "Vergleich abgebrochen."))
            except Exception as e:      # noqa: BLE001
                self.msgs.put(("log", f"FEHLER beim Vergleich: {e}"))
                self.msgs.put(("ui", lambda e=e: messagebox.showerror(APP, str(e), parent=self), threading.Event(), {}))
            self.msgs.put(("done",))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _read_dvd(self, which, path):
        """Einen Titel einer DVD im Hintergrund in eine MKV auslesen und diese als Datei übernehmen."""
        from . import dvd
        if not dvd.is_dvd(path):
            messagebox.showwarning(APP, "Hier ist keine DVD. Bitte den Ordner wählen, in dem VIDEO_TS liegt, oder ein Abbild davon (ISO).")
            return
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(APP, "Bitte warten, bis der laufende Auftrag fertig ist.")
            return
        title = None
        ts = dvd.describe(path)
        if len(ts) > 1:
            d = TitleDialog(self, ts)
            if d.result is None:
                return
            title = d.result
        self.log_txt.insert("end", "\n=== DVD auslesen ===\n")
        ff.CANCEL.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")

        def prog(f):
            self.msgs.put(("prog", dict(overall=f, step_no=1, n_steps=1, step="DVD auslesen", step_frac=f, detail="",
                                        eta_step=None, eta_total=None), 1, 1))

        def work():
            try:
                out = dvd.convert(path, lambda m: self.msgs.put(("log", m)), prog, title=title)
                self.msgs.put(("ui", lambda: self._take(which, out), threading.Event(), {}))
            except ff.Cancelled:
                self.msgs.put(("log", "Auslesen abgebrochen."))
            except Exception as e:      # noqa: BLE001
                self.msgs.put(("log", f"FEHLER beim Auslesen der DVD: {e}"))
                self.msgs.put(("ui", lambda e=e: messagebox.showerror(APP, str(e), parent=self), threading.Event(), {}))
            self.msgs.put(("done",))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _take(self, which, p):
        self.last_dirs[which] = os.path.dirname(p)
        if which == "en":
            self.en_path.set(p)
            if not self.out_dir.get():
                self.out_dir.set(os.path.dirname(p))
            self._reset_mkv_meta()
            self._refresh_auto_name()
        elif which == "de":
            self.de_path.set(p)
            self._refresh_auto_name()
        else:
            self.video_path.set(p)
        self._probe(which, p)

    def _refresh_auto_name(self):
        """Dateinamen-Vorschlag neu bilden (Titel aus der anzupassenden Datei, Rest aus der Referenz) –
        nur solange der Nutzer den Namen nicht selbst geändert hat."""
        from .pipeline import default_name
        en = self.en_path.get().strip()
        if en and (not self.out_name.get() or self.out_name.get() == self._auto_name):
            self._auto_name = self._rules_name(self.release) or default_name(en, self._code(self.adj_lang), self.de_path.get().strip())
            self.out_name.set(self._auto_name)

    def _rules_name(self, opt, full=False):
        """Name nach den Release-Regeln, "" wenn ausgeschaltet oder noch nicht möglich. full: ganze Rückgabe von suggest."""
        from . import release as RL
        src = self._sub_source()
        if opt is None or not src or not src["video"]:
            return "" if not full else None
        r = RL.suggest(src["path"], self.de_path.get().strip(), src, opt, ref_track=max(0, self.en_track.current()),
                       ref_lang=self._code(self.ref_lang), adj_lang=self._code(self.adj_lang), keep_orig=self.keep_orig.get(),
                       tracks=self.tracks, mux=self.mux.get())
        return r if full else r["name"]

    def _pick_rules(self):
        if not self.en_info or not self.en_info["video"]:
            messagebox.showinfo(APP, "Bitte zuerst eine Referenz-Fassung mit Bild wählen.")
            return
        d = RulesDialog(self, dict(self.release_saved, **(self.release or {})), self.release is not None)
        if d.result is None:
            return
        self._set_release(d.result or None)
        if d.result:
            self.release_saved = {k: d.result[k] for k in ("group", "template")}
        self.out_name.set("")
        self._refresh_auto_name()
        self._save_settings()

    def _set_release(self, opt):
        self.release = opt
        self.rules_btn.config(text="Release-Regeln: an …" if opt else "Release-Regeln …")

    def _name_search(self):
        from . import namedialog as ND
        en = self.en_path.get().strip()
        if not en:
            messagebox.showinfo(APP, "Bitte zuerst die Referenz-Fassung wählen (Reiter 1).")
            return
        ch = {"stereo": 2, "5.1": 6, "7.1": 8, "mono": 1}.get(CHANNEL_CHOICES.get(self.channels.get()), 0)
        if not ch and self.de_info and self.de_info.get("audio"):
            try:
                ch = self.de_info["audio"][max(0, self.de_track.current())]["channels"]
            except (IndexError, KeyError):
                ch = 2
        others = [a.get("lang") for a in (self.en_info or {}).get("audio", [])] \
            if self.mux.get() and self.keep_orig.get() else []
        jobs = [{"key": j["iid"], "filename": os.path.basename(j["job"].en_path),
                 "adj_filename": os.path.basename(j["job"].de_path or ""),
                 "video_path": j["job"].video_path or j["job"].en_path}
                for j in self.jobs if j["status"] == "wartet"]
        ctx = dict(filename=os.path.basename(en), adj_filename=os.path.basename(self.de_path.get().strip()),
                   video_path=self.video_path.get().strip() or en,
                   fmt=self.fmt.get(), channels=ch, adj_lang=self._code(self.adj_lang), other_langs=others,
                   name=self.out_name.get(), tmdb_key=self.tmdb_key.get().strip(),
                   custom_tags=[t for t in self.custom_tags.get().split(",") if t.strip()],
                   settings=self.name_settings, jobs=jobs, ffprobe=ff.FFPROBE,
                   name_is_auto=self.out_name.get() == self._auto_name,
                   state=self.name_states.get((en, self.de_path.get().strip())))
        d = ND.NameDialog(self, ctx)
        self.wait_window(d)
        r = d.result
        if not r:
            return
        self.name_settings = r["settings"]
        if r.get("state"):          # beim nächsten Öffnen für dieselben Dateien wieder herstellen
            self.name_states[(en, self.de_path.get().strip())] = r["state"]
        if r["all"]:
            for key, name, title, ids in r["all"]:
                j = next((x for x in self.jobs if x["iid"] == key), None)
                if j is None:
                    continue
                j["job"].out_name, j["job"].mkv_title, j["job"].mkv_ids = name, title, tuple(ids)
                self.tree.item(key, values=(j["job"].label(), j["job"].fmt, j["status"]))
        else:
            self.out_name.set(r["name"])
            self.mkv_title.set(r["mkv_title"])
            self.mkv_ids = tuple(r["mkv_ids"])
            self._show_mkv_meta()
        self._save_settings()

    def _show_mkv_meta(self):
        parts = []
        if self.mkv_title.get().strip():
            parts.append(f"MKV-Titel: {self.mkv_title.get().strip()}")
        parts += [f"{k}: {v}" for k, v in self.mkv_ids]
        self.mkv_lbl.config(text="   ".join(parts))

    def _reset_mkv_meta(self):
        self.mkv_title.set("")
        self.mkv_ids = ()
        if hasattr(self, "mkv_lbl"):
            self._show_mkv_meta()

    def _pick_dir(self):
        p = filedialog.askdirectory(title="Zielordner wählen",
                                    initialdir=self.out_dir.get() if os.path.isdir(self.out_dir.get())
                                    else self._initial_dir("out"))
        if p:
            self.out_dir.set(os.path.normpath(p))
            self.last_dirs["out"] = os.path.normpath(p)

    def _probe(self, which, path):
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            info = ff.probe(path)
        except Exception as e:
            messagebox.showerror(APP, f"Datei kann nicht gelesen werden:\n{e}")
            return
        finally:
            self.config(cursor="")
        if which in ("en", "de") and not info["audio"]:
            messagebox.showerror(APP, "Diese Datei enthält keine Tonspur.")
            return
        if which == "en":
            self.en_info = info
            self._set_tracks(())
            self.shift.set("0")
            if self.release:            # Quelle, Titel usw. gehören zum vorigen Film
                self._set_release({k: self.release[k] for k in ("group", "template")})
            self._refresh_auto_name()
            self.en_track["values"] = [ff.describe_audio(a) for a in info["audio"]]
            pick = next((a["rel"] for a in info["audio"] if TR.lang_from_tag(a["lang"]) == self._code(self.ref_lang)), 0)
            self.en_track.current(pick)
        elif which == "de":
            self.de_info = info
            self.de_track["values"] = [ff.describe_audio(a) for a in info["audio"]]
            pick = next((a["rel"] for a in info["audio"] if TR.lang_from_tag(a["lang"]) == self._code(self.adj_lang)), 0)
            self.de_track.current(pick)
        else:
            self.vid_info = info
            self._set_tracks(())
        if which == "de":
            self.extra_tracks = []
            self._update_adj_subs()
        if which in ("en", "de") and not getattr(self, "_loading_project", False):
            self.project_file = ""
        self._update_subs()
        self._update_info()
        self._update_default_choices()

    def _update_info(self):
        t = []
        if self.en_info:
            t.append(f"Referenz: {ff.fmt_time(self.en_info['duration'])}"
                     + (" (mit Video)" if self.en_info["video"] else " (nur Ton)"))
        if self.de_info:
            t.append(f"Anzupassen: {ff.fmt_time(self.de_info['duration'])}")
        if self.en_info and self.de_info and self.en_info["duration"] and self.de_info["duration"]:
            diff = self.en_info["duration"] - self.de_info["duration"]
            t.append(f"Unterschied: {diff:+.3f} s")
        if self.extra_tracks:
            t.append(f"+ {len(self.extra_tracks)} weitere Spur(en)")
        if self.project_file:
            t.append(f"Projekt: {os.path.basename(self.project_file)} (Analyse wird übernommen)")
        self.src_info.config(text="     ".join(t))

    @staticmethod
    def _code(var):
        return next((c for n, c, *_x in TR.LANGS if n == var.get()), "en")

    def _langs_sel_changed(self):
        if self._code(self.ref_lang) == self._code(self.adj_lang):
            messagebox.showwarning(APP, "Referenz- und Zielsprache sind gleich – das ist nur sinnvoll, wenn "
                                        "zwei Fassungen derselben Sprache angeglichen werden sollen.")
        self._refresh_auto_name()
        self._langs_changed()
        self._update_default_choices()
        self._update_subs()

    def _set_tracks(self, tracks):
        self.tracks = tuple(tracks)
        self.tracks_btn.config(text=f"Eigene Auswahl: {len(self.tracks)} Spuren …" if self.tracks else "Spuren auswählen …")
        self.default_cb.config(state="disabled" if self.tracks else "readonly")

    def _pick_tracks(self):
        src = self._sub_source()
        if not src or not src["video"]:
            messagebox.showinfo(APP, "Bitte zuerst eine Referenz-Fassung mit Bild wählen.")
            return
        d = TracksDialog(self, src, self.tracks, self.keep_orig.get(), max(0, self.default_cb.current()))
        if d.result is not None:
            self._set_tracks(d.result)
            self._refresh_auto_name()

    def _update_default_choices(self):
        from .pipeline import track_title
        name = track_title(Job("", 0, "", 0, "", track_title=self.track_title.get(), ref_lang=self._code(self.ref_lang),
                               adj_lang=self._code(self.adj_lang), track_names=NAME_CHOICES.get(self.track_names.get(), "")))
        vals = [f"Neue Spur: {name}"]
        src = self._sub_source()
        if src and self.keep_orig.get():
            vals += [f"Original {ff.describe_audio(a)}" for a in src["audio"]]
        old = self.default_cb.current() if self.default_cb["values"] else 0
        self.default_cb["values"] = vals
        self.default_cb.current(old if 0 <= old < len(vals) else 0)

    def _sub_source(self):
        return self.vid_info if (self.video_path.get() and self.vid_info) else self.en_info

    def _update_subs(self):
        vals = ["Keine", AUTO_SUBS]
        src = self._sub_source()
        if src:
            vals += [f"Spur {ff.describe_sub(s)}" for s in src["subs"] if s["text"]]
        vals.append("Externe SRT-Datei …")
        self.subs_cb["values"] = vals
        if self.subs.get() not in vals or self.subs.get() in ("Keine", AUTO_SUBS):
            want = self._code(self.adj_lang)
            pref = next((v for v in vals if v.startswith("Spur #") and
                         TR.lang_from_tag(v.split(":")[1].split("–")[0].strip()) == want), None)
            if pref is None:   # keine deutsche Untertitelspur vorhanden -> selbst erstellen
                pref = AUTO_SUBS if SP.whisper_available() else "Keine"
            self.subs.set(pref)

    def _subs_changed(self):
        if self.subs.get().startswith("Externe"):
            p = filedialog.askopenfilename(title="Untertitel wählen", initialdir=self._initial_dir("subs"),
                                           filetypes=[("SRT-Untertitel", "*.srt"), ("Alle Dateien", "*.*")])
            if p:
                self.subs_file = os.path.normpath(p)
                self.last_dirs["subs"] = os.path.dirname(self.subs_file)
                vals = list(self.subs_cb["values"])
                label = f"Datei: {os.path.basename(p)}"
                vals = [v for v in vals if not v.startswith("Datei:")]
                vals.insert(-1, label)
                self.subs_cb["values"] = vals
                self.subs.set(label)
            else:
                self.subs.set("Keine")

    def _fmt_changed(self):
        name = self.fmt.get()
        choices = ["Automatisch"]
        if name in O.FORMATS:
            choices += O.FORMATS[name].get("choices", [])
        self.br_cb["values"] = choices
        if self.bitrate.get() not in choices:
            self.bitrate.set("Automatisch")

    # ------------------------------------------------------------- Aufträge
    def _make_job(self, override=None):
        if override:
            return self._job_from_settings(**override)
        # von Hand eingetippte/eingefügte Pfade einlesen
        for which, var, info in (("en", self.en_path, self.en_info), ("de", self.de_path, self.de_info)):
            p = var.get().strip().strip('"')
            if p and (os.path.isdir(p) or os.path.isfile(p) and p.lower().endswith((".iso", ".img"))):
                self._read_dvd(which, os.path.normpath(p))
                return None
            if p and os.path.isfile(p) and (not info or os.path.normcase(info["path"]) != os.path.normcase(p)):
                var.set(os.path.normpath(p))
                self._probe(which, os.path.normpath(p))
        if not self.en_info or not self.en_path.get():
            messagebox.showwarning(APP, "Bitte zuerst die Referenz-Fassung wählen.")
            return None
        if not self.de_info or not self.de_path.get():
            messagebox.showwarning(APP, "Bitte die anzupassende Fassung wählen.")
            return None
        if os.path.normcase(self.en_path.get()) == os.path.normcase(self.de_path.get()) and \
                self.en_track.current() == self.de_track.current():
            messagebox.showwarning(APP, "Referenz- und anzupassende Spur sind identisch.")
            return None
        if self.fmt.get() not in O.FORMAT_NAMES:
            d = FormatDialog(self, self.fmt.get())
            if not d.result:
                return None
            self.fmt.set(d.result)
            self._fmt_changed()
        if not self._probe_second():
            return None
        from .pipeline import safe_name
        if self.out_name.get().strip() and not safe_name(self.out_name.get()):
            messagebox.showwarning(APP, "Der Dateiname ist ungültig.")
            return None
        return self._job_from_settings(
            en_path=self.en_path.get(), en_track=max(0, self.en_track.current()), de_path=self.de_path.get(),
            de_track=max(0, self.de_track.current()), out_name=self.out_name.get(),
            out_dir=self.out_dir.get() or os.path.dirname(self.en_path.get()),
            extra_tracks=tuple(self.extra_tracks), project_file=self.project_file,
            adj_subs=self.adj_subs.get(), video_path=self.video_path.get(),
            tracks=self.tracks if self.mux.get() else (), mkv_rules=self.mux.get(),
            de2=(self.de2_info["path"], max(0, self.de2_track.current())) if self.de2_info else ("", 0),
            mkv_title=self.mkv_title.get().strip(), mkv_ids=self.mkv_ids)

    def _job_from_settings(self, en_path, en_track, de_path, de_track, out_name, out_dir, extra_tracks=(),
                           project_file="", adj_subs="Keine", video_path="", mkv_title="", mkv_ids=(), de2=("", 0), tracks=(), mkv_rules=False):
        out = out_dir
        sub = self.subs.get()
        subs_mode, subs_track, subs_file = "none", 0, ""
        if sub == AUTO_SUBS:
            subs_mode = "auto"

        elif sub.startswith("Spur #"):
            subs_mode, subs_track = "track", int(sub.split("#")[1].split(":")[0])
        elif sub.startswith("Datei:"):
            subs_mode, subs_file = "file", self.subs_file
        try:
            shift = float(self.shift.get().replace(",", ".") or 0)
            if not abs(shift) <= 2000:
                raise ValueError
            extra, xf, ms = float(self.extra_db.get()), float(self.xfade.get()), float(self.maxshift.get())
            ext = float(self.speech_ext.get())
        except (tk.TclError, ValueError):
            messagebox.showwarning(APP, "Bitte gültige Zahlen bei den Optionen eingeben.")
            return None
        adj_mode, adj_track, adj_file = "none", 0, ""
        if adj_subs.startswith("Spur #"):
            adj_mode, adj_track = "track", int(adj_subs.split("#")[1].split(":")[0])
        elif adj_subs.startswith("Datei:"):
            adj_mode, adj_file = "file", self.adj_subs_file
        return Job(en_path=en_path, en_track=en_track, de_path=de_path, de_track=de_track, out_dir=out,
                   fmt=self.fmt.get(), bitrate="" if self.bitrate.get() == "Automatisch" else self.bitrate.get(),
                   channels=CHANNEL_CHOICES[self.channels.get()], sample_rate=SR_CHOICES[self.srate.get()],
                   loudness=self.loud.get(), match_sound=self.match_sound.get(), extra_gain_db=extra, boost=BOOST_CHOICES.get(self.boost.get(), ""),
                   restore=RESTORE_CHOICES.get(self.restore.get(), ""), dynamics=DYNAMICS_CHOICES.get(self.dynamics.get(), ""), declip=self.declip.get(),
                   de2_better=self.de2_better.get(), dialog_check=self.dialog_check.get(),
                   de2_path=de2[0], de2_track=de2[1], de_more=tuple(self.de_more) if de2[0] else (), tracks=tuple(tracks), shift_ms=shift,
                   release=dict(self.release) if self.release and mkv_rules else None, tempo_auto=self.tempo.get(),
                   keep_pitch=self.keep_pitch.get(), mux_mkv=self.mux.get(), container=CONTAINERS.get(self.container.get(), "mkv"), film_folder=self.film_folder.get(), checksum=self.checksum.get(), manifest=self.manifest.get(), azimuth=self.azimuth.get(), dub_subs=self.dub_subs.get(), channel_map=CHANNEL_MAPS.get(self.channel_map.get(), ""), trim=self.trim.get(), gentle=self.gentle.get(),
                   keep_langs=",".join(x for x in self.keep_langs.get().replace(" ", "").lower().split(",") if x in TR.BY_CODE), video_path=video_path,
                   keep_orig=self.keep_orig.get(), default_audio=max(0, self.default_cb.current()),
                   out_name=out_name, track_title=self.track_title.get().strip(),
                   track_names=NAME_CHOICES.get(self.track_names.get(), ""),
                   ref_lang=self._code(self.ref_lang), adj_lang=self._code(self.adj_lang),
                   subs_mode=subs_mode, subs_langs=tuple(self.subs_langs), deepl_key=self.deepl_key.get().strip(),
                   speech_cuts=self.speech_cuts.get(), speech_ext_s=ext,
                   whisper_model=SP.MODELS.get(self.wmodel.get(), "small"),
                   whisper_device=SP.DEVICES.get(self.wdevice.get(), "auto"), debug=self.debug.get(),
                   subs_track=subs_track, subs_file=subs_file, chapters=self.chapters.get(),
                   previews=self.previews.get(), xfade_ms=xf, maxshift_min=ms, review=self.review_var.get(),
                   allow_reorder=self.reorder.get(), detect_errors=self.detect_err.get(),
                   video_match=self.video_match.get(), video_hw=self.video_hw.get(),
                   sensitivity=SENS_MODES.get(self.sensitivity.get(), "normal"),
                   err_mode=ERR_MODES[self.err_mode.get()], extra_tracks=tuple(extra_tracks),
                   project_file=project_file, adj_subs_mode=adj_mode, adj_subs_track=adj_track,
                   adj_subs_file=adj_file, mkv_title=mkv_title, mkv_ids=tuple(mkv_ids))

    def _keep_queue(self):
        """Unfertige Aufträge für den nächsten Start merken."""
        from . import store as ST
        ST.save_queue("fenster", [(j["job"], j.get("started")) for j in self.jobs if j["status"] in ("wartet", "läuft")])

    def _restore_queue(self):
        """Aufträge vom letzten Mal wieder anbieten; sie starten erst mit dem Startknopf."""
        from . import store as ST
        old = ST.load_queue("fenster", deepl_key=self.deepl_key.get().strip())
        if not old:
            return
        n = len(old)
        if messagebox.askyesno(APP, ("Ein Auftrag ist" if n == 1 else f"{n} Aufträge sind") + " vom letzten Mal übrig:\n\n" + "\n".join(
                "• " + j.label() for j in old[:8]) + ("\n…" if n > 8 else "") + "\n\nWieder in die Warteschlange stellen?", parent=self):
            for job in old:
                iid = self.tree.insert("", "end", values=(job.label(), job.fmt, "wartet"))
                self.jobs.append({"job": job, "iid": iid, "status": "wartet", "result": None})
        self._keep_queue()

    def _history(self):
        """Verlauf fertiger Filme (gemeinsam mit der Browser-Version)."""
        from . import store as ST
        d = tk.Toplevel(self)
        d.title("Verlauf")
        d.transient(self)
        d.geometry("980x460")
        tv = ttk.Treeview(d, columns=("time", "light", "adj"), selectmode="browse")
        for c, t, w in (("#0", "Film", 430), ("time", "Fertig am", 140), ("light", "Ergebnis", 110), ("adj", "Ton aus", 260)):
            tv.heading(c, text=t)
            tv.column(c, width=w)
        items = {}

        def fill():
            tv.delete(*tv.get_children())
            items.clear()
            for x in ST.history():
                items[x["id"]] = x
                tv.insert("", "end", iid=x["id"], text=os.path.basename(x["output"]) + ("" if x["there"] else "  (nicht mehr da)"), values=(
                    time.strftime("%d.%m.%Y %H:%M", time.localtime(x["time"])), x["light"].upper(), x["adj"]))
        tv.pack(fill="both", expand=True, padx=10, pady=10)

        def act(fn, need):
            x = items.get((tv.selection() or ("",))[0])
            if x is None:
                messagebox.showinfo(APP, "Bitte zuerst einen Film auswählen.", parent=d)
            elif need and not x[need]:
                messagebox.showinfo(APP, "Diese Datei gibt es nicht mehr.", parent=d)
            else:
                fn(x)
        b = ttk.Frame(d, padding=(10, 0, 10, 10))
        b.pack(fill="x")
        for t, fn, need in (("Abspielen", lambda x: open_path(x["output"]), "there"), ("Ordner öffnen", lambda x: open_path(os.path.dirname(x["output"])), "there"),
                            ("Bericht", lambda x: open_path(x["report"]), "has_report"),
                            ("Als Projekt laden", lambda x: (d.destroy(), self._load_project(x["project"])), "has_project"),
                            ("Aus dem Verlauf entfernen", lambda x: (ST.drop_history(x["id"]), fill()), None)):
            ttk.Button(b, text=t, command=lambda fn=fn, need=need: act(fn, need)).pack(side="left", padx=(0, 6))
        ttk.Button(b, text="Schließen", command=d.destroy).pack(side="right")
        fill()
        return d, tv

    def _add_clip(self):
        """Kurzen Ausschnitt zur Probe rechnen, mit genau diesen Einstellungen."""
        from tkinter import simpledialog
        from . import clip as CL
        from .pipeline import default_name, safe_name
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(APP, "Es läuft gerade ein Auftrag. Der Testclip geht danach.")
            return
        if self.en_info and not self.en_info.get("video"):
            messagebox.showinfo(APP, "Für einen Testclip braucht die Referenz ein Bild.")
            return
        job = self._make_job()
        if not job:
            return
        while True:
            t = simpledialog.askstring(APP, "30 Sekunden zur Probe ab (Minuten:Sekunden, zum Beispiel 12:30).\nLeer: DubSplice wählt die Stelle.", parent=self)
            if t is None:
                return
            try:
                at = CL.parse(t)
                break
            except ValueError as e:
                messagebox.showwarning(APP, str(e), parent=self)
        self._add(CL.make(job, safe_name(job.out_name) or default_name(job.en_path, job.adj_lang, job.de_path), at))
        self._start(only=self.jobs[-1])     # nur den Clip, wartende ganze Filme starten nicht mit

    def _add(self, job=None):
        job = job or self._make_job()
        if not job:
            return False
        iid = self.tree.insert("", "end", values=(job.label(), job.fmt, "wartet"))
        self._save_settings()
        self.jobs.append({"job": job, "iid": iid, "status": "wartet", "result": None})
        self._save_settings()
        self._keep_queue()
        return True

    def _remove(self):
        for iid in self.tree.selection():
            j = next((j for j in self.jobs if j["iid"] == iid), None)
            if j and j["status"] == "läuft":
                continue
            self.tree.delete(iid)
            self.jobs = [x for x in self.jobs if x["iid"] != iid]
        self._keep_queue()

    def _selected(self):
        sel = self.tree.selection()
        if sel:
            return next((j for j in self.jobs if j["iid"] == sel[0]), None)
        done = [j for j in self.jobs if j["result"]]
        return done[-1] if done else None

    def _open_report(self):
        j = self._selected()
        if j and j["result"]:
            open_path(j["result"]["report"] or j["result"]["output"])       # ein Testclip hat keinen Bericht: gleich abspielen

    def _open_folder(self):
        j = self._selected()
        if j:
            open_path(j["job"].out_dir)

    # ------------------------------------------------------------- Ablauf
    def _start(self, only=None):
        if self.worker and self.worker.is_alive():
            return
        if not any(j["status"] == "wartet" for j in self.jobs):
            if not self._add():
                return
        ff.CANCEL.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.worker = threading.Thread(target=self._work, args=(only,), daemon=True)
        self.worker.start()

    def _pause(self):
        """Laufenden Auftrag anhalten oder weiterrechnen."""
        on = not ff.CANCEL.paused
        if on and not (self.worker and self.worker.is_alive()):
            return
        ff.CANCEL.pause(on)
        self.pause_btn.config(text="Weiterrechnen" if on else "Pause")

    def _shift(self, by):
        """Markierten wartenden Auftrag in der Reihenfolge verschieben."""
        sel = self.tree.selection()
        w = [j for j in self.jobs if j["status"] == "wartet"]
        j = next((j for j in w if sel and j["iid"] == sel[0]), None)
        k = w.index(j) + by if j else -1
        if j is None or not 0 <= k < len(w):
            return
        a, b = self.jobs.index(j), self.jobs.index(w[k])
        self.jobs[a], self.jobs[b] = self.jobs[b], self.jobs[a]
        for n, x in enumerate(self.jobs):
            self.tree.move(x["iid"], "", n)
        self._keep_queue()

    def _server(self):
        """Medienserver eintragen: nach jedem fertigen Film liest er seine Mediathek neu ein."""
        from . import library as LI, store as ST
        d = tk.Toplevel(self)
        d.title("Medienserver")
        d.transient(self)
        d.grab_set()
        f = ttk.Frame(d, padding=12)
        f.pack(fill="both", expand=True)
        names = {"Jellyfin": "jellyfin", "Emby": "emby", "Plex": "plex", "Eigene Adresse (Webhook)": "webhook"}
        kind, url, token = tk.StringVar(value="Jellyfin"), tk.StringVar(), tk.StringVar()
        ttk.Label(f, text="Nach jedem fertigen Film liest der Server seine Mediathek neu ein. Der Schlüssel bleibt auf diesem Rechner.\n"
                          "Eine eigene Adresse bekommt Dateiname, Ampel und Dauer als JSON.").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        cb = ttk.Combobox(f, textvariable=kind, values=list(names), state="readonly", width=30)
        for r, (t, w) in enumerate((("Server", cb), ("Adresse", ttk.Entry(f, textvariable=url, width=48)), ("Schlüssel (API-Key)", ttk.Entry(f, textvariable=token, show="•", width=48))), 1):
            ttk.Label(f, text=t).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 8))
            w.grid(row=r, column=1, sticky="w")
        say = ttk.Label(f, style="Hint.TLabel", wraplength=520)
        say.grid(row=4, column=0, columnspan=2, sticky="w", pady=8)
        old = lambda: next((x for x in ST.servers() if x["kind"] == names[kind.get()]), None)

        def fill(_e=None):
            x = old()
            url.set(x["url"] if x else "")
            token.set("")
            say.config(text="Eingetragen. Der Schlüssel ist gespeichert." if x else "Noch nicht eingetragen.")
        cb.bind("<<ComboboxSelected>>", fill)

        def save():
            x = dict(kind=names[kind.get()], url=url.get(), token=token.get() or (old() or {}).get("token", ""))
            try:
                if url.get().strip():
                    err = LI.notify(LI.check_server(x), LI.facts("Test", "grün", "Verbindungstest", 0), 5)
                    if err:
                        say.config(text=err)
                        return
                ST.save_server(x)
                fill()
            except ValueError as e:
                say.config(text=str(e))
        b = ttk.Frame(f)
        b.grid(row=5, column=0, columnspan=2, sticky="e")
        ttk.Button(b, text="Prüfen und speichern", command=save).pack(side="left", padx=4)
        ttk.Button(b, text="Schließen", command=d.destroy).pack(side="left")
        fill()

    def _stop(self):
        if messagebox.askyesno(APP, "Laufenden Auftrag abbrechen?"):
            ff.CANCEL.set()

    def _work(self, only=None):
        todo = [j for j in self.jobs if j["status"] == "wartet" and only in (None, j)]
        n_jobs = len(todo)
        done = 0
        while True:
            j = next((j for j in self.jobs if j["status"] == "wartet" and only in (None, j)), None)
            if j is None or ff.CANCEL.is_set():
                break
            if j not in todo:
                todo.append(j)
                n_jobs += 1
            if j["job"].detect_errors and not j.get("tv_asked"):
                ans = self._ui_call(lambda j=j: self._ask_tv(j))
                if ans is None:
                    self.msgs.put(("log", "Abgebrochen (Frage nach TV-Aufnahme)."))
                    break
                for x in self.jobs:      # gilt für alle wartenden Aufträge (ganze Staffel)
                    if x["status"] == "wartet" and x["job"].detect_errors and not x.get("tv_asked"):
                        x["job"].tv_recording = ans
                        x["tv_asked"] = True
                self.msgs.put(("log", "TV-Aufnahme: " + ("ja – Empfangsfehler werden gesucht." if ans else
                                                         "nein – kleine Versatzsprünge gelten als Schnittunterschiede.")))
            done += 1
            j["started"] = time.time()
            self.msgs.put(("status", j, "läuft"))
            self.msgs.put(("start", time.time()))
            self.msgs.put(("log", f"\n=== {j['job'].label()} ==="))
            try:
                from . import store as ST
                j["job"]._season = ST.season_ratio(j["job"])
                res = run_job(j["job"], lambda m: self.msgs.put(("log", m)),
                              lambda d, k=done, n=n_jobs: self.msgs.put(("prog", d, k, n)),
                              debug=lambda m: self.msgs.put(("dbg", m)),
                              ask=lambda q: self._ui_call(lambda: messagebox.askyesno(APP, q)),
                              review=lambda data: self._ui_call(lambda: self._review(data)))
                j["result"] = res
                ST.add_history(j["job"], res, time.time() - j["started"])
                col = (res.get("ampel") or ("", ""))[0]
                if not j["job"].clip:
                    ST.tell_servers(res["output"], *(res.get("ampel") or ("gelb", "")), time.time() - j["started"], lambda m: self.msgs.put(("log", m)))
                st = "fertig" + (f" – {col.upper()}" if col else "") + \
                    (f" ({len(res['warnings'])} Hinweise)" if res["warnings"] else "")
                self.msgs.put(("status", j, st))
            except ff.Cancelled:
                self.msgs.put(("status", j, "abgebrochen"))
                self.msgs.put(("log", "Abgebrochen."))
                break
            except Exception as e:
                self.msgs.put(("status", j, "Fehler"))
                self.msgs.put(("log", f"FEHLER: {e}\n{traceback.format_exc()}"))
                jj = j["job"]
                from .diagnose import explain
                x = explain(str(e))
                said = f"{x['title']}.\n\n{x['cause']}\n\nWas tun: {x['advice']}" if x else str(e)[-1500:]
                self.msgs.put(("ui", lambda jj=jj, said=said: messagebox.askyesno(
                    APP, f"Der Auftrag ist fehlgeschlagen.\n\n{said}\n\nFehlerbericht "
                         "erstellen?") and self._bugreport(jj), threading.Event(), {}))
        self.msgs.put(("notify",))
        self.msgs.put(("done",))

    def _ask_tv(self, j):
        """Nach dem Start einmal fragen: Ist die anzupassende Fassung eine TV-Aufnahme? True/False/None."""
        from .pipeline import guess_tv
        waiting = [x for x in self.jobs if x["status"] == "wartet" and x["job"].detect_errors and not x.get("tv_asked")]
        g, why = guess_tv(j["job"].de_path)
        hint = {True: "eher JA (TV-Aufnahme)", False: "eher NEIN (keine TV-Aufnahme)",
                None: "nicht sicher"}[g] + f" – {why}"
        more = f"\n\nDie Antwort gilt für alle {len(waiting)} wartenden Aufträge." if len(waiting) > 1 else ""
        self.deiconify()
        self.lift()
        return messagebox.askyesnocancel(
            f"{APP} – TV-Aufnahme?",
            "Ist die anzupassende Fassung eine TV-Aufnahme (z. B. mit dem Receiver aufgenommen)?\n\n"
            f"Datei: {os.path.basename(j['job'].de_path)}\n"
            f"Einschätzung von DubSplice: {hint}\n\n"
            "JA: Es werden Empfangsfehler gesucht (fehlende Millisekunden, Aussetzer, Knackser) und so "
            "behandelt, wie unter „Optionen“ eingestellt.\n"
            "NEIN (z. B. DVD, Blu-ray, WEB): Es gibt keine Empfangsfehler. Kleine Versatzsprünge werden als "
            "Schnittunterschiede behandelt – Fehlendes kommt aus der Referenz, nie Stille.\n\n"
            "Abbrechen: nicht starten." + more, parent=self)

    def _ui_call(self, fn):
        """Aus dem Arbeits-Thread: fn im Fenster-Thread ausführen und auf das Ergebnis warten."""
        ev, box = threading.Event(), {}
        self.msgs.put(("ui", fn, ev, box))
        ev.wait()
        if "err" in box:
            raise box["err"]
        return box.get("res")

    def _review(self, data):
        self.deiconify()
        self.lift()
        if data.get("ea") is not None:
            try:
                from .editor import run_editor
                return run_editor(self, data)
            except ff.Cancelled:
                raise
            except Exception as e:          # Notlösung: bisheriges Prüf-Fenster
                ff.dbg(f"[Kontrolle] neues Fenster nicht möglich: {e}")
                self.msgs.put(("log", f"Hinweis: Neues Kontrollfenster nicht möglich ({e}) – einfaches Prüf-Fenster."))
        from .review import run_review
        return run_review(self, data)

    def _poll(self):
        try:
            last_prog = None
            while True:
                m = self.msgs.get_nowait()
                if m[0] == "log":
                    tag = "warn" if m[1].startswith("Hinweis") else ("err" if m[1].startswith("FEHLER") else ())
                    self.log_txt.insert("end", m[1] + "\n", tag)
                    self.log_txt.see("end")
                elif m[0] == "dbg":
                    self.log_txt.insert("end", m[1] + "\n", "dbg")
                    if self.debug.get():
                        self.log_txt.see("end")
                elif m[0] == "ui":
                    _, fn, ev, box = m
                    self._need_user()
                    if last_prog:   # Fortschritt vor dem Dialog noch anzeigen
                        _, d, k, n = last_prog
                        self._prog = dict(d=d, k=k, n=n, t=time.time(), step_start=time.time(),
                                          job_start=(self._prog or {}).get("job_start", time.time()))
                        self._render_progress(time.time())
                        last_prog = None
                    try:
                        box["res"] = fn()
                    except Exception as e:
                        box["err"] = e
                    finally:
                        ev.set()
                elif m[0] == "notify":
                    self._notify_done()
                elif m[0] == "gpu":
                    n_gpu, txt = m[1]
                    self.gpu_lbl.config(text="  " + txt, style="Ok.TLabel" if n_gpu else "Hint.TLabel")
                elif m[0] == "start":
                    self._prog = None
                elif m[0] == "prog":
                    last_prog = m
                elif m[0] == "status":
                    m[1]["status"] = m[2]
                    self._keep_queue()
                    vals = list(self.tree.item(m[1]["iid"], "values"))
                    vals[2] = m[2]
                    self.tree.item(m[1]["iid"], values=vals)
                elif m[0] == "done":
                    last_prog = None
                    self._prog = None
                    self.start_btn.config(state="normal")
                    self.stop_btn.config(state="disabled")
                    self.status.config(text="Aktueller Schritt: –")
                    self.status_total.config(text="Gesamt: fertig.")
                    self.pbar["value"] = 0
                    self.pbar_total["value"] = 0
                    self.bell()
            # (unreachable)
        except queue.Empty:
            pass
        now = time.time()
        if last_prog:
            _, d, k, n = last_prog
            old = self._prog
            step_start = old["step_start"] if old and old["d"]["step_no"] == d["step_no"] and old["k"] == k \
                else now
            job_start = old["job_start"] if old and old["k"] == k else now
            self._prog = dict(d=d, k=k, n=n, t=now, step_start=step_start, job_start=job_start)
        if self._prog and self.worker and self.worker.is_alive():
            self._render_progress(now)
            if self.tray.visible:
                self.tray.set_title(f"{APP} – " + self.status_total.cget("text").replace("Gesamt: ", ""))
        elif self.tray.visible:
            self.tray.set_title(B.title())
        self.tray.poll()
        self.after(100, self._poll)

    @staticmethod
    def _fmt_dur(t):
        t = max(0, int(t))
        return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"

    def _remaining(self, eta, t_recv, frac, elapsed, now):
        """Restzeit läuft zwischen den Meldungen weiter herunter; ist sie abgelaufen, wird aus dem
        bisherigen Tempo neu geschätzt."""
        if eta is not None:
            rem = eta - (now - t_recv)
            if rem >= 1:
                return rem, False
        if frac > 0.02 and elapsed > 2:
            return elapsed * (1 - frac) / frac, True
        return None, False

    def _render_progress(self, now):
        p = self._prog
        d, k, n = p["d"], p["k"], p["n"]
        qfrac = ((k - 1) + d["overall"]) / max(1, n)
        self.pbar_total["value"] = int(qfrac * 1000)
        self.pbar["value"] = int(d["step_frac"] * 1000)
        el_job, el_step = now - p["job_start"], now - p["step_start"]

        def eta_txt(rem, est):
            if rem is None:
                return ""
            return f" – noch {'ungefähr ' if est else 'ca. '}{self._fmt_dur(rem)}"
        rt, et = self._remaining(d["eta_total"], p["t"], d["overall"], el_job, now)
        rs, es = self._remaining(d["eta_step"], p["t"], d["step_frac"], el_step, now)
        job_txt = f"Auftrag {k} von {n} – " if n > 1 else ""
        self.status_total.config(text=f"Gesamt: {job_txt}{d['overall'] * 100:.0f} % – läuft seit "
                                      f"{self._fmt_dur(el_job)}{eta_txt(rt, et)}")
        det = f" – {d['detail']}" if d.get("detail") else ""
        extra = ""
        if self.debug.get():
            extra = f"   [Schritt {d['step_frac']:.4f} · Gesamt {d['overall']:.4f} · letzte Meldung vor " \
                    f"{now - p['t']:.1f} s]"
        self.status.config(text=f"Schritt {d['step_no']} von {d['n_steps']}: {d['step']}{det} – "
                                f"{d['step_frac'] * 100:.0f} % – {self._fmt_dur(el_step)}{eta_txt(rs, es)}{extra}")

    def _debug_toggled(self):
        self.log_txt.tag_configure("dbg", elide=not self.debug.get())
        self.log_txt.see("end")

    def _save_log(self):
        p = filedialog.asksaveasfilename(title="Protokoll speichern", defaultextension=".log",
                                         initialdir=self._initial_dir("out"), initialfile="DubSplice_Protokoll.log",
                                         filetypes=[("Protokoll", "*.log *.txt"), ("Alle Dateien", "*.*")])
        if p:
            with open(p, "w", encoding="utf-8") as f:
                f.write(ff.anon(self.log_txt.get("1.0", "end")))   # inkl. ausgeblendeter Debug-Zeilen

    # ------------------------------------------------------------- Einstellungen
    def _settings_vars(self):
        return {"channels": self.channels, "srate": self.srate,
                "mux": self.mux, "container": self.container, "film_folder": self.film_folder, "checksum": self.checksum, "manifest": self.manifest, "azimuth": self.azimuth, "dub_subs": self.dub_subs, "trim": self.trim, "gentle": self.gentle, "keep_langs": self.keep_langs, "keep_orig": self.keep_orig, "track_title": self.track_title,
                "track_names": self.track_names, "boost": self.boost,
                "restore": self.restore, "dynamics": self.dynamics, "declip": self.declip, "de2_better": self.de2_better, "dialog_check": self.dialog_check,
                "loud": self.loud, "match_sound": self.match_sound, "extra_db": self.extra_db, "tempo": self.tempo, "keep_pitch": self.keep_pitch,
                "chapters": self.chapters, "previews": self.previews, "review": self.review_var, "xfade": self.xfade,
                "maxshift": self.maxshift, "speech_cuts": self.speech_cuts, "speech_ext": self.speech_ext,
                "wmodel": self.wmodel, "deepl_key": self.deepl_key, "wdevice": self.wdevice,
                "ref_lang": self.ref_lang, "adj_lang": self.adj_lang, "reorder": self.reorder,
                "detect_err": self.detect_err, "err_mode": self.err_mode,
                "video_match": self.video_match, "video_hw": self.video_hw,
                "sensitivity": self.sensitivity, "close_mode": self.close_mode, "theme_mode": self.theme_mode,
                "font_step": self.font_step, "debug": self.debug, "tmdb_key": self.tmdb_key,
                "custom_tags": self.custom_tags}

    def _save_settings(self):
        try:
            os.makedirs(os.path.dirname(settings_path()), exist_ok=True)
            data = {k: v.get() for k, v in self._settings_vars().items()}
            data["last_dirs"] = self.last_dirs
            data["subs_langs"] = self.subs_langs
            data["skip_version"] = self.skip_version
            data["py_warned"] = getattr(self, "py_warned", "")
            data["name_settings"] = getattr(self, "name_settings", {})
            data["release"] = dict(self.release_saved, on=self.release is not None)
            with open(settings_path(), "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1)
        except Exception as e:      # noqa: BLE001
            ff.dbg(f"[Hinweis] gui:1495 ignoriert: {e}")

    def _load_settings(self):
        try:
            with open(settings_path(), encoding="utf-8") as f:
                data = json.load(f)
            for k, v in self._settings_vars().items():
                if k in data:
                    v.set(data[k])
            self.last_dirs = dict(data.get("last_dirs") or {})
            self.subs_langs = list(data.get("subs_langs") or [])
            self.skip_version = str(data.get("skip_version") or "")
            self.py_warned = str(data.get("py_warned") or "")
            self.name_settings = dict(data.get("name_settings") or {})
            rl = dict(data.get("release") or {})
            on = rl.pop("on", False)
            self.release_saved = {k: str(rl.get(k) or "") for k in ("group", "template")}
            if on:
                self._set_release(dict(self.release_saved))
            self._langs_changed()
            self._debug_toggled()
            if self.err_mode.get() not in ERR_MODES:
                self.err_mode.set(list(ERR_MODES)[0])
            if self.track_names.get() not in NAME_CHOICES:
                self.track_names.set(list(NAME_CHOICES)[0])
            if self.restore.get() not in RESTORE_CHOICES:
                self.restore.set(list(RESTORE_CHOICES)[0])
            if self.dynamics.get() not in DYNAMICS_CHOICES:
                self.dynamics.set(list(DYNAMICS_CHOICES)[0])
            if self.boost.get() not in BOOST_CHOICES:
                self.boost.set(list(BOOST_CHOICES)[0])
            if self.channels.get() not in CHANNEL_CHOICES:
                self.channels.set(list(CHANNEL_CHOICES)[0])
            if self.wdevice.get() not in SP.DEVICES:
                self.wdevice.set(list(SP.DEVICES)[0])
            if self.theme_mode.get() not in TH.MODES:
                self.theme_mode.set("Hell")
            if self.close_mode.get() not in CLOSE_MODES:
                self.close_mode.set(list(CLOSE_MODES)[0])
            if self.wmodel.get() not in SP.MODELS:
                self.wmodel.set(list(SP.MODELS)[0])
            self._fmt_changed()
        except Exception as e:      # noqa: BLE001
            ff.dbg(f"[Hinweis] gui:1519 ignoriert: {e}")

    # ------------------------------------------------------------------ Darstellung
    def _set_theme(self):
        TH.apply(self, TH.MODES.get(self.theme_mode.get(), "light"))
        for w in self.winfo_children():
            if isinstance(w, tk.Toplevel):
                TH.title_bar(w)
        self._save_settings()

    def _font(self, d):
        self.font_step.set(TH.set_step(self, 0 if d == 0 else TH.step() + d))
        self._save_settings()
        return "break"

    def _fit_tree_rows(self):
        try:
            h = tkfont.nametofont("TkDefaultFont", root=self).metrics("linespace")
            ttk.Style(self).configure("Treeview", rowheight=h + 6)
        except Exception:       # noqa: BLE001
            pass

    # ------------------------------------------------------------------ Schließen / Infobereich
    def _close(self):
        """Klick auf X: je nach Einstellung verkleinern oder beenden (beim ersten Mal fragen)."""
        mode = CLOSE_MODES.get(self.close_mode.get(), "ask")
        if mode == "ask":
            mode = self._ask_close()
            if mode is None:
                return
            self.close_mode.set(next(k for k, v in CLOSE_MODES.items() if v == mode))
            self._save_settings()
        if mode == "taskbar":
            self.iconify()
        elif mode == "tray":
            self._to_tray()
        else:
            self._quit()

    def _ask_close(self):
        """Fragt einmal, was das X tun soll. Die Antwort wird gespeichert (änderbar unter Optionen)."""
        dlg = tk.Toplevel(self)
        dlg.title(APP)
        dlg.transient(self)
        dlg.resizable(False, False)
        box = {"v": None}
        fr = ttk.Frame(dlg, padding=16)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, text="Was soll beim Schließen passieren?", font="DSBig").pack(anchor="w")
        ttk.Label(fr, text="Deine Wahl wird gespeichert und gilt ab jetzt immer.\nÄndern kannst du sie jederzeit "
                           "unter „3. Optionen“, Zeile „Beim Schließen (X)“.", style="Hint.TLabel",
                  justify="left").pack(anchor="w", pady=(4, 12))

        def pick(v):
            box["v"] = v
            dlg.destroy()
        for txt, v in ((M.t("In die Taskleiste verkleinern"), "taskbar"),
                       ("In den Infobereich verkleinern (neben der Uhr)", "tray"),
                       ("DubSplice beenden", "quit")):
            if v == "tray" and not TRAY.available():
                continue
            ttk.Button(fr, text=txt, command=lambda v=v: pick(v)).pack(fill="x", pady=2)
        ttk.Button(fr, text="Abbrechen", command=dlg.destroy).pack(anchor="e", pady=(10, 0))
        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        dlg.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - dlg.winfo_reqwidth()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - dlg.winfo_reqheight()) // 3
        dlg.geometry(f"+{max(0, x)}+{max(0, y)}")
        dlg.grab_set()
        dlg.focus_set()
        self.wait_window(dlg)
        return box["v"]

    def _to_tray(self):
        if not self.tray.show():
            self.iconify()            # kein Infobereich möglich -> Taskleiste
            return
        self.withdraw()
        self.after(2000, self._tray_check)
        if not self._tray_hint:
            self._tray_hint = True
            self.tray.notify(APP, "DubSplice läuft im Infobereich weiter. Doppelklick auf das Symbol öffnet es wieder.")

    def _tray_check(self):
        """Sicherung: Ist kein Symbol im Infobereich erschienen, das Fenster nicht unerreichbar lassen."""
        if self.state() == "withdrawn" and not self.tray.ok():
            self.tray.hide()
            self.deiconify()
            self.iconify()
            self.msgs.put(("log", "Hinweis: Das Symbol im Infobereich konnte nicht angezeigt werden – "
                                  "DubSplice wurde stattdessen in die Taskleiste verkleinert."))

    def _restore(self):
        self.tray.hide()
        self.deiconify()
        self.lift()
        try:
            self.focus_force()
        except tk.TclError:
            pass

    def _hidden(self):
        try:
            return self.state() in ("withdrawn", "iconic")
        except tk.TclError:
            return False

    def _need_user(self):
        """Ein Dialog wartet (z. B. Kontrollfenster): Fenster zurückholen und Bescheid geben."""
        if not self._hidden():
            return
        in_tray = self.tray.visible
        if in_tray:
            self.tray.notify(APP, "DubSplice braucht eine Entscheidung von dir.")
        M.notify(APP, "DubSplice braucht eine Entscheidung von dir.")
        self._restore()
        B.flash_taskbar(self)

    def _notify_done(self):
        """Alle Aufträge durch: Windows-Meldung (Infobereich) bzw. Taskleiste blinken lassen."""
        sts = [j["status"] for j in self.jobs if j.get("status") not in (None, "wartet")]
        if not sts:
            return
        if len(sts) == 1:
            j = next(j for j in self.jobs if j.get("status") not in (None, "wartet"))
            from .pipeline import safe_name, default_name
            jb = j["job"]
            msg = f"{safe_name(jb.out_name) or default_name(jb.en_path, jb.adj_lang, jb.de_path)}: {sts[0]}"
        else:
            n_ok = sum(1 for x in sts if x.startswith("fertig"))
            msg = f"{n_ok} von {len(sts)} Aufträgen fertig."
            cols = [x.split("–")[1].split("(")[0].strip() for x in sts if x.startswith("fertig") and "–" in x]
            if cols:
                msg += " Ampel: " + ", ".join(f"{cols.count(c)}× {c}" for c in dict.fromkeys(cols))
        title = f"{APP} – fertig"
        if self.tray.visible:
            self.tray.notify(title, msg)
        else:
            try:
                focused = self.focus_displayof() is not None
            except tk.TclError:
                focused = False
            if self._hidden() or not focused:
                B.flash_taskbar(self)
                M.notify(title, msg)
                if self._hidden() and TRAY.available() and self.tray.show():   # kurz ein Symbol für die Meldung
                    self.tray.notify(title, msg)
                    self.after(12000, lambda: (self.state() != "withdrawn") and self.tray.hide())

    def _about(self):
        dlg = tk.Toplevel(self)
        dlg.title(f"Über {APP_FULL}")
        dlg.transient(self)
        dlg.resizable(False, False)
        fr = ttk.Frame(dlg, padding=18)
        fr.pack(fill="both", expand=True)
        try:
            self._about_img = tk.PhotoImage(master=dlg, file=B.res("icon_256.png")).subsample(2, 2)
            ttk.Label(fr, image=self._about_img).grid(row=0, column=0, rowspan=3, padx=(0, 18), sticky="n")
        except tk.TclError:
            pass
        ttk.Label(fr, text=APP_FULL, font="DSHuge").grid(row=0, column=1, sticky="w")
        ttk.Label(fr, text=f"Version {VERSION}", style="Hint.TLabel").grid(row=1, column=1, sticky="w")
        ttk.Label(fr, text="Passt Tonspuren automatisch an andere Schnittfassungen an.\n\n"
                           "Baut auf „DubSync by MoMoH“ von xXMoMoHXx auf.\n"
                           "Lizenz: GNU GPL v3 (siehe LICENSE)\n"
                           "Verwendete Fremdsoftware: siehe DRITTANBIETER.txt\n\n"
                           "„Name suchen“ nutzt TMDB, Wikipedia und TVmaze.\n"
                           "This product uses the TMDB API but is not endorsed or certified by TMDB.",
                  justify="left") \
            .grid(row=2, column=1, sticky="w", pady=(10, 0))
        bf = ttk.Frame(fr)
        bf.grid(row=3, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(bf, text="Projektseite auf GitHub",
                   command=lambda: webbrowser.open("https://github.com/Mrhexan/DubSplice")).pack(side="left", padx=4)
        ttk.Button(bf, text="OK", command=dlg.destroy).pack(side="left")
        dlg.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - dlg.winfo_reqwidth()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - dlg.winfo_reqheight()) // 3
        dlg.geometry(f"+{max(0, x)}+{max(0, y)}")
        dlg.grab_set()

    def _quit(self):
        if self.state() == "withdrawn":
            self._restore()
        if self.worker and self.worker.is_alive():
            if not messagebox.askyesno(APP, "Es läuft noch ein Auftrag. Trotzdem beenden?", parent=self):
                return
            self._keep_queue()          # der laufende Auftrag bleibt für das nächste Mal erhalten
            ff.CANCEL.set()
        self._save_settings()
        self.tray.hide()
        self.destroy()

def main():
    from .launcher import main as start
    start()


if __name__ == "__main__":
    main()
