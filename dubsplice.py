"""python -m dubsplice … Das Programm liegt weiter im Ordner dubsync, damit sich Änderungen des Originals übernehmen lassen."""
import runpy

if __name__ == "__main__":
    runpy.run_module("dubsync", run_name="__main__", alter_sys=True)
