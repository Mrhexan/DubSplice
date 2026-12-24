"""Darstellung: hell / dunkel / wie Windows und Schriftgröße (Strg + / Strg − / Strg 0).

- Hell: unter Windows der gewohnte Windows-Stil („vista“), sonst „clam“.
- Dunkel: „clam“ mit eigener dunkler Farbpalette (Layout bleibt gleich), unter Windows auch dunkle Titelleiste.
- Farben, die nicht über ttk-Stile laufen (Textfelder, Hinweistexte, Timeline), holt sich der Code mit c("name");
  register() merkt sich Widgets, damit sie beim Umschalten mitgefärbt werden.
- Schriften: alle benannten Tk-Schriften plus eigene (DSSmall, DSNormal, DSHead, DSBig, DSTitle, DSMono …) werden
  gemeinsam vergrößert/verkleinert.
"""
import os
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from . import mac as M

MODES = {"Hell": "light", "Dunkel": "dark", M.t("Wie Windows"): "system"}

PAL = {
    "light": dict(
        bg="#ffffff", win="#f0f0f0", fg="#1f1f1f", field="#ffffff", sel="#cce4ff", selfg="#000000",
        hint="#666666", hint2="#888888", accent="#1a4f9c", warn="#a05a00", err="#b00020", ok="#2e7d32",
        # Timeline
        ruler="#eeeeee", tick="#777777", ruler_txt="#333333", label="#444444", thumb="#e4e4e4",
        head="#111111", mark="#222222", frame="#000000", lane="#f4f4f4", lane_line="#dddddd",
        wave="#cfcfcf", tip="#fffbe0", tip_line="#999999", pale_en="#fbe3e3", pale_sil="#fdf3cf",
        border="#bbbbbb", seg_line="#ffffff", gain_line="#333333",
        log_dbg="#6a737d", log_warn="#b35900", log_err="#cf222e"),
    "dark": dict(
        bg="#1e1f24", win="#24262c", fg="#e6e6e6", field="#2b2d34", sel="#2f5fa8", selfg="#ffffff",
        hint="#9aa0aa", hint2="#8a8f99", accent="#7fb0ff", warn="#f0a050", err="#ff7b7b", ok="#6fd27a",
        ruler="#2a2c33", tick="#8a8f99", ruler_txt="#d0d3da", label="#c4c7ce", thumb="#33363d",
        head="#f0f0f0", mark="#e8e8e8", frame="#ffffff", lane="#26282e", lane_line="#3a3d45",
        wave="#4a4e58", tip="#3b3a2a", tip_line="#777777", pale_en="#4a2a2e", pale_sil="#4a4426",
        border="#444444", seg_line="#1e1f24", gain_line="#dddddd",
        log_dbg="#8b949e", log_warn="#f0a050", log_err="#ff7b7b"),
}

_mode = "light"          # tatsächlich aktiv (light/dark)
_reg = []                # (widget, {option: farbname})
_listeners = []
FONT_BASE = {}           # name -> Grundgröße
_FONTS = []              # eigene Schrift-Objekte festhalten (sonst löscht Python die Schrift wieder)
_step = 0
STEP_MIN, STEP_MAX = -3, 8


def c(name):
    return PAL[_mode].get(name, "#ff00ff")


def dark():
    return _mode == "dark"


def windows_dark():
    """Windows-Einstellung „App-Modus dunkel“ bzw. dunkles Erscheinungsbild von macOS."""
    if M.MAC:
        return M.system_dark()
    if os.name != "nt":
        return False
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        v, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
        return int(v) == 0
    except Exception:    # noqa: BLE001
        return False


def resolve(mode):
    if mode == "system":
        return "dark" if windows_dark() else "light"
    return "dark" if mode == "dark" else "light"


def register(widget, **opts):
    """Widget-Farben merken, z. B. register(lbl, foreground="hint"). Setzt sie auch gleich."""
    _reg.append((widget, opts))
    _paint(widget, opts)
    return widget


