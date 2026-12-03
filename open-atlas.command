#!/bin/zsh
set -eu
cd -- "${0:A:h}"
exec .venv/bin/python atlas_server.py --db sample/narrative-readings.sqlite3 --open
