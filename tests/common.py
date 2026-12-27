import importlib.util, os, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = open(os.path.join(ROOT, "VERSION")).read().strip()
TODAY = "2026-10-08"


def load_app(db=None):
    """Import src/python/app.py fresh, with an isolated SQLite file and a frozen 'today'."""
    os.environ["SR_DB"] = db or os.path.join(tempfile.mkdtemp(), "t.db")
    os.environ["SR_TODAY"] = TODAY
    spec = importlib.util.spec_from_file_location("sr_app", os.path.join(ROOT, "src", "python", "app.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    m.app.config["TESTING"] = True
    return m