def on_change(fn):
    _listeners.append(fn)


def _paint(w, opts):
    try:
        w.configure(**{k: c(v) for k, v in opts.items()})
    except tk.TclError:
        pass


def style_text(t):
    """tk.Text / tk.Listbox an die Palette anpassen."""
    return register(t, background="field", foreground="fg", insertbackground="fg",
                    selectbackground="sel", selectforeground="selfg")


def title_bar(win):
    """Windows 10/11: dunkle bzw. helle Titelleiste."""
    if M.MAC:
        M.title_bar(win, dark())
        return
    if os.name != "nt":
        return
    try:
        import ctypes
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        val = ctypes.c_int(1 if dark() else 0)
        for attr in (20, 19):            # DWMWA_USE_IMMERSIVE_DARK_MODE (neu / alt)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break
    except Exception:    # noqa: BLE001
        pass


def apply(root, mode):
    """Darstellung setzen (mode: light/dark/system). Kann jederzeit erneut aufgerufen werden."""
    global _mode
    _mode = resolve(mode)
    p = PAL[_mode]
    st = ttk.Style(root)
    if _mode == "light":
        st.theme_use("vista" if os.name == "nt" and "vista" in st.theme_names() else "clam")
        if st.theme_use() == "clam":
            _clam(st, p, light=True)
    else:
        st.theme_use("clam")
        _clam(st, p, light=False)
    for k, v in (("Hint", "hint"), ("Warn", "warn"), ("Err", "err"), ("Ok", "ok"), ("Accent", "accent")):
        st.configure(f"{k}.TLabel", foreground=p[v])
    # klassische Tk-Widgets (Menüs, Listen in Auswahlfeldern, Dialoge)
    for pat, val in (("*Menu.background", p["win"]), ("*Menu.foreground", p["fg"]),
                     ("*Menu.activeBackground", p["sel"]), ("*Menu.activeForeground", p["selfg"]),
                     ("*TCombobox*Listbox.background", p["field"]), ("*TCombobox*Listbox.foreground", p["fg"]),
                     ("*TCombobox*Listbox.selectBackground", p["sel"]),
                     ("*TCombobox*Listbox.selectForeground", p["selfg"]),
                     ("*Text.background", p["field"]), ("*Text.foreground", p["fg"]),
                     ("*Toplevel.background", p["win"])):
        root.option_add(pat, val)
    try:
        root.configure(background=p["win"])
    except tk.TclError:
        pass
    for w, opts in list(_reg):
        try:
            if not w.winfo_exists():
                _reg.remove((w, opts))
                continue
        except tk.TclError:
            continue
        _paint(w, opts)
    for fn in list(_listeners):
        try:
            fn()
        except Exception:    # noqa: BLE001
            pass
    title_bar(root)


