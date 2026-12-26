"""Gibt die PyInstaller-Schalter für die installierten Zusatzpakete aus (für die Bauten auf GitHub und DubSplice_App_bauen.command)."""
import importlib.util as u

PAKETE = ("faster_whisper", "ctranslate2", "onnxruntime", "sentencepiece", "tokenizers")
print(" ".join(f"--collect-all {m}" for m in PAKETE if u.find_spec(m)))
