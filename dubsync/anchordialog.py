"""Fenster „Satz zuordnen“ im Kontrollfenster der App: eine Stelle wählen, Vorschläge ansehen, den passenden nehmen (Logik: anchor.py)."""
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk

from . import anchor as AN, branding as B, ff, theme as TH

WHY = {"now": "wie jetzt", "speech": "gleicher Sprechrhythmus", "picture": "gleiches Bild", "meaning": "gleiche Bedeutung"}


def possible(data):
    """Geht Zuordnen in diesem Auftrag? Dafür braucht es das Bild der Referenz und den gelesenen Ton."""
    return bool(getattr(data.get("control"), "sound", None) and (data.get("frames") or {}).get("en_video"))


def sources(data):
    """(Bild der Referenz, Bild der anzupassenden Fassung oder None), nur beim ersten Mal geöffnet."""
    if data.get("_src") is None:
        f = data["frames"]
        data["_src"] = (AN.Source(f["en_video"], f.get("en_off", 0.0)),
                        AN.Source(f["de_video"], f.get("de_off", 0.0), f.get("ratio") or 1.0) if f.get("de_video") else None)
    return data["_src"]


def offset_at(segs, t):
    """Versatz des nächsten Stücks der anzupassenden Fassung."""
    s = min((s for s in segs if s["src"] == "de"), key=lambda s: max(s["a"] - t, t - s["b"], 0), default=None)
    return s["d"] if s else 0.0


def clock(t):
    return ff.fmt_time(max(0.0, t))


