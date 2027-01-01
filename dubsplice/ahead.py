"""Vorausarbeit: Schritte, die voneinander nichts brauchen, laufen nebeneinander. Am Ergebnis ändert das nichts, nur an der Wartezeit.

Der Ablauf holt jedes Ergebnis erst dort ab, wo er es braucht. Was er nie abholt, etwa weil das Tempo doch ein anderes war, wird verworfen."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

MOST = 3                # so viel läuft höchstens nebenher


class Ahead:
    def __init__(self):
        self.ex, self.jobs, self.quit = ThreadPoolExecutor(MOST, thread_name_prefix="voraus"), {}, threading.Event()

    def start(self, name, fn):
        """fn(melden) beginnt jetzt. Gibt es unter dem Namen schon etwas, bleibt es dabei"""
        if name not in self.jobs:
            share = [0.0]

            def tell(f, *_):
                share[0] = f
            self.jobs[name] = self.ex.submit(fn, tell), share

    def __contains__(self, name):
        return name in self.jobs

    def take(self, name, tell=lambda f: None):
        """Ergebnis abholen, notfalls warten. Ein Fehler von dort kommt hier an"""
        job, share = self.jobs.pop(name)
        while not job.done():
            time.sleep(0.05)
            tell(share[0])
        return job.result()

    def wait(self, name, tell=lambda f: None):
        """Warten, ohne abzuholen"""
        job, share = self.jobs[name]
        while not job.done():
            time.sleep(0.05)
            tell(share[0])

    def forget(self, name):
        """Wird doch nicht gebraucht, und danach liest auch niemand mehr daran"""
        if name in self.jobs:
            self.wait(name)
            self.drop(name)

    def drop(self, name):
        """Wird doch nicht gebraucht"""
        job = self.jobs.pop(name, None)
        if job:
            job[0].cancel()

    def stop(self):
        self.quit.set()
        for name in list(self.jobs):
            self.drop(name)
        self.ex.shutdown(wait=True, cancel_futures=True)


def of(job):
    """Vorausarbeit dieses Auftrags oder None, wenn andere Programme Vorrang haben"""
    return getattr(job, "_ahead", None)
