#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec "${PYTHON:-python3}" -B packaging/setup_user.py uninstall "$@"
