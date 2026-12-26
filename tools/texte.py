"""Sammelt alle deutschen Texte der Browser-Oberfläche. Grundlage für die englische Fassung (dubsync/web/en.json).

    python tools/texte.py            alle Texte
    python tools/texte.py --offen    nur, was in en.json noch fehlt

In Vorlagen steht {} für den veränderlichen Teil."""
import json
import os
import re
import sys

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dubsync", "web")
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
