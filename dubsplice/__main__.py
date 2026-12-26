import sys

if sys.argv[1:2] in ([], ["--browser"]):
    from .launcher import main
else:
    from .cli import main

main()
