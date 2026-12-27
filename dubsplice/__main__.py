import sys

if sys.argv[1:2] in ([], ["--browser"]):
    from .launcher import main
elif sys.argv[1] == "--listen":             # Rechner ohne Bildschirm
    sys.argv[1:1] = ["--browser", "--no-open"]
    from .launcher import main
else:
    from .cli import main

main()
