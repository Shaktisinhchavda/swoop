"""Where Swoop.exe starts."""
import multiprocessing
import os
import sys

if sys.stderr is None:  # a window app has no console, and libraries that show progress write to it
    sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")

from swoop.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
