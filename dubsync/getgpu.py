"""NVIDIA-Bibliotheken auf Knopfdruck: Damit rechnet die Spracherkennung unter Windows auf der Grafikkarte statt auf dem Prozessor.

Geladen werden die Pakete, die NVIDIA selbst auf PyPI veröffentlicht, mit fester Prüfsumme und nur auf Wunsch. Sie landen im Ordner „cuda“ von DubSplice.
Mitliefern lässt sich das nicht: Es sind 1,3 GB, und die Lizenz ist die von NVIDIA."""
import os
import platform
import shutil
import sys

from . import ff, getff as GF, speech as SP

WINDOWS = sys.platform == "win32"
SOURCE, MB, SPACE = "pypi.org (NVIDIA)", 1321, 3.5e9            # SPACE: Archiv und ausgepackte Dateien nebeneinander
HOST = "https://files.pythonhosted.org/packages/"
FILES = [
    (HOST + "20/e2/fc9a0e985249d873150276d5afb02e39a66817fedbf1a385724393e505ed/nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl", "623f43027d40d44ceadf0043f002bd25cf353e8f13ce90b9a87057019f560661",
     ("cublas64_12.dll", "cublasLt64_12.dll")),
    (HOST + "6f/5c/f77147ce7e27a4e9087fb34b0539ff085c68e7093e96ee85576fe31fe064/nvidia_cudnn_cu12-9.9.0.52-py3-none-win_amd64.whl", "d53036b7edad1a85b5d59580defc91e30326746fde21ffc701eb8b4d4695eca1",
     ("cudnn64_9.dll", "cudnn_adv64_9.dll", "cudnn_cnn64_9.dll", "cudnn_engines_precompiled64_9.dll", "cudnn_engines_runtime_compiled64_9.dll", "cudnn_graph64_9.dll", "cudnn_heuristic64_9.dll", "cudnn_ops64_9.dll")),
]
NEED = ("cublas64_12.dll", "cublasLt64_12.dll", "cudnn64_9.dll")


def folder():
    return os.path.join(ff.data_root(), "cuda")


def _card():
    """Ist ein NVIDIA-Treiber da? Er bringt nvidia-smi mit."""
    return os.path.isfile(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvidia-smi.exe"))


def offer():
    """dict(source, mb, folder), wenn eine NVIDIA-Karte da ist und die Bibliotheken fehlen, sonst None"""
    if not WINDOWS or platform.machine().lower() not in ("amd64", "x86_64") or not _card() or not SP.whisper_available():
        return None
    dirs = SP._cuda_dirs()
    if all(any(os.path.isfile(os.path.join(d, n)) for d in dirs) for n in NEED):
        return None
    return dict(source=SOURCE, mb=MB, folder=folder())


def install(say=lambda f, t="": None):
    to = folder()
    os.makedirs(to, exist_ok=True)
    if shutil.disk_usage(to).free < SPACE:
        raise RuntimeError("Dafür müssen rund 3,5 GB frei sein. Danach sind es noch 2 GB.")
    GF.load("NVIDIA-Unterstützung", SOURCE, MB, FILES, to, say)
    say(0.98, "Grafikkarte wird geprüft")
    SP.forget_models()
    ok, missing = SP.cuda_libs_ok()
    if not ok:
        raise RuntimeError(f"Geladen, aber Windows kann diese Dateien nicht verwenden: {missing}. Meist hilft ein neuer NVIDIA-Treiber.")
    say(1.0, "Fertig")
    return to
