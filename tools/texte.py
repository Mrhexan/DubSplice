"""Sammelt alle deutschen Texte der Browser-Oberfläche. Grundlage für die englische Fassung (dubsplice/web/en.json).

    python tools/texte.py            alle Texte
    python tools/texte.py --offen    nur, was in en.json noch fehlt, auch Meldungen aus dem Programm (braucht Node)

In Vorlagen steht {} für den veränderlichen Teil."""
import ast
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dubsplice", "web")
CODE = re.compile(r"^[\w\-./#:\[\]=()>+*,;%&?!|^$\\<\"' ]*$")


def _scan(s):
    """Zeichenketten und Vorlagen aus JavaScript, auch verschachtelte: liefert Texte, {} für eingesetzte Werte"""
    out, i, n, last = [], 0, len(s), ""
    while i < n:
        c = s[i]
        if s.startswith("//", i):
            i = s.find("\n", i) if s.find("\n", i) > 0 else n
        elif s.startswith("/*", i):
            i = s.index("*/", i) + 2
        elif c == "/" and last in "(,=:[!&|?{};>" or c == "/" and re.search(r"\breturn\s*$", s[max(0, i - 12):i]):       # regulärer Ausdruck
            i += 1
            group = False
            while s[i] != "/" or group:
                if s[i] == "\\":
                    i += 1
                elif s[i] == "[":
                    group = True
                elif s[i] == "]":
                    group = False
                i += 1
            i += 1
            last = "/"
        elif c in "\"'":
            j = i + 1
            while s[j] != c:
                j += 2 if s[j] == "\\" else 1
            out.append(json.loads('"' + s[i + 1:j].replace("\\'", "'").replace('"', '\\"').replace('\\\\"', '\\"') + '"') if c == "'" else json.loads(s[i:j + 1]))
            i, last = j + 1, c
        elif c == "`":
            j, text = i + 1, ""
            while s[j] != "`":
                if s[j] == "\\":
                    text += {"n": "\n"}.get(s[j + 1], s[j + 1])
                    j += 2
                elif s.startswith("${", j):
                    depth, k = 1, j + 2
                    while depth:                                    # eingesetzter Ausdruck, darin wieder Texte und Vorlagen
                        if s[k] in "\"'":
                            q = s[k]
                            k += 1
                            while s[k] != q:
                                k += 2 if s[k] == "\\" else 1
                        elif s[k] == "`":
                            k = _close(s, k)
                        elif s[k] == "{":
                            depth += 1
                        elif s[k] == "}":
                            depth -= 1
                        k += 1
                    out += _scan(s[j + 2:k - 1])
                    text += "{}"
                    j = k
                else:
                    text += s[j]
                    j += 1
            out.append(text)
            i, last = j + 1, "`"
        else:
            if not c.isspace():
                last = c
            i += 1
    return out


def _close(s, i):
    """Ende der Vorlage, die bei i beginnt"""
    i += 1
    while s[i] != "`":
        if s[i] == "\\":
            i += 1
        elif s.startswith("${", i):
            d, i = 1, i + 2
            while d:
                if s[i] in "\"'":
                    q = s[i]
                    i += 1
                    while s[i] != q:
                        i += 2 if s[i] == "\\" else 1
                elif s[i] == "`":
                    i = _close(s, i)
                elif s[i] == "{":
                    d += 1
                elif s[i] == "}":
                    d -= 1
                i += 1
            continue
        i += 1
    return i


def human(t):
    """Steht das so auf der Seite, oder ist es Code?"""
    x = t.replace("{}", " ").strip()
    if not re.search(r"[A-Za-zÄÖÜäöüß]{2}", x):
        return False
    if re.search(r"[äöüÄÖÜß„“…]", x):
        return True
    if re.fullmatch(r"[a-z0-9_\-./#:\[\]=()>+*,; %&?@'\"|]*", x):
        return bool(re.search(r"^[a-z]{3,} [a-z]{3,}( [a-z]{2,})*[.,]?$", x)) and not re.search(r"\b(quiet|primary|row|soft|num|tab|sheet|flex|error)\b", x)
    if re.search(r"^[A-Z][a-z]+[A-Z]\w*$|^\W*[a-z]+[A-Z]\w*$|^[A-Z_]+$|^(https?|M|L)\b|application/|image/|[<>{};]|--|\)\)", x):
        return False
    return bool(re.search(r"[A-Z][a-z]", x))


def collect():
    with open(os.path.join(WEB, "index.html"), encoding="utf-8") as f:
        h = f.read()
    h = re.sub(r"<script.*?</script>|<style.*?</style>|<svg.*?</svg>|<!--.*?-->", "", h, flags=re.S)
    un = lambda x: re.sub(r"\s+", " ", x.replace("&amp;", "&").replace("&nbsp;", " ")).strip()
    out = [un(x) for x in re.findall(r">([^<>]+)<", h)] + [un(x) for x in re.findall(r'(?:title|placeholder|aria-label|data-title)="([^"]+)"', h)]
    with open(os.path.join(WEB, "app.js"), encoding="utf-8") as f:
        out += [re.sub(r"\s+", " ", x).strip() for x in _scan(f.read())]
    return [x for x in dict.fromkeys(out) if human(x)]