def _clam(st, p, light):
    bg, fg, field, sel = p["win"], p["fg"], p["field"], p["sel"]
    line = "#b8b8b8" if light else "#3d4049"
    btn = "#e6e6e6" if light else "#33363e"
    btn_hi = "#d8d8d8" if light else "#3e424b"
    st.configure(".", background=bg, foreground=fg, fieldbackground=field, bordercolor=line,
                 lightcolor=bg, darkcolor=bg, troughcolor=p["lane"], selectbackground=sel,
                 selectforeground=p["selfg"], insertcolor=fg, focuscolor=p["accent"])
    st.configure("TButton", background=btn, bordercolor=line, padding=(8, 3))
    st.map("TButton", background=[("pressed", sel), ("active", btn_hi), ("disabled", bg)],
           foreground=[("disabled", p["hint2"])])
    st.configure("TEntry", fieldbackground=field, foreground=fg, insertcolor=fg)
    st.map("TEntry", fieldbackground=[("readonly", bg), ("disabled", bg)])
    st.configure("TCombobox", fieldbackground=field, background=btn, foreground=fg, arrowcolor=fg)
    st.map("TCombobox", fieldbackground=[("readonly", field), ("disabled", bg)],
           foreground=[("disabled", p["hint2"])], selectbackground=[("readonly", field)],
           selectforeground=[("readonly", fg)])
    st.configure("TCheckbutton", background=bg, foreground=fg, indicatorbackground=field)
    st.map("TCheckbutton", background=[("active", bg)], indicatorbackground=[("selected", p["accent"])])
    st.configure("TRadiobutton", background=bg, foreground=fg, indicatorbackground=field)
    st.map("TRadiobutton", background=[("active", bg)], indicatorbackground=[("selected", p["accent"])])
    # Umschalt-Knöpfe (z. B. Kennzeichen bei „Name suchen“): gewählt = deutlich farbig
    st.configure("Tag.Toolbutton", padding=(4, 2), anchor="center")
    st.map("Tag.Toolbutton", background=[("selected", p["sel"]), ("active", p["field"])],
           foreground=[("selected", p["selfg"])], relief=[("selected", "sunken")])
    st.configure("TNotebook", background=bg, bordercolor=line)
    st.configure("TNotebook.Tab", background=btn, foreground=fg, padding=(10, 3))
    st.map("TNotebook.Tab", background=[("selected", bg)], expand=[("selected", (1, 1, 1, 0))])
    st.configure("TLabelframe", background=bg, bordercolor=line)
    st.configure("TLabelframe.Label", background=bg, foreground=fg)
    st.configure("Treeview", background=field, fieldbackground=field, foreground=fg, bordercolor=line)
    st.map("Treeview", background=[("selected", sel)], foreground=[("selected", p["selfg"])])
    st.configure("Treeview.Heading", background=btn, foreground=fg, bordercolor=line)
    st.map("Treeview.Heading", background=[("active", btn_hi)])
    st.configure("TProgressbar", background=p["accent"], troughcolor=p["lane"], bordercolor=line)
    st.configure("TScrollbar", background=btn, troughcolor=bg, arrowcolor=fg, bordercolor=line)
    st.configure("TScale", background=btn, troughcolor=p["lane"])
    st.configure("TSeparator", background=line)


# ---------------------------------------------------------------------------- Schriftgröße
def init_fonts(root):
    """Eigene benannte Schriften anlegen und Grundgrößen merken."""
    fam = "Segoe UI" if sys.platform == "win32" else M.FONT if M.MAC else "DejaVu Sans"
    mono = "Consolas" if sys.platform == "win32" else M.MONO if M.MAC else "DejaVu Sans Mono"
    own = dict(DSSmall=(fam, 8, "normal"), DSSmallBold=(fam, 8, "bold"), DSNormal=(fam, 9, "normal"),
               DSNormalBold=(fam, 9, "bold"), DSHead=(fam, 10, "bold"), DSBig=(fam, 11, "bold"),
               DSTitle=(fam, 13, "bold"), DSHuge=(fam, 16, "bold"), DSMono=(mono, 9, "normal"))
    for name, (f, size, w) in own.items():
        if name not in tkfont.names(root):
            _FONTS.append(tkfont.Font(root=root, name=name, family=f, size=M.pt(size), weight=w))
    for name in tkfont.names(root):
        if name not in FONT_BASE:
            try:
                FONT_BASE[name] = tkfont.nametofont(name, root=root).cget("size")
            except tk.TclError:
                pass
    set_step(root, _step)


def set_step(root, step):
    global _step
    _step = max(STEP_MIN, min(STEP_MAX, int(step)))
    for name, base in FONT_BASE.items():
        try:
            f = tkfont.nametofont(name, root=root)
        except tk.TclError:
            continue
        if base == 0:
            continue
        sign = -1 if base < 0 else 1             # negative Größe = Pixel
        size = abs(base)
        new = max(6, round(size * (1 + 0.1 * _step)))
        f.configure(size=sign * new)
    for fn in list(_listeners):
        try:
            fn()
        except Exception:    # noqa: BLE001
            pass
    return _step


def step():
    return _step


def scale():
    return 1 + 0.1 * _step
