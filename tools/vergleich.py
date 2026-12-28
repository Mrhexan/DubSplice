"""Alt gegen neu: rechnet bekannte Filme mit einem früheren Stand und mit dem jetzigen und meldet, was schlechter wurde.

    python tools/vergleich.py [STAND] [--films Teil,Teil] [--most 6]

    Mit --films kommt es auf den Namen an, gesucht wird dann auch im ganzen Verlauf.

STAND ist ein Commit, ohne Angabe der letzte. Der jetzige Stand ist der Ordner, wie er gerade ist, auch ohne Commit. Filme sind die aus dem Prüfsatz, sonst die
jüngsten aus dem Verlauf, deren Quellen noch da sind. Geschrieben werden nur Tonspuren in einen eigenen Ordner, und die verschwinden wieder. Der frühere Stand
wird je Film nur einmal gerechnet. Ergebnis 1, wenn ein Film schlechter wurde."""
import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
HOME = os.path.join(tempfile.gettempdir(), "dubsplice_vergleich")
MORE_ORIGINAL = 5.0         # s: so viel mehr Original darf laufen, bevor es als schlechter gilt


def films(words, most):
    """[(Name, Auftrag)]"""
    from dubsplice import proofset as PS, store as ST
    chosen, past = [x["project"] for x in PS.members()], [e["project"] for e in ST.history() if e["has_project"] and not e["clip"]]
    paths = chosen + past if words else chosen or past
    out, seen = [], set()
    for p in paths:
        try:
            with open(p, encoding="utf-8") as f:
                j = json.load(f)["job"]
        except (OSError, ValueError, KeyError):
            continue
        key = (j["en_path"], j["de_path"], j.get("de_track"))
        name = os.path.basename(p).split(".dubsplice")[0]
        if key in seen or words and not any(w.lower() in name.lower() for w in words) or not all(os.path.isfile(x) for x in key[:2]):
            continue
        seen.add(key)
        out.append((name, j))
    return out[:most]


def code_key(folder):
    """Kennung des Programmcodes: Gleicher Stand, gleiches Ergebnis"""
    h = hashlib.sha1()
    for p in sorted(glob.glob(os.path.join(folder, "dubsplice", "*.py"))):
        with open(p, "rb") as f:
            h.update(os.path.basename(p).encode() + f.read())
    return h.hexdigest()[:12]


def calculate(folder, name, j):
    """Film mit dem Programm aus folder rechnen, dict(segs, missing, late) oder None. Schon Gerechnetes wird wiederverwendet"""
    film = hashlib.sha1(json.dumps([j["en_path"], j["de_path"], j.get("en_track"), j.get("de_track")]).encode()).hexdigest()[:10]
    keep = os.path.join(HOME, "ergebnisse", f"{film}-{code_key(folder)}.json")
    if os.path.isfile(keep):
        with open(keep, encoding="utf-8") as f:
            return json.load(f)
    os.makedirs(os.path.dirname(keep), exist_ok=True)
    out = tempfile.mkdtemp(prefix="lauf_", dir=HOME)
    try:
        cmd = [sys.executable, "-m", "dubsplice", "--en", j["en_path"], "--en-track", str(j.get("en_track") or 0), "--de", j["de_path"], "--de-track", str(j.get("de_track") or 0), "--ref-lang", j.get("ref_lang") or "en",
               "--adj-lang", j.get("adj_lang") or "de", "--out", out, "--no-mkv", "--no-previews", "--no-grade", "--always-new", *(["--not-tv"] if not j.get("tv_recording", True) else [])]
        r = subprocess.run(cmd, cwd=folder, env={**os.environ, "APPDATA": os.path.join(HOME, "daten", film), "PYTHONIOENCODING": "utf-8"}, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        got = glob.glob(os.path.join(glob.escape(out), "*.dubsplice.json"))
        if r.returncode or not got:
            print(f"  {name}: nicht gerechnet. " + ((r.stderr or r.stdout).strip().splitlines() or [""])[-1][:200])
            return None
        with open(got[0], encoding="utf-8") as f:
            segs = json.load(f)["segs"]
        n = lambda pat: int(m[1]) if (m := re.search(pat, r.stdout)) else 0
        d = dict(segs=segs, missing=n(r"An (\d+) Stelle\(n\) fehlen Stimmen"), late=n(r"nachgeprüft: (\d+) Stelle\(n\) wirken versetzt"))
        with open(keep, "w", encoding="utf-8") as f:
            json.dump(d, f)
        return d
    finally:
        shutil.rmtree(out, ignore_errors=True)


def compare(a, b):
    """(Zeile mit Zahlen, Gründe, warum der neue Stand schlechter ist)"""
    from dubsplice import resultlist as RL
    orig = lambda d: sum(s["b"] - s["a"] for s in d["segs"] if s["src"] == "en")
    diff, x, y = RL.differ(a["segs"], b["segs"]), orig(a), orig(b)
    line = [f"{sum(r['b'] - r['a'] for r in diff):.0f} s", f"{len(a['segs']) - 1} → {len(b['segs']) - 1}", f"{x:.0f} → {y:.0f} s", f"{a['missing']} → {b['missing']}", f"{a['late']} → {b['late']}"]
    worse = []
    if b["missing"] > a["missing"]:
        worse.append("mehr fehlende Sätze")
    if b["late"] > a["late"]:
        worse.append("mehr versetzte Dialoge")
    if y > x + MORE_ORIGINAL:
        worse.append("mehr Original")
    return line, worse


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stand", nargs="?", default="HEAD")
    ap.add_argument("--films", default="")
    ap.add_argument("--most", type=int, default=6)
    a = ap.parse_args()
    git = lambda *x: subprocess.run(["git", "-C", ROOT, *x], capture_output=True, text=True, check=True).stdout.strip()
    rev, todo = git("rev-parse", "--short", a.stand), films([w.strip() for w in a.films.split(",") if w.strip()], a.most)
    if not todo:
        print("Keine passenden Filme: Der Prüfsatz ist leer, oder die Quellen sind nicht da.")
        return 2
    old = os.path.join(HOME, "stand-" + rev)
    os.makedirs(HOME, exist_ok=True)
    if not os.path.isdir(old):
        git("worktree", "prune")
        git("worktree", "add", "--detach", old, rev)
    models = os.path.join(ROOT, "modelle")
    if os.path.isdir(models) and not os.path.lexists(os.path.join(old, "modelle")):        # sonst lädt der alte Stand sie noch einmal
        os.symlink(models, os.path.join(old, "modelle"), target_is_directory=True)
    bad = 0
    print(f"Vergleich {rev} mit dem jetzigen Stand, {len(todo)} Filme\n\n| Film | anders | Schnitte | Original | fehlende Sätze | versetzt | |\n|---|---|---|---|---|---|---|")
    try:
        for name, j in todo:
            x = calculate(old, name, j)
            y = calculate(ROOT, name, j) if x else None
            if not x or not y:
                bad += 1
                continue
            line, worse = compare(x, y)
            bad += bool(worse)
            print(f"| {name[:40]} | " + " | ".join(line) + f" | {', '.join(worse) or 'gut'} |", flush=True)
    finally:
        link = os.path.join(old, "modelle")
        if os.path.islink(link):                    # erst die Verknüpfung lösen, damit nie die echten Modelle verschwinden
            os.unlink(link)
        git("worktree", "remove", "--force", old)
    print("\n" + (f"{bad} Filme wurden schlechter oder ließen sich nicht rechnen." if bad else "Kein Film wurde schlechter."))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
