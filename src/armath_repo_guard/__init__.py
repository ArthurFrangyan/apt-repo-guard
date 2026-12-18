"""Armath Linux Repo Guard & Auto-Update Controller (Python 3.6+ stdlib only)."""

import os


def _read_version():
    # type: () -> str
    here = os.path.dirname(os.path.realpath(__file__))
    candidates = [
        os.path.join(here, "..", "..", "VERSION"),
        os.path.join(here, "VERSION"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as fh:
                ver = fh.read().strip()
                if ver:
                    return ver
    return "0.1.0"


__version__ = _read_version()
