"""Version des Programms. Was neu ist und welche fertigen Fassungen es gibt, prüft update.py anhand von version.json im Projekt:

    "builds": {"windows-amd64": {"time": Zeit des Commits, "commit", "url", "sha256", "mb"}, "windows-arm64", "mac-arm64", "mac-x86_64"}

„version“, „text“ und „changes“ dort lesen ältere Fassungen."""

VERSION = "3.0 Beta"
UPDATE_URL = "https://raw.githubusercontent.com/Mrhexan/DubSplice/macos/version.json"
