#!/usr/bin/env sh
# Schengen Roaming (Python edition): private venv + Flask, then open http://localhost:8000
cd "$(dirname "$0")" || exit 1
[ -d .venv ] || python3 -m venv .venv || { echo "Python 3.10+ required"; exit 1; }
.venv/bin/python -m pip install -q -r requirements.txt && .venv/bin/python app.py
