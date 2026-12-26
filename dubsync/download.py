"""Downloads mit Fortschritt, Geschwindigkeit und Restzeit (fortsetzbar)."""
import collections
import json
import os
import email
import shutil
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

from . import ff

UA = {"User-Agent": "DubSplice"}
MAC_CERTS = "/etc/ssl/cert.pem"


def _certs():
    """Prüfung der Gegenstelle. Python von python.org bringt auf dem Mac keine Zertifikate mit, dann gelten die von macOS."""
    c = ssl.create_default_context()
    if not c.cert_store_stats()["x509_ca"] and os.path.exists(MAC_CERTS):
        c.load_verify_locations(MAC_CERTS)
    return c


def _curl():
    """Das curl, das Windows 10 und 11 mitbringen. Es prüft Zertifikate mit Windows selbst."""
    p = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe")
    return p if os.name == "nt" and os.path.isfile(p) else None


class _Answer:
    """Antwort von curl, zu benutzen wie die von urllib: status, headers, read, with"""

    def __init__(self, exe, req, timeout, proto):
        quote = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
        self.dir = tempfile.mkdtemp(prefix="dubsync_")
        head = os.path.join(self.dir, "kopf")
        # Die Angaben gehen über die Eingabe: Auf der Befehlszeile könnten andere Programme einen Schlüssel mitlesen
        lines = [f"url = {quote(req.full_url)}", f"proto = {quote(proto)}", f"proto-redir = {quote(proto)}", "location", "silent", "show-error", "fail", f"connect-timeout = {int(timeout)}", f"dump-header = {quote(head)}", *(["head"] if req.get_method() == "HEAD" else [])]
        lines += [f"header = {quote(f'{k}: {v}')}" for k, v in req.header_items()]
        if any("\n" in x or "\r" in x for x in lines):
            raise ValueError("Ungültige Adresse.")
        self.err = open(os.path.join(self.dir, "fehler"), "w+b")
        self.p = subprocess.Popen([exe, "-q", "-K", "-"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err, **ff._POPEN_KW)
        self.p.stdin.write("\n".join(lines).encode("utf-8"))
        self.p.stdin.close()
        self.first = self.p.stdout.read(1)                      # ab jetzt steht der Kopf der letzten Antwort fest
        if not self.first and self.p.wait():
            self.err.seek(0)
            text = self.err.read().decode("utf-8", "replace").strip()
            self.close()
            raise urllib.error.URLError(text or f"curl {self.p.returncode}")
        with open(head, encoding="latin-1") as f:
            block = [b for b in f.read().replace("\r\n", "\n").split("\n\n") if b.startswith("HTTP/")][-1]
        line, _, rest = block.partition("\n")
        self.status, self.headers = int(line.split()[1]), email.message_from_string(rest)

    def read(self, n=-1):
        first, self.first = self.first, b""
        data = first + (self.p.stdout.read(n - len(first)) if n > 0 else self.p.stdout.read())
        if not data and self.p.wait():
            raise OSError("Die Verbindung brach ab.")
        return data

    def close(self):
        if self.p.poll() is None:
            self.p.kill()
        self.p.wait()
        self.p.stdout.close()
        self.err.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _by_system(exe, req, timeout, proto="=https"):
    return _Answer(exe, req, timeout, proto)


def open_url(req, timeout=60):
    """Adresse öffnen, die Gegenstelle wird immer geprüft.

    Python kennt unter Windows nur Zertifikate, die schon auf dem Rechner liegen. Windows holt fehlende bei Bedarf nach, deshalb scheitert Python dort manchmal
    an Seiten, die jeder Browser öffnet. Dann übernimmt das curl von Windows, das genauso streng prüft."""
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=_certs())
    except urllib.error.URLError as e:
        exe = _curl()
        r = req if isinstance(req, urllib.request.Request) else urllib.request.Request(req)
        if not exe or not isinstance(e.reason, ssl.SSLCertVerificationError) or r.data is not None or r.get_method() not in ("GET", "HEAD"):
            raise
        ff.dbg(f"[Download] {e.reason}: weiter mit dem curl von Windows")
        return _by_system(exe, r, timeout)