# Diese Dateien schreiben nur Protokoll, Bericht oder Kommandozeile, und die bleiben deutsch
ONLY_GERMAN = ("cli.py", "english.py", "report.py", "bugreport.py", "release.py", "mcp.py")
# Suchmuster und Wortlisten, sie erscheinen nie auf der Seite
CODE_TEXT = ("Konnte keine Tondaten", "klingt nach", "In der Aufnahme (", "liegt der Ton", "setzt der Dialog")
CODE_START = ("Keine Übereinstimmung zwischen den Spuren|", "[Versatz] ", "der die das und ich", "le la les et je", "het een niet dat")
LOGS = {"log", "dbg", "P", "say", "print", "_log"}
GERMAN = re.compile(r"[äöüßÄÖÜ]|\b(der|die|das|und|ist|nicht|mit|von|ein|eine|einer|auf|wird|den|dem|im|zu|bei|noch|kein|keine|oder|aus|nach|nur|vom|zum|zur|statt|je|ab|bis|hier|dort|Stelle|Stellen|Fassung|Bild|Szene|Schnitt)\b")


def _text(n):
    """Zeichenkette aus dem Syntaxbaum, 3 für eingesetzte Werte. None: kein Text"""
    if isinstance(n, ast.Constant):
        return n.value if isinstance(n.value, str) else None
    if isinstance(n, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else (_text(v.value) if isinstance(v.value, ast.IfExp) else None) or ("" if isinstance(v.value, ast.IfExp) else "3") for v in n.values)
    if isinstance(n, ast.IfExp):
        return _text(n.body)
    if isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("_n", "n_"):          # Einzahl, Mehrzahl
        return (_text(n.args[2]) or "3").replace("{}", "3")
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        a, b = _text(n.left), _text(n.right)
        return None if a is None and b is None else ("3" if a is None else a) + ("3" if b is None else b)
    return None


def messages():
    """Meldungen aus dem Programm: {Text: Datei}"""
    out = {}
    for p in sorted(glob.glob(os.path.join(os.path.dirname(WEB), "*.py"))):
        name = os.path.basename(p)
        if name in ONLY_GERMAN:
            continue
        with open(p, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        done = set()
        for n in ast.walk(tree):                    # von außen nach innen: Teile eines Satzes zählen nicht einzeln
            if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.Module)) and ast.get_docstring(n) is not None:
                done.add(id(n.body[0].value))
            if isinstance(n, ast.Call) and (getattr(n.func, "attr", None) or getattr(n.func, "id", "")) in LOGS:
                done.update(id(q) for q in ast.walk(n))
            if id(n) in done:
                continue
            t = _text(n)
            if t is None:
                continue
            done.update(id(q) for q in ast.walk(n))
            t = re.sub(r"\s+", " ", t).strip()
            t = re.sub(r"^3(?=[A-ZÄÖÜ])", "", t)                                 # Vorspann, der auch leer sein kann
            if t in CODE_TEXT or t.startswith(CODE_START):
                continue
            if len(re.findall("[A-Za-zÄÖÜäöüß]{3,}", t)) > 1 and not re.search(r"[<>=\\]|\(\?|\.\w{3,4}$", t):
                out.setdefault(t, name)
    return out


def translate(texts):
    """So wie im Browser, über Node"""
    sys.path.insert(0, os.path.dirname(os.path.dirname(WEB)))
    from dubsplice import webapp
    with open(os.path.join(WEB, "lang.js"), encoding="utf-8") as f:
        js = f.read()
    run = "const localStorage={getItem:()=>'en'}; const document={}, window={}; class MutationObserver{};\n" + js + "\nlearnWords(" + json.dumps(webapp._english()) + ");console.log(JSON.stringify(" + json.dumps(list(texts)) + ".map(tr)));"
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "t.js")
        with open(p, "w", encoding="utf-8") as f:
            f.write(run)
        r = subprocess.run(["node", p], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(r.stderr[-600:])
    return json.loads(r.stdout)


def german():
    """Meldungen, von denen auf der englischen Seite etwas deutsch bliebe: [(Datei, Text, Ergebnis)]"""
    m = messages()
    return [(m[t], t, e) for t, e in zip(m, translate(m)) if GERMAN.search(e)]


def known():
    try:
        with open(os.path.join(WEB, "en.json"), encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        return {}


if __name__ == "__main__":
    have = known() if "--offen" in sys.argv else {}
    for x in collect():
        if x not in have:
            print(x)
    if "--offen" in sys.argv:
        for f, t, e in german():
            print(f"{f}: {t}" + (f"  ->  {e}" if e != t else ""))
