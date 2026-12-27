"""Eingeschickte Berichte holen, für den Empfänger. Braucht das Programm gh, angemeldet mit dem eigenen Konto.

    python tools/berichte.py besitzer/repository            alle offenen Berichte auflisten
    python tools/berichte.py besitzer/repository 12 ORDNER  Bericht 12 als ZIP in diesen Ordner legen"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dubsplice import reportsend as RS


def gh(path):
    return json.loads(subprocess.run(["gh", "api", "--paginate", path], capture_output=True, text=True, encoding="utf-8", check=True).stdout or "[]")


def main(argv):
    if len(argv) == 1:
        for x in gh(f"repos/{argv[0]}/issues?state=open&per_page=100"):
            print(f"{x['number']:5}  {x['created_at'][:16].replace('T', ' ')}  {x['title']}  |  {(x['body'] or '').splitlines()[0][:80] if x['body'] else ''}")
        return 0
    if len(argv) == 3 and argv[1].isdigit() and os.path.isdir(argv[2]):
        out = os.path.join(argv[2], f"Bericht_{argv[1]}.zip")
        data = RS.join([c["body"] or "" for c in gh(f"repos/{argv[0]}/issues/{argv[1]}/comments?per_page=100")])
        with open(out, "wb") as f:
            f.write(data)
        print(out)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