class AnchorDialog(tk.Toplevel):
    """take(a, b, d) wird aufgerufen, wenn ein Vorschlag genommen wird."""

    def __init__(self, master, data, segs, t, take, tmp):
        super().__init__(master)
        self.data, self.segs, self.take, self.tmp = data, segs, take, tmp
        self.dur, self.hold = data["res"]["E_dur"], data["control"]
        self.items, self.jobs, self.no, self.dead = [], queue.Queue(), 0, False
        self.title(B.title("Satz zuordnen"))
        B.set_icon(self)
        self.after(60, lambda: TH.title_bar(self))
        v = self.hold.voices
        a, b = AN.sentence(v[0], t, self.dur) if v else (max(0.0, t - 1.5), min(self.dur, t + 1.5))
        self.a, self.b = tk.DoubleVar(value=round(a, 2)), tk.DoubleVar(value=round(min(b, a + AN.LONGEST), 2))
        self.d = tk.DoubleVar(value=0.0)
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        self.after(80, self._poll)
        self.find()

    def _build(self):
        f = ttk.Frame(self, padding=14)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Diese Stelle der Referenz soll einen anderen Ton bekommen:").grid(row=0, column=0, columnspan=6, sticky="w")
        for k, (text, var) in enumerate((("von (s)", self.a), ("bis (s)", self.b))):
            ttk.Label(f, text=text).grid(row=1, column=2 * k, sticky="e", padx=(0, 4), pady=8)
            s = ttk.Spinbox(f, from_=0, to=self.dur, increment=0.1, format="%.2f", width=10, textvariable=var, command=self._range)
            s.grid(row=1, column=2 * k + 1, sticky="w")
            s.bind("<Return>", lambda e: self.find())
        self.when = ttk.Label(f, style="Hint.TLabel")
        self.when.grid(row=1, column=4, sticky="w", padx=8)
        ttk.Button(f, text="Neu suchen", command=self.find).grid(row=1, column=5, sticky="e")
        self.tree = ttk.Treeview(f, columns=("why", "off", "fit"), show="headings", height=7, selectmode="browse")
        for c, text, w in (("why", "Vorschlag", 230), ("off", "gegenüber jetzt", 150), ("fit", "Übereinstimmung", 150)):
            self.tree.heading(c, text=text)
            self.tree.column(c, width=w, anchor="w" if c == "why" else "center")
        self.tree.grid(row=2, column=0, columnspan=6, sticky="nsew", pady=(4, 8))
        self.tree.bind("<<TreeviewSelect>>", self._picked)
        self.tree.bind("<Double-1>", lambda e: self.show())
        g = ttk.Frame(f)
        g.grid(row=3, column=0, columnspan=6, sticky="w")
        ttk.Label(g, text="Fein verschieben (s, + ist später):").pack(side="left")
        ttk.Spinbox(g, from_=-AN.REACH, to=AN.REACH, increment=0.02, format="%.2f", width=8, textvariable=self.d).pack(side="left", padx=6)
        self.state = ttk.Label(f, style="Hint.TLabel", wraplength=560)
        self.state.grid(row=4, column=0, columnspan=6, sticky="w", pady=8)
        h = ttk.Frame(f)
        h.grid(row=5, column=0, columnspan=6, sticky="e")
        self.look = ttk.Button(h, text="Ansehen", command=self.show)
        self.look.pack(side="left", padx=4)
        ttk.Button(h, text="Diese Stelle nehmen", command=self.use).pack(side="left", padx=4)
        ttk.Button(h, text="Schließen", command=self.close).pack(side="left", padx=4)
        f.columnconfigure(5, weight=1)
        f.rowconfigure(2, weight=1)
        self._range()

    # ---------------------------------------------------------------- Angaben
    def span(self):
        """(von, bis) oder None mit einem Hinweis im Fenster."""
        try:
            a, b = float(self.a.get()), float(self.b.get())
        except (tk.TclError, ValueError):
            a, b = 0.0, 0.0
        if not (0 <= a < b <= self.dur and 0.3 <= b - a <= AN.LONGEST):
            self.state.config(text=f"Die Stelle muss im Film liegen und zwischen 0,3 und {AN.LONGEST:.0f} Sekunden lang sein.")
            return None
        return round(a, 3), round(b, 3)

    def _range(self):
        try:
            self.when.config(text=f"{clock(self.a.get())} bis {clock(self.b.get())}")
        except (tk.TclError, ValueError):
            pass

    def _picked(self, _e=None):
        self.d.set(0.0)

    def offset(self):
        """Gewählter Versatz oder None. Später heißt: Der Ton rückt nach hinten, der Versatz wird kleiner."""
        sel = self.tree.selection()
        if not sel:
            self.state.config(text="Wähle zuerst einen Vorschlag.")
            return None
        try:
            return self.items[int(sel[0])]["d"] - float(self.d.get())
        except (tk.TclError, ValueError):
            return None

    # ---------------------------------------------------------------- Rechnen im Hintergrund
    def _run(self, work, done):
        self.no += 1
        no = self.no

        def go():
            try:
                r, err = work(), None
            except Exception as e:      # noqa: BLE001 – Meldung statt Absturz
                r, err = None, str(e) or type(e).__name__
            self.jobs.put((no, done, r, err))
        threading.Thread(target=go, daemon=True).start()

    def _poll(self):
        if self.dead:
            return
        while not self.jobs.empty():
            no, done, r, err = self.jobs.get()
            if no != self.no:
                continue
            if err:
                self.state.config(text="Das hat nicht geklappt: " + err)
            else:
                done(r)
        self.after(80, self._poll)

    def find(self):
        s = self.span()
        if s is None:
            return
        self._range()
        a, b = s
        self.now = offset_at(self.segs, (a + b) / 2)
        self.state.config(text="Passende Stellen werden gesucht, auch nach der Bedeutung der Sätze. Das dauert einige Sekunden …")
        self.tree.delete(*self.tree.get_children())
        self._run(lambda: AN.suggest(*sources(self.data), self.hold.voices, self.hold.sound, a, b, self.now, self.data["res"]["G_dur"],
                                    (self.data["job"].ref_lang, self.data["job"].adj_lang) if self.data.get("job") else None), self._found)

    def _found(self, items):
        self.items = items
        for i, x in enumerate(items):
            gap = self.now - x["d"]
            self.tree.insert("", "end", iid=str(i), values=(WHY.get(x["why"], x["why"]) + (" und gleiche Bedeutung" if x.get("also") else ""), "–" if x["why"] == "now" else f"{abs(gap):.2f} s {'später' if gap > 0 else 'früher'}".replace(".", ","),
                                                            "" if x["score"] is None else f"{x['score'] * 100:.0f} %"))
        self.tree.selection_set("1" if len(items) > 1 else "0")
        self.state.config(text="„Ansehen“ zeigt das Bild der Referenz mit dem vorgeschlagenen Ton." if len(items) > 1 else
                          "Kein anderer Vorschlag gefunden. Du kannst den Ton von Hand verschieben.")

    def show(self):
        s, d = self.span(), self.offset()
        if s is None or d is None:
            return
        self.state.config(text="Vorschau wird erstellt …")

        def work():
            p = os.path.join(self.tmp, f"zuordnen_{self.no}.mp4")
            os.makedirs(self.tmp, exist_ok=True)
            data = AN.clip(sources(self.data)[0], self.hold.sound, self.segs, *s, d)
            with open(p, "wb") as f:
                f.write(data)
            return p

        def done(p):
            from .gui import open_path
            self.state.config(text="Die Vorschau öffnet sich im Videoplayer.")
            open_path(p)
        self._run(work, done)

    def use(self):
        s, d = self.span(), self.offset()
        if s is None or d is None:
            return
        if not (s[0] + d >= 0 and s[1] + d <= self.data["res"]["G_dur"]):
            self.state.config(text="Dort hat die andere Fassung keinen Ton mehr.")
            return
        self.take(*s, round(d, 4))
        self.close()

    def close(self):
        self.dead = True
        self.destroy()
