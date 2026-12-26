"""Sperre vor dem Veröffentlichen: keine Filme, keine Protokolle, nichts Persönliches.

Läuft aus tools/hooks bei jedem Commit und vor jedem Hochladen. Gesucht wird nach dem Namen des Benutzers an diesem Rechner (Anmeldename,
voller Name, globale Git-Angaben), nach Benutzerordnern und nach Zugangsdaten. Diese Wörter stehen nirgends im Projekt, sie werden hier abgefragt.
Weitere Wörter:  git config dubsplice.privat "Wort1, Wort2"

  pruefen.py index            was als Nächstes in den Commit kommt
  pruefen.py text DATEI       die Commit-Nachricht
  pruefen.py push REMOTE      alles, was hochgeladen würde (Zeilen von git auf der Standardeingabe)"""
import getpass
import os
import re
import subprocess
import sys

MEDIA = re.compile(r"\.(mk[vas]|mp4|m4[vab]|mov|avi|wmv|webm|flv|mpe?g|m2ts|mts|ts|vob|ifo|bup|iso|e?ac3|ec3|dts|thd|aac|mp[23]|flac|wav|opus|ogg|srt|"
                   r"ass|sub|idx|sup|nfo|torrent|log|bundle|pem|key)$|_(Debug|Bericht|Doctor)\.(html|log|txt)$|_Hoerproben/|\.dubsplice\.json$|\.dubsync\.json$|Fehlerbericht.*\.zip$|(^|/)(VIDEO_TS|BDMV)/", re.I)
SHOWN = {"website/auftrag.mp4", "website/auftrag_dunkel.mp4"}       # die Aufnahme der Oberfläche auf der Website, mit freien Filmen gemacht
MAX = 3_000_000         # Bytes: größer ist hier keine Programmdatei
ALWAYS = [("Benutzerordner", rb"(?:/Users/|/home/|[A-Z]:\\\\?Users\\\\?)(?!runner|name|user|benutzer|public|\.\.\.|<|%|\{)[A-Za-z0-9._-]{2,}"),
          ("Zugangsdaten", rb"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|-----BEGIN [A-Z ]*PRIVATE KEY|sk-[A-Za-z0-9_-]{24,}|AKIA[0-9A-Z]{16}")]


def git(*a, data=None):
    return subprocess.run(["git", *a], input=data, capture_output=True, check=True).stdout


def words():
    """Persönliche Wörter dieses Rechners."""
    raw = [getpass.getuser(), os.path.basename(os.path.expanduser("~"))]
    for cmd in (["id", "-F"], ["git", "config", "--global", "user.name"], ["git", "config", "--global", "user.email"], ["git", "config", "dubsplice.privat"]):
        try:
            raw.append(subprocess.run(cmd, capture_output=True, text=True, check=False).stdout)
        except OSError:
            pass
    out = set()
    for x in raw:
        for p in re.split(r"[,;\n]", x):
            p = p.strip()
            out |= {p} | set(p.split()) | ({p.split("@")[1]} if "@" in p else set())
    return sorted(w for w in out if len(w) >= 4 and w.lower() not in ("user", "root", "admin", "gmail.com", "mrhexan"))


def patterns():
    w = words()
    own = [("Persönlicher Name oder Adresse", b"|".join(re.escape(x.encode()) for x in w))] if w else []
    return [(n, re.compile(p, re.I if n.startswith("Pers") else 0)) for n, p in own + ALWAYS]


def look(where, data, pats):
    """Funde als Text. Der Fund selbst wird gekürzt genannt, damit er nicht in einem Protokoll landet."""
    out = []
    for name, p in pats:
        m = p.search(data)
        if m:
            out.append(f"{where}, Zeile {data.count(bytes([10]), 0, m.start()) + 1}: {name} ({m[0][:3].decode('utf-8', 'replace')}…)")
    return out


def blobs(items, pats):
    """items: [(Pfad, Objekt)]"""
    out = []
    for path, oid in items:
        if MEDIA.search(path) and path not in SHOWN:
            out.append(f"{path}: Film, Ton, Protokoll oder private Datei")
            continue
        out += look(f"Dateiname {path}", path.encode(), pats)
        size = int(git("cat-file", "-s", oid))
        if size > MAX:
            out.append(f"{path}: {size / 1e6:.1f} MB, zu groß für eine Programmdatei")
        else:
            out += look(path, git("cat-file", "blob", oid), pats)
    return out


def changed(*args):
    """Neue und geänderte Dateien aus git diff-index/diff-tree."""
    out = []
    parts = git(*args, "-r", "-z", "--no-renames", "--diff-filter=d").split(b"\0")
    i = 0
    while i + 1 < len(parts):
        f = parts[i].split()
        if len(f) >= 5 and parts[i].startswith(b":"):
            out.append((parts[i + 1].decode("utf-8", "replace"), f[3].decode()))
            i += 2
        else:
            i += 1
    return out


def main(argv):
    pats, bad = patterns(), []
    if argv[0] == "index":
        base = "HEAD" if subprocess.run(["git", "rev-parse", "-q", "--verify", "HEAD"], capture_output=True).returncode == 0 else \
            git("hash-object", "-t", "tree", "--stdin", data=b"").decode().strip()
        bad = blobs(changed("diff-index", "--cached", base), pats)
        for who in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
            bad += look("Autor des Commits", git("var", who), pats)
    elif argv[0] == "text":
        with open(argv[1], "rb") as f:
            bad = look("Commit-Nachricht", b"\n".join(x for x in f.read().split(b"\n") if not x.startswith(b"#")), pats)
    else:
        for line in sys.stdin.read().splitlines():
            _, new, _, old = line.split()
            if not new.strip("0"):
                continue                                    # ein Branch wird gelöscht
            for c in git("rev-list", new, "--not", f"--remotes={argv[1]}").decode().split():
                bad += [f"Commit {c[:7]}: {x}" for x in look("Autor oder Nachricht", git("log", "-1", "--format=%an %ae %cn %ce%n%B", c), pats)
                        + blobs(changed("diff-tree", "-m", "--root", "--no-commit-id", c), pats)]
    if bad:
        print("GESTOPPT, das soll nicht veröffentlicht werden:")
        for x in list(dict.fromkeys(bad))[:20]:
            print("  " + x)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