def fmt_size(b):
    if b >= 1e9:
        return f"{b / 1e9:.2f} GB"
    return f"{b / 1e6:.1f} MB"


def fmt_eta(s):
    if s is None:
        return "?"
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def status_text(label, done, total, speed, eta):
    t = f"Download {label}: {fmt_size(done)}"
    if total:
        t += f" / {fmt_size(total)} ({done / total * 100:.0f} %)"
    if speed:
        t += f" – {speed / 1e6:.1f} MB/s"
    if eta is not None:
        t += f" – noch {fmt_eta(eta)}"
    return t


def fetch(url, dest, label=None, progress=None, base_done=0, grand_total=None):
    """Lädt url nach dest. progress(done, total, speed, eta) – done/total über alle Dateien,
    wenn base_done/grand_total angegeben sind. Abgebrochene Downloads werden fortgesetzt."""
    label = label or os.path.basename(dest)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".part"
    pos = os.path.getsize(tmp) if os.path.exists(tmp) else 0
    hdr = dict(UA)
    if pos:
        hdr["Range"] = f"bytes={pos}-"
    ff.dbg(f"[Download] {url} → {dest}" + (f" (Fortsetzung ab {pos} Bytes)" if pos else ""))
    r = open_url(urllib.request.Request(url, headers=hdr), timeout=60)
    if pos and r.status != 206:
        pos = 0
    length = int(r.headers.get("Content-Length") or 0)
    total = pos + length if length else None
    hist = collections.deque()
    last_cb = 0.0
    done = pos
    t_start = time.time()
    with r, open(tmp, "ab" if pos else "wb") as f:
        while True:
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
            done += len(b)
            now = time.time()
            hist.append((now, done))
            while hist and now - hist[0][0] > 5:
                hist.popleft()
            if progress and now - last_cb > 0.25:
                last_cb = now
                speed = (hist[-1][1] - hist[0][1]) / max(1e-3, hist[-1][0] - hist[0][0]) if len(hist) > 1 else None
                g_done = base_done + done
                g_total = grand_total or total
                eta = (g_total - g_done) / speed if (speed and g_total) else None
                progress(g_done, g_total, speed, eta)
    if total and done < total:
        raise RuntimeError(f"Download unvollständig ({done} von {total} Bytes)")
    os.replace(tmp, dest)
    ff.dbg(f"[Download] fertig: {label}, {fmt_size(done)} in {time.time() - t_start:.1f} s")
    return dest


def hf_files(repo):
    """Dateiliste eines Hugging-Face-Modells mit Größen."""
    url = f"https://huggingface.co/api/models/{repo}/tree/main"
    with open_url(urllib.request.Request(url, headers=UA), timeout=60) as r:
        items = json.loads(r.read().decode("utf-8"))
    return [(it["path"], int((it.get("lfs") or {}).get("size") or it.get("size") or 0))
            for it in items if it.get("type") == "file"]


def hf_snapshot(repo, dest_dir, progress=None, label=None):
    """Lädt alle Dateien eines HF-Repos (ohne Unterordner) nach dest_dir. Gibt dest_dir zurück."""
    marker = os.path.join(dest_dir, ".vollstaendig")
    if os.path.exists(marker):
        return dest_dir
    files = [f for f in hf_files(repo) if not f[0].startswith(".") and "/" not in f[0]]
    total = sum(s for _, s in files)
    done = 0
    for path, size in files:
        dest = os.path.join(dest_dir, path)
        if os.path.exists(dest) and (not size or os.path.getsize(dest) == size):
            done += size
            continue
        fetch(f"https://huggingface.co/{repo}/resolve/main/{path}", dest, label or repo,
              progress, base_done=done, grand_total=total)
        done += size
    with open(marker, "w") as f:
        f.write(repo)
    return dest_dir
