"""„Mit DubSplice prüfen“ im Rechtsklick-Menü von Finder und Explorer. Gilt nur für das eigene Benutzerkonto und lässt sich spurlos entfernen."""
import os
import plistlib
import re
import shlex
import shutil
import sys

from . import branding as B, mac as M

NAME = "Mit DubSplice prüfen"
ENDS = (".mkv", ".mk3d", ".mp4", ".m4v", ".avi", ".mov", ".mpg", ".mpeg", ".ts", ".m2ts", ".trp", ".rec", ".vob", ".webm", ".wmv")
KEY = r"Software\Classes\SystemFileAssociations\%s\shell\DubSplice"


def possible():
    return M.MAC or os.name == "nt"


def command():
    """So startet DubSplice und prüft die angehängte Datei"""
    start = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "DubSplice.pyw")
    exe = sys.executable
    if os.name == "nt":                         # ohne schwarzes Fenster
        quiet = os.path.join(os.path.dirname(exe), "pythonw.exe")
        exe = quiet if os.path.exists(quiet) else exe
    return [exe, *([] if B.frozen() else [start]), "--check"]


def folder():
    return os.path.join(os.path.expanduser("~/Library/Services"), NAME + ".workflow")


def _workflow():
    """Schnellaktion für den Finder: (Info.plist, document.wflow)"""
    line = "(" + " ".join(shlex.quote(x) for x in command()) + ' "$1" </dev/null >/dev/null 2>&1 &)'
    ids = ["0F1C1D52-6B0A-4C5B-9C3B-6B1D5B7A0E0" + n for n in "123"]
    act = {"Class Name": "RunShellScriptAction", "ActionBundlePath": "/System/Library/Automator/Run Shell Script.action", "ActionName": "Run Shell Script",
           "ActionParameters": dict(CheckedForUserDefaultShell=True, COMMAND_STRING=line, inputMethod=1, shell="/bin/sh", source=""),
           "AMAccepts": dict(Container="List", Optional=True, Types=["com.apple.cocoa.string"]), "AMProvides": dict(Container="List", Types=["com.apple.cocoa.string"]),
           "AMActionVersion": "2.0.3", "AMApplication": ["Automator"],
           "AMParameterProperties": {k: {} for k in ("CheckedForUserDefaultShell", "COMMAND_STRING", "inputMethod", "shell", "source")},
           "BundleIdentifier": "com.apple.RunShellScript", "CFBundleVersion": "2.0.3", "CanShowSelectedItemsWhenRun": False, "CanShowWhenRun": True,
           "Category": ["AMCategoryUtilities"], "InputUUID": ids[0], "OutputUUID": ids[1], "UUID": ids[2], "Keywords": ["Shell"],
           "UnlocalizedApplications": ["Automator"], "arguments": {}, "isViewVisible": 1}
    kind, none = "com.apple.Automator.fileSystemObject.movie", "com.apple.Automator.nothing"
    meta = dict(applicationBundleIDsByPath={}, applicationPaths=[], inputTypeIdentifier=kind, outputTypeIdentifier=none, presentationMode=11, processesInput=False,
                serviceInputTypeIdentifier=kind, serviceOutputTypeIdentifier=none, serviceProcessesInput=False, systemImageName="NSActionTemplate",
                useAutomaticInputType=False, workflowTypeIdentifier="com.apple.Automator.servicesMenu")
    flow = dict(AMApplicationBuild="534", AMApplicationVersion="2.10", AMDocumentVersion="2", actions=[dict(action=act, isViewVisible=1)], connectors={}, workflowMetaData=meta)
    info = dict(NSServices=[dict(NSBackgroundColorName="background", NSIconName="NSActionTemplate", NSMenuItem=dict(default=NAME), NSMessage="runWorkflowAsService",
                                 NSRequiredContext=dict(NSApplicationIdentifier="com.apple.finder"), NSSendFileTypes=["public.movie", "org.matroska.mkv"])])
    return info, flow


def _windows(on):
    import winreg as R
    line = " ".join(f'"{x}"' if os.sep in x else x for x in command()) + ' "%1"'
    for e in ENDS:
        key = KEY % e
        if on:
            for k, text in ((key, NAME), (key + r"\command", line)):
                with R.CreateKey(R.HKEY_CURRENT_USER, k) as h:
                    R.SetValueEx(h, "", 0, R.REG_SZ, text)
            continue
        for k in (key + r"\command", key):
            try:
                R.DeleteKey(R.HKEY_CURRENT_USER, k)
            except FileNotFoundError:
                pass


def state():
    if M.MAC:
        return os.path.isdir(folder())
    if os.name != "nt":
        return False
    import winreg as R
    try:
        R.OpenKey(R.HKEY_CURRENT_USER, KEY % ENDS[0]).Close()
        return True
    except OSError:
        return False


def set_to(on):
    """Eintrag anlegen oder entfernen. OSError, wenn es nicht geht"""
    if os.name == "nt":
        return _windows(on)
    if not M.MAC:
        raise OSError("Diesen Eintrag gibt es nur für den Finder und den Windows-Explorer.")
    shutil.rmtree(folder(), ignore_errors=True)
    if on:
        to = os.path.join(folder(), "Contents")
        os.makedirs(to)
        for n, x in zip(("Info.plist", "document.wflow"), _workflow()):
            with open(os.path.join(to, n), "wb") as f:
                plistlib.dump(x, f)
    return None


def _entry():
    """Womit der vorhandene Eintrag startet: [Programm, Startdatei …]"""
    if os.name == "nt":
        import winreg as R
        line = R.QueryValue(R.HKEY_CURRENT_USER, KEY % ENDS[0] + r"\command")
        return re.findall(r'"([^"]+)"', line)
    with open(os.path.join(folder(), "Contents", "document.wflow"), "rb") as f:
        return shlex.split(plistlib.load(f)["actions"][0]["action"]["ActionParameters"]["COMMAND_STRING"].strip("()"))


def refresh():
    """Gibt es das eingetragene Programm nicht mehr, weil der Ordner umgezogen ist, gilt ab jetzt dieses hier"""
    try:
        if state() and not all(os.path.exists(x) for x in _entry() if os.path.isabs(x) and not x.startswith("/dev/")):
            set_to(True)
    except (OSError, ValueError, KeyError, IndexError, plistlib.InvalidFileException):
        pass
