import os
import sys


def get_app_dir() -> str:
    """Return the directory that contains the app entry point (or the .exe)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(os.path.join(__file__, "..")))


def data_path(filename: str = "scheduler.xlsx") -> str:
    return os.path.join(get_app_dir(), "..", "data", filename)


def exports_path(filename: str = "") -> str:
    base = os.path.join(get_app_dir(), "..", "exports")
    return os.path.join(base, filename) if filename else base
