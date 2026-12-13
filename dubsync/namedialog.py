"""Fenster „Name suchen …“ (Reiter 2. Ausgabe → Dateiname)."""
import os
import queue
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from . import branding as B
from . import namesearch as N
from . import theme as TH

KINDS = {"Automatisch": None, "Serie": "tv", "Film": "movie"}
SEPS = {"Punkt  (Titel.S01E01)": ".", "Leerzeichen  (Titel S01E01)": " ", "Unterstrich  (Titel_S01E01)": "_"}
NO_TITLE = "(Titel in der MKV nicht ändern)"
SRC_ORDER = ["TMDB", "Wikipedia DE", "Wikipedia EN", "TVmaze", "Dateiname"]


class NameDialog(tk.Toplevel):
    """ctx: filename, video_path, fmt, channels, adj_lang, other_langs, name, tmdb_key, custom_tags,
    settings (dict), jobs ([{"key", "filename", "video_path"}] – wartende Aufträge), ffprobe.
    Ergebnis in self.result: {"name", "mkv_title", "mkv_ids", "settings", "all": [(key, name, title, ids)]}."""

    def __init__(self, master, ctx):
        super().__init__(master)
        TH.init_fonts(self)
        self.title(B.title("Name suchen"))
        B.set_icon(self)
        if master.winfo_viewable():
            self.transient(master)
        self.ctx = ctx
        self.result = None
        self.q = queue.Queue()
        self.groups = N.all_tags(ctx.get("custom_tags") or ())
        st = ctx.get("settings") or {}
        self.parsed, self.p_ref, self.p_adj = N.merge_parsed(ctx.get("filename") or "",
                                                             ctx.get("adj_filename") or "", self.groups)
        self.cands = {}                 # Baum-iid → Candidate
        self.ep_rows = {}               # Baum-iid → (Candidate, Episode)
        self.loaded = {}                # Quelle → (Candidate, [Episode]) zuletzt geladene Serie
        self.best = {}                  # Quelle → Episode (passend zur aktuellen Datei)
        self.sel_cand = None
        self.num_opts = {}

        p = self.parsed
        self.v_query = tk.StringVar(value=p["title"])
        self.v_year = tk.StringVar(value=str(p["year"] or ""))
        self.v_kind = tk.StringVar(value="Automatisch" if p["code"] or p["year"] is None else "Film")
        self.v_title = tk.StringVar(value=p["title"])
        self.v_yr = tk.StringVar(value=str(p["year"] or ""))
        self.v_num = tk.StringVar()
        self.v_custom_num = tk.StringVar(value=p["code"])
        self.v_ep = tk.StringVar(value=p["ep_title"])
        self.v_group = tk.StringVar(value=p["group"] or st.get("group", ""))
        self.v_with_ep = tk.BooleanVar(value=st.get("with_ep", True))
        self.v_uml = tk.BooleanVar(value=st.get("umlauts", True))
        self.v_ybr = tk.BooleanVar(value=st.get("year_brackets", True))
        sep_lbl = next((k for k, v in SEPS.items() if v == st.get("sep", ".")), list(SEPS)[0])
        self.v_sep = tk.StringVar(value=sep_lbl)
        self.v_movie = tk.BooleanVar(value=bool(p["year"] and not p["code"]))
        self.v_mkv = tk.StringVar(value=NO_TITLE)
        self.ids = {}
        self.v_id = {k: tk.BooleanVar(value=st.get(f"id_{k}", True)) for k in ("IMDB", "TMDB", "TVDB")}
        self.tag_vars = {}
        self._build()
        self._prefill_tags()
        self._file_node()
        self._refresh_nums()
        for v in (self.v_title, self.v_yr, self.v_num, self.v_custom_num, self.v_ep, self.v_group, self.v_with_ep,
                  self.v_uml, self.v_ybr, self.v_sep, self.v_movie, self.v_mkv):
            v.trace_add("write", lambda *a: self._preview())
        self._preview()
        self.after(100, self._poll)
        self.geometry("1180x760")
        self.minsize(980, 620)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    # ------------------------------------------------------------------ Aufbau
    def _build(self):
        top = ttk.Frame(self, padding=(10, 10, 10, 4))
        top.pack(fill="x")
        ttk.Label(top, text="Suche:").pack(side="left")
        e = ttk.Entry(top, textvariable=self.v_query, width=40)
        e.pack(side="left", padx=4)
        e.bind("<Return>", lambda ev: self.search())
        ttk.Label(top, text="Jahr:").pack(side="left", padx=(8, 0))
        ttk.Entry(top, textvariable=self.v_year, width=6).pack(side="left", padx=4)
        ttk.Combobox(top, textvariable=self.v_kind, values=list(KINDS), state="readonly", width=12) \
            .pack(side="left", padx=4)
        ttk.Button(top, text="Suchen", command=self.search).pack(side="left", padx=4)
        ttk.Button(top, text="fernsehserien.de im Browser öffnen",
                   command=lambda: webbrowser.open(N.fernsehserien_url(self.v_query.get().strip()))) \
            .pack(side="left", padx=(12, 0))

        pw = ttk.PanedWindow(self, orient="horizontal")
        pw.pack(fill="both", expand=True, padx=10, pady=4)
        left = ttk.Frame(pw)
        right = ttk.Frame(pw)
        pw.add(left, weight=3)
        pw.add(right, weight=2)

        ttk.Label(left, text="Vorschläge (Doppelklick oder Auswahl übernimmt Titel/Folge):").pack(anchor="w")
        tf = ttk.Frame(left)
        tf.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tf, show="tree", selectmode="browse", height=12)
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_select())
        self.src_nodes = {}
        for s in SRC_ORDER:
            label = {"Dateiname": "Aus dem Dateinamen"}.get(s, s)
            self.src_nodes[s] = self.tree.insert("", "end", text=label, open=True)
        if not (self.ctx.get("tmdb_key") or "").strip():
            self.tree.insert(self.src_nodes["TMDB"], "end",
                             text="(kein TMDB-Schlüssel – kostenlos auf themoviedb.org, unter „3. Optionen“ eintragen)")

        f = ttk.LabelFrame(left, text=" Name ", padding=6)
        f.pack(fill="x", pady=(6, 0))
        f.columnconfigure(1, weight=1)
        f.columnconfigure(3, weight=1)
        ttk.Label(f, text="Titel:").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v_title).grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Label(f, text="Jahr:").grid(row=0, column=2, sticky="w")
        yf = ttk.Frame(f)
        yf.grid(row=0, column=3, sticky="w")
        ttk.Entry(yf, textvariable=self.v_yr, width=6).pack(side="left", padx=4)
        ttk.Checkbutton(yf, text="Film", variable=self.v_movie).pack(side="left", padx=4)
        ttk.Checkbutton(yf, text="Jahr in Klammern", variable=self.v_ybr).pack(side="left", padx=4)
        ttk.Label(f, text="Nummerierung:").grid(row=1, column=0, sticky="w", pady=(4, 0))
        nf = ttk.Frame(f)
        nf.grid(row=1, column=1, columnspan=3, sticky="ew", pady=(4, 0))
        self.num_cb = ttk.Combobox(nf, textvariable=self.v_num, state="readonly", width=44)
        self.num_cb.pack(side="left", padx=4)
        self.num_cb.bind("<<ComboboxSelected>>", lambda e: self._num_changed())
        self.num_entry = ttk.Entry(nf, textvariable=self.v_custom_num, width=14)
        self.num_entry.pack(side="left", padx=4)
        ttk.Label(f, text="Folgentitel:").grid(row=2, column=0, sticky="w", pady=(4, 0))
        ttk.Entry(f, textvariable=self.v_ep).grid(row=2, column=1, columnspan=2, sticky="ew", padx=4, pady=(4, 0))
        ttk.Checkbutton(f, text="in den Namen", variable=self.v_with_ep).grid(row=2, column=3, sticky="w",
                                                                              pady=(4, 0))
        ttk.Label(f, text="Gruppe:").grid(row=3, column=0, sticky="w", pady=(4, 0))
        gf = ttk.Frame(f)
        gf.grid(row=3, column=1, columnspan=3, sticky="ew", pady=(4, 0))
        ttk.Entry(gf, textvariable=self.v_group, width=16).pack(side="left", padx=4)
        ttk.Label(gf, text="Trenner:").pack(side="left", padx=(10, 0))
        ttk.Combobox(gf, textvariable=self.v_sep, values=list(SEPS), state="readonly", width=26) \
            .pack(side="left", padx=4)
        ttk.Checkbutton(gf, text="ä → ae", variable=self.v_uml).pack(side="left", padx=6)

        mf = ttk.LabelFrame(left, text=" In die MKV schreiben ", padding=6)
        mf.pack(fill="x", pady=(6, 0))
        mf.columnconfigure(1, weight=1)
        ttk.Label(mf, text="Titel:").grid(row=0, column=0, sticky="w")
        self.mkv_cb = ttk.Combobox(mf, textvariable=self.v_mkv, values=[NO_TITLE])
        self.mkv_cb.grid(row=0, column=1, sticky="ew", padx=4)
        idf = ttk.Frame(mf)
        idf.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(idf, text="Kennungen:").pack(side="left")
        self.id_cbs = {}
        for k, lbl in (("IMDB", "IMDb-ID"), ("TMDB", "TMDB-ID"), ("TVDB", "TVDB-ID")):
            c = ttk.Checkbutton(idf, text=lbl, variable=self.v_id[k], command=self._preview)
            c.pack(side="left", padx=6)
            self.id_cbs[k] = c
        self.ids_lbl = ttk.Label(idf, text="", style="Hint.TLabel")
        self.ids_lbl.pack(side="left", padx=8)

        # Kennzeichen
        ttk.Label(right, text="Kennzeichen (vorbelegt aus Datei und Dateiname, zum An-/Abwählen klicken):") \
            .pack(anchor="w")
        self.tag_nb = nb = ttk.Notebook(right)
        nb.pack(fill="both", expand=True)
        for g, tags in self.groups.items():
            fr = ttk.Frame(nb, padding=4)
            nb.add(fr, text=f" {g} ")
            cols = 5
            for i, t in enumerate(tags):
                v = tk.BooleanVar(value=False)
                self.tag_vars[t] = v
                # klassischer Umschalt-Knopf: zeigt „gewählt“ in jedem Windows-Stil zuverlässig farbig
                b = tk.Checkbutton(fr, text=t, variable=v, indicatoron=False, command=self._preview,
                                   relief="groove", offrelief="groove", overrelief="ridge", bd=1, padx=4, pady=2,
                                   font="TkDefaultFont")
                TH.register(b, bg="win", fg="fg", selectcolor="sel", activebackground="field",
                            activeforeground="fg", highlightbackground="win")
                b.grid(row=i // cols, column=i % cols, sticky="ew", padx=1, pady=1)
            for c in range(cols):
                fr.columnconfigure(c, weight=1)
        self.sel_lbl = ttk.Label(right, text="", style="Hint.TLabel", wraplength=420, justify="left")
        self.sel_lbl.pack(anchor="w", pady=(4, 0))

        bot = ttk.Frame(self, padding=(10, 4, 10, 10))
        bot.pack(fill="x")
        pv = ttk.Frame(bot)
        pv.pack(fill="x")
        ttk.Label(pv, text="Vorschau:").pack(side="left")
        self.pv_lbl = ttk.Label(pv, text="", font="TkHeadingFont")
        self.pv_lbl.pack(side="left", padx=6)
        bb = ttk.Frame(bot)
        bb.pack(fill="x", pady=(6, 0))
        ttk.Label(bb, text=N.SOURCE_NOTICE, style="Hint.TLabel", wraplength=620, justify="left") \
            .pack(side="left")
        ttk.Button(bb, text="Abbrechen", command=self.destroy).pack(side="right")
        self.all_btn = ttk.Button(bb, text="Für alle Folgen der Staffel", command=self.apply_all)
        self.all_btn.pack(side="right", padx=6)
        if len(self.ctx.get("jobs") or []) < 1:
            self.all_btn.state(["disabled"])
        ttk.Button(bb, text="Übernehmen", command=self.apply).pack(side="right")

    # ------------------------------------------------------------------ Vorbelegung
    def _prefill_tags(self):
        c = self.ctx
        found = set(self.parsed["tags"])
        vt = []
        if c.get("video_path") and os.path.exists(c["video_path"]):
            vt = N.probe_video_tags(c["video_path"], c.get("ffprobe") or "ffprobe")
        at = N.audio_tag(c.get("fmt"), c.get("channels"))
        lt = N.language_tags(c.get("adj_lang"), c.get("other_langs") or ())
        # aus dem Video: Auflösung/Codec/HDR ersetzen die Angaben des Dateinamens
        if vt:
            found = {t for t in found if t not in N.RES_TAGS | N.HDR_TAGS and
                     t not in ("H.264", "H.265", "x264", "x265", "AVC", "HEVC", "AV1", "VC-1", "MPEG-2",
                               "XviD", "DivX")}
            found |= set(vt)
        if at:   # neue Tonspur ist die Haupt-Spur
            found = {t for t in found if t not in self.groups.get("Ton", [])} | {at}
        if lt:
            found = {t for t in found if t not in ("GERMAN", "ENGLISH", "FRENCH", "SPANISH", "ITALIAN",
                                                   "JAPANESE", "DL", "ML", "MULTi")} | set(lt)
        for t in found:
            if t in self.tag_vars:
                self.tag_vars[t].set(True)
        self._prefill_info = (vt, at, lt)

    def _file_node(self):
        node = self.src_nodes["Dateiname"]
        rows = []
        if self.p_adj:
            rows.append(("Anzupassende Datei", self.p_adj))
        rows.append(("Referenz-Datei", self.p_ref))
        for lbl, p in rows:
            c = N.Candidate("Dateiname", p["title"], p["year"], "tv" if p["code"] else "movie",
                            extra={"parsed": p})
            iid = self.tree.insert(node, "end", text=f"{lbl}: {p['title'] or '(kein Titel erkannt)'}"
                                   + (f"  {p['code']}" if p["code"] else "")
                                   + (f" – {p['ep_title']}" if p["ep_title"] else ""))
            self.cands[iid] = c

    # ------------------------------------------------------------------ Suche
    def search(self):
        q = self.v_query.get().strip()
        if not q:
            return
        try:
            year = int(self.v_year.get()) if self.v_year.get().strip() else None
        except ValueError:
            year = None
        kind = KINDS.get(self.v_kind.get())
        for s in ("TMDB", "Wikipedia DE", "Wikipedia EN", "TVmaze"):
            for ch in self.tree.get_children(self.src_nodes[s]):
                self.cands.pop(ch, None)
                self.tree.delete(ch)
        key = (self.ctx.get("tmdb_key") or "").strip()
        jobs = []
        if key:
            jobs.append(("TMDB", lambda: N.tmdb_search(key, q, year, kind)))
        else:
            self.tree.insert(self.src_nodes["TMDB"], "end", text="(kein TMDB-Schlüssel – unter „3. Optionen“ eintragen)")
        jobs.append(("Wikipedia DE", lambda: N.wiki_search("de", q, kind)))
        jobs.append(("Wikipedia EN", lambda: N.wiki_search("en", q, kind)))
        if kind != "movie":
            jobs.append(("TVmaze", lambda: N.tvmaze_search(q)))
        for src, fn in jobs:
            wait = self.tree.insert(self.src_nodes[src], "end", text="… wird gesucht")
            threading.Thread(target=self._bg, args=(("found", src, wait), fn), daemon=True).start()

    def _bg(self, tag, fn):
        try:
            self.q.put((tag, fn(), None))
        except Exception as e:   # Netzfehler, falscher Schlüssel …
            self.q.put((tag, None, e))

    def _poll(self):
        try:
            while True:
                tag, res, err = self.q.get_nowait()
                self._on_result(tag, res, err)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(100, self._poll)

    @staticmethod
    def _err_text(err):
        t = str(err)
        if "401" in t:
            return "Schlüssel ungültig"
        if "403" in t:
            return "Zugriff verweigert"
        if "timed out" in t or "Timeout" in t:
            return "keine Antwort"
        return t[:80] or err.__class__.__name__

    def _on_result(self, tag, res, err):
        kind = tag[0]
        if kind == "found":
            _, src, wait = tag
            if self.tree.exists(wait):
                self.tree.delete(wait)
            node = self.src_nodes[src]
            if err is not None:
                self.tree.insert(node, "end", text=f"(Fehler: {self._err_text(err)})")
                return
            if not res:
                self.tree.insert(node, "end", text="(nichts gefunden)")
            for c in res or []:
                iid = self.tree.insert(node, "end", text=c.label())
                self.cands[iid] = c
        elif kind == "eps":
            _, iid, cand = tag
            for ch in self.tree.get_children(iid):
                self.ep_rows.pop(ch, None)
                self.tree.delete(ch)
            if err is not None:
                self.tree.insert(iid, "end", text=f"(Folgen nicht ladbar: {self._err_text(err)})")
                return
            cand.episodes = res or []
            self.loaded[cand.source] = (cand, cand.episodes)
            self._ids_from(cand)
            p = self.parsed
            hits = N.match_episode(cand.episodes, N.match_hint(p), p["season"], p["episode"], p["prefix"])
            if not cand.episodes:
                self.tree.insert(iid, "end", text="(keine Folgenliste gefunden)")
            for sc, ep in hits:
                r = self.tree.insert(iid, "end", text=f"→ {ep.code()}  {ep.title}"
                                     + (f"  ({ep.title_orig})" if ep.title_orig else "")
                                     + f"   [{int(min(sc, 1) * 100)} %]")
                self.ep_rows[r] = (cand, ep)
            r = self.tree.insert(iid, "end", text=f"… alle {len(cand.episodes)} Folgen anzeigen", tags=("all",))
            self.ep_rows[r] = (cand, None)
            self.tree.item(iid, open=True)
            if hits:
                self.best[cand.source] = hits[0][1]
            self._refresh_nums()
            if hits and self.sel_cand is cand:      # Folgentitel übernehmen, Nummerierung bleibt wie gewählt
                self.v_ep.set(hits[0][1].title or hits[0][1].title_orig)
        elif kind == "ids":
            _, cand = tag
            self._ids_from(cand)

    def _ids_from(self, cand):
        for k, v in cand.ids.items():
            if k in ("IMDB", "TMDB", "TVDB"):
                self.ids[k] = v
        self.ids_lbl.config(text="  ".join(f"{k}: {v}" for k, v in self.ids.items()))
        self._preview()

    # ------------------------------------------------------------------ Auswahl
    def _on_select(self):
        sel = self.tree.selection()
        if not sel:
            return
        iid = sel[0]
        if iid in self.cands:
            c = self.cands[iid]
            self.sel_cand = c
            self.ids = {}
            if c.title:
                self.v_title.set(c.title)
            self.v_yr.set(str(c.year or ""))
            self.v_movie.set(c.kind == "movie")
            self._ids_from(c)
            if c.source == "Dateiname":
                p = c.extra.get("parsed") or self.parsed
                self.v_ep.set(p["ep_title"])
                self.v_num.set(self._num_label("file_adj" if p is self.p_adj else "file"))
                self._num_changed()
                return
            if c.kind == "tv" and c.episodes is None:
                self.tree.insert(iid, "end", text="… Folgen werden geladen")
                self.tree.item(iid, open=True)
                threading.Thread(target=self._bg, args=(("eps", iid, c), lambda: self._load_eps(c)),
                                 daemon=True).start()
            elif c.kind == "movie" and c.source == "TMDB":
                key = self.ctx.get("tmdb_key")
                threading.Thread(target=self._bg, args=(("ids", c), lambda: N.tmdb_details(key, c)),
                                 daemon=True).start()
            elif c.episodes is not None and c.source in self.best:
                ep = self.best[c.source]
                self.v_ep.set(ep.title or ep.title_orig)
            self._preview()
        elif iid in self.ep_rows:
            cand, ep = self.ep_rows[iid]
            if ep is None:
                self._show_all(iid, cand)
                return
            self.sel_cand = cand
            self.best[cand.source] = ep
            self._refresh_nums()
            self._use_episode(cand, ep)

    def _load_eps(self, c):
        key = self.ctx.get("tmdb_key")
        if c.source == "TMDB":
            eps = N.tmdb_episodes(key, c)
            N.tmdb_details(key, c)
            return eps
        if c.source == "TVmaze":
            return N.tvmaze_episodes(c)
        if c.source.startswith("Wikipedia"):
            return N.wiki_episodes(c.source[-2:].lower(), c)
        return []

    def _show_all(self, iid, cand):
        parent = self.tree.parent(iid)
        self.tree.delete(iid)
        self.ep_rows.pop(iid, None)
        for ep in cand.episodes or []:
            r = self.tree.insert(parent, "end", text=f"   {ep.code()}  {ep.title}"
                                 + (f"  ({ep.title_orig})" if ep.title_orig else ""))
            self.ep_rows[r] = (cand, ep)

    def _use_episode(self, cand, ep):
        self.v_ep.set(ep.title or ep.title_orig)
        self.v_num.set(self._num_label(cand.source))
        self._num_changed()

    # ------------------------------------------------------------------ Nummerierung
    def _num_label(self, src):
        for lbl, (s, code) in self.num_opts.items():
            if s == src:
                return lbl
        return self.v_num.get()

    def _refresh_nums(self):
        p = self.parsed
        opts = {}
        if self.p_adj and self.p_adj["code"]:
            opts[f"Anzupassende Datei ({self.p_adj['code'].upper()})"] = ("file_adj", self.p_adj["code"].upper())
        if self.p_ref["code"]:
            opts[f"Referenz-Datei ({self.p_ref['code'].upper()})"] = ("file", self.p_ref["code"].upper())
        for s in SRC_ORDER:
            ep = self.best.get(s)
            if ep is not None:
                opts[f"{s} ({ep.code()})"] = (s, ep.code())
        opts["Eigene (rechts eintragen)"] = ("custom", None)
        opts["Keine Nummer (Film)"] = ("none", "")
        cur = self.num_opts.get(self.v_num.get(), (None,))[0]
        self.num_opts = opts
        self.num_cb.config(values=list(opts))
        lbl = next((k for k, v in opts.items() if v[0] == cur), None)
        if lbl is None:
            lbl = next(iter(opts)) if p["code"] else ("Keine Nummer (Film)" if self.v_movie.get()
                                                       else next(iter(opts)))
        self.v_num.set(lbl)
        self._num_changed()

    def _num_changed(self):
        kind, code = self.num_opts.get(self.v_num.get(), ("custom", None))
        if kind == "custom":
            self.num_entry.state(["!disabled"])
        else:
            self.num_entry.state(["disabled"])
            self.v_custom_num.set(code or "")
        self._preview()

    def _code(self):
        kind, code = self.num_opts.get(self.v_num.get(), ("custom", None))
        return (self.v_custom_num.get().strip() if kind == "custom" else code or "")

    # ------------------------------------------------------------------ Ergebnis
    def _tags(self):
        return [t for t, v in self.tag_vars.items() if v.get()]

    def _settings(self):
        return {"sep": SEPS.get(self.v_sep.get(), "."), "umlauts": self.v_uml.get(),
                "year_brackets": self.v_ybr.get(), "with_ep": self.v_with_ep.get(), "group": self.v_group.get(),
                **{f"id_{k}": v.get() for k, v in self.v_id.items()}}

    def _make_name(self, title=None, code=None, ep_title=None):
        st = self._settings()
        try:
            year = int(self.v_yr.get()) if self.v_yr.get().strip() else None
        except ValueError:
            year = None
        return N.build_name(self.v_title.get() if title is None else title, year,
                            self._code() if code is None else code,
                            self.v_ep.get() if ep_title is None else ep_title, self._tags(), self.v_group.get(),
                            st["sep"], st["umlauts"], st["year_brackets"], st["with_ep"], self.v_movie.get(),
                            self.groups)

    def _mkv_choices(self, code=None, ep_title=None):
        try:
            year = int(self.v_yr.get()) if self.v_yr.get().strip() else None
        except ValueError:
            year = None
        return N.mkv_title_choices(self.v_title.get(), year, self._code() if code is None else code,
                                   self.v_ep.get() if ep_title is None else ep_title, self.v_movie.get())

    def _sel_ids(self):
        return tuple((k, v) for k, v in self.ids.items() if self.v_id[k].get())

    def _preview(self):
        try:
            self.pv_lbl.config(text=self._make_name() + ".mkv")
            ch = self._mkv_choices()
            self.mkv_cb.config(values=[NO_TITLE] + ch)
            vt, at, lt = getattr(self, "_prefill_info", ([], None, []))
            self.sel_lbl.config(text="Gewählt: " + (" · ".join(N.order_tags(self._tags(), self.groups)) or "–")
                                + ("\nAus der Datei erkannt: " + ", ".join(vt + ([at] if at else []) + lt)
                                   if vt or at or lt else ""))
        except tk.TclError:
            pass

    def _mkv_title(self):
        t = self.v_mkv.get().strip()
        return "" if t == NO_TITLE else t

    def apply(self):
        name = self._make_name()
        if not name.strip(" .-_"):
            messagebox.showwarning("DubSync", "Bitte einen Titel eintragen.", parent=self)
            return
        self.result = {"name": name, "mkv_title": self._mkv_title(), "mkv_ids": self._sel_ids(),
                       "settings": self._settings(), "all": []}
        self.destroy()

    def apply_all(self):
        """Gleiche Einstellungen für alle wartenden Aufträge; jede Folge wird über ihren eigenen Dateinamen
        (zuerst Titel, dann Nummer) in der gewählten Folgenliste gesucht."""
        jobs = self.ctx.get("jobs") or []
        kind, _ = self.num_opts.get(self.v_num.get(), ("custom", None))
        src = self.sel_cand.source if self.sel_cand is not None else None
        lists = {s: eps for s, (c, eps) in self.loaded.items()}
        # Folgentitel aus der Quelle, in der die aktuelle Datei gefunden wurde (gewählte zuerst)
        title_src = next((s for s in [src] + SRC_ORDER if s in lists and s in self.best),
                         next((s for s in [src] + SRC_ORDER if s in lists), None))
        mkv_idx = None
        ch = self._mkv_choices()
        if self._mkv_title() in ch:
            mkv_idx = ch.index(self._mkv_title())
        rows, missing = [], 0
        for j in jobs:
            p, pr, pa = N.merge_parsed(j["filename"], j.get("adj_filename") or "", self.groups)
            ep_t, code = p["ep_title"], p["code"].upper() if p["code"] else ""
            if kind == "file" and pr["code"]:
                code = pr["code"].upper()
            elif kind == "file_adj" and pa and pa["code"]:
                code = pa["code"].upper()
            hit = None
            if title_src:
                h = N.match_episode(lists[title_src], N.match_hint(p), p["season"], p["episode"], p["prefix"])
                hit = h[0][1] if h else None
                if hit:
                    ep_t = hit.title or hit.title_orig
            if kind in lists:
                h = N.match_episode(lists[kind], hit.title_orig or hit.title if hit else N.match_hint(p),
                                    p["season"], p["episode"], p["prefix"])
                if not h and hit:
                    h = N.match_episode(lists[kind], hit.title, None, None)
                if h:
                    code = h[0][1].code()
            elif kind == "none":
                code = ""
            elif kind == "custom":
                code = code or self._code()
            found = hit is not None or not title_src
            if not found:
                missing += 1
            name = self._make_name(code=code, ep_title=ep_t)
            mt = ""
            if mkv_idx is not None:
                cc = self._mkv_choices(code, ep_t)
                mt = cc[min(mkv_idx, len(cc) - 1)]
            rows.append((j["key"], name, mt, self._sel_ids(), j["filename"], found))
        if not rows:
            return
        msg = "\n".join(f"{'✓' if ok else '?'} {os.path.basename(fn)}\n     → {nm}" for _, nm, _, _, fn, ok
                        in rows[:25])
        if len(rows) > 25:
            msg += f"\n… und {len(rows) - 25} weitere"
        if missing:
            msg += ("\n\n? = Folge nicht sicher gefunden (Titel/Nummer aus dem Dateinamen verwendet) – "
                    "bitte prüfen.")
        if not messagebox.askyesno("DubSync", f"Diese Namen für {len(rows)} wartende Aufträge setzen?\n\n{msg}",
                                   parent=self):
            return
        self.result = {"name": None, "mkv_title": None, "mkv_ids": (), "settings": self._settings(),
                       "all": [(k, nm, mt, ids) for k, nm, mt, ids, _, _ in rows]}
        self.destroy()
