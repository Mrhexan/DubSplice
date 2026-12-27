"""Fehlerbericht direkt schicken, für Testende mit eigenem Zugangscode. Empfänger ist ein privates GitHub-Repository, der Bericht wird dort ein Eintrag (Issue).

Der Code hat die Form besitzer/repository:schlüssel und kommt vom Empfänger. Im Programm steht davon nichts. Verschickt wird nur auf Knopfdruck und nur, was
vorher zu sehen war: derselbe anonymisierte Bericht, den man auch speichern kann, und der eigene Text."""
import base64
import io
import json
import re
import urllib.error
import urllib.request
import zipfile

from .download import open_url
from .version import VERSION

API = "https://api.github.com"
CODE = re.compile(r"([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100}):((?:github_pat|gh[a-z])_[A-Za-z0-9_]{20,250})")
PIECE, PIECES = 60000, 12       # so viele Zeichen fasst ein Beitrag sicher, und so viele Beiträge hat ein Bericht höchstens
MARK = "dubsplice-bericht"


class SendError(ValueError):
    """Fehler, dessen Text der Nutzer sehen soll"""


def parse(code):
    m = CODE.fullmatch(str(code or "").strip())
    if not m:
        raise SendError("Das ist kein gültiger Zugangscode. Er hat die Form besitzer/repository:schlüssel.")
    return m[1], m[2], m[3]


def _ask(path, token, data=None):
    q = urllib.request.Request(API + path, None if data is None else json.dumps(data).encode(), {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "DubSplice", "Content-Type": "application/json"})
    try:
        with open_url(q, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise SendError({401: "Der Zugangscode gilt nicht mehr. Frag nach einem neuen.", 403: "Mit diesem Zugangscode darf hier nichts eingetragen werden.", 404: "Der Empfänger ist mit diesem Zugangscode nicht zu erreichen.",
                         410: "Der Empfänger nimmt gerade keine Berichte an."}.get(e.code, f"Der Empfänger hat den Bericht abgelehnt (Fehler {e.code}).")) from None
    except (OSError, ValueError):
        raise SendError("Der Empfänger ist nicht zu erreichen. Besteht eine Internetverbindung?") from None


def test(code):
    """Ist der Empfänger mit diesem Code zu erreichen? Schickt nichts."""
    owner, repo, token = parse(code)
    x = _ask(f"/repos/{owner}/{repo}", token)
    if not x.get("private"):
        raise SendError("Das Repository des Empfängers ist öffentlich. Berichte gehen nur an ein privates.")
    return True


def shrink(data):
    """ZIP so weit verkleinern, dass es in einen Eintrag passt: Das Größte fällt zuerst weg, Protokoll und Systemangaben bleiben. -> (ZIP, [weggelassen])"""
    left = []
    while True:
        if len(base64.b64encode(data)) <= PIECE * PIECES:
            return data, left
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xs = {i.filename: z.read(i) for i in z.infolist()}
            big = max((i for i in z.infolist() if i.filename not in ("system.txt", "protokoll.txt")), key=lambda i: i.compress_size, default=None)
        if big is None:                             # nur noch das Protokoll: der Schluss sagt am meisten
            xs["protokoll.txt"] = xs.get("protokoll.txt", b"")[-1500000:]
            left.append("Anfang des Protokolls")
        else:
            left.append(big.filename)
            del xs[big.filename]
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for n, v in xs.items():
                z.writestr(n, v)
        if big is None and len(base64.b64encode(out.getvalue())) > PIECE * PIECES:
            raise SendError("Der Bericht ist zu groß zum Senden. Speichere ihn und schick ihn auf anderem Weg.")
        data = out.getvalue()


def contents(data):
    """Was steht im Bericht? [dict(name, size, text)], Text gekürzt, zum Ansehen vor dem Senden"""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return [dict(name=i.filename, size=i.file_size, text=z.read(i).decode("utf-8", "replace")[:20000]) for i in z.infolist()]


_plain = lambda t, n: str(t or "").replace("@", "@\u200b").strip()[:n]              # niemanden aus Versehen anschreiben


def wish(code, title, text="", who=""):
    """Wunsch für das Programm eintragen, ohne technische Angaben. -> dict(number)"""
    owner, repo, token = parse(code)
    title = " ".join(_plain(title, 120).split())
    if len(title) < 3:
        raise SendError("Gib deinem Wunsch einen kurzen Titel.")
    test(code)
    x = _ask(f"/repos/{owner}/{repo}/issues", token, dict(title="Wunsch: " + title, body="\n".join([_plain(text, 10000) or "(ohne Beschreibung)", "", f"Von: {_plain(who, 60) or 'ohne Namen'}"]), labels=["Wunsch"]))
    return dict(number=int(x["number"]))


def send(code, data, note="", who="", title="Bericht"):
    """Bericht (ZIP) schicken. -> dict(number, left)"""
    owner, repo, token = parse(code)
    test(code)
    data, left = shrink(data)
    text = base64.b64encode(data).decode()
    parts = [text[i:i + PIECE] for i in range(0, len(text), PIECE)]
    body = "\n".join([_plain(note, 5000) or "(ohne Text)", "", f"Von: {_plain(who, 60) or 'ohne Namen'}", f"DubSplice {VERSION}, {len(data) // 1024} KB, {len(parts)} Teil(e)", *([f"Zu groß, weggelassen: {', '.join(left)}"] if left else []), f"<!-- {MARK} {len(parts)} -->"])
    x = _ask(f"/repos/{owner}/{repo}/issues", token, dict(title=f"{_plain(title, 80)}{': ' + _plain(who, 40) if who else ''}", body=body, labels=["Fehlerbericht"]))
    for i, p in enumerate(parts, 1):
        _ask(f"/repos/{owner}/{repo}/issues/{int(x['number'])}/comments", token, dict(body=f"<details><summary>Teil {i} von {len(parts)}</summary>\n\n```\n{p}\n```\n</details>\n<!-- {MARK} {i}/{len(parts)} -->"))
    return dict(number=int(x["number"]), left=left)


def join(comments):
    """Beiträge eines Eintrags wieder zum ZIP zusammensetzen. comments: Texte in beliebiger Reihenfolge"""
    got, n = {}, 0
    for c in comments:
        m, t = re.search(rf"<!-- {MARK} (\d+)/(\d+) -->", c), re.search(r"```\s*([A-Za-z0-9+/=]+)\s*```", c)
        if m and t:
            got[int(m[1])], n = t[1], int(m[2])
    if not n or sorted(got) != list(range(1, n + 1)):
        raise SendError("Dieser Eintrag enthält keinen vollständigen Bericht.")
    return base64.b64decode("".join(got[i] for i in range(1, n + 1)))
