"""Armath Linux Repo Guard & Auto-Update Controller (Python 3.6+ stdlib only)."""

import os

# Injected by the single-file release loaders (scripts/build.py); None when running from source.
BUNDLE_PATH = globals().get("__bundle_path__")  # type: ignore
BUNDLE_BUILD = globals().get("__bundle_build__")  # type: ignore
BUNDLE_CLI_BYTES = globals().get("__bundle_cli_bytes__")  # type: ignore


def _read_version():
    # type: () -> str
    bundled = globals().get("__bundle_version__")
    if bundled:
        return str(bundled)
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
    return "0.0.0"


__version__ = _read_version()
