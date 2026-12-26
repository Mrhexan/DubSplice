"""Startdatei (Doppelklick oder pythonw DubSplice.pyw)."""
import multiprocessing
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dubsplice.launcher import main  # noqa: E402

# In der gepackten App ruft Python für Hilfsprozesse dieses Programm noch einmal auf. Ohne diese Zeile öffnete sich dabei ein zweites DubSplice.
multiprocessing.freeze_support()
main()
