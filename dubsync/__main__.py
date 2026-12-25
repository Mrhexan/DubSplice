import sys

if sys.argv[1:2] in ([], ["--window"], ["--browser"]):
    from .launcher import main
else:
    from .cli import main

main()
