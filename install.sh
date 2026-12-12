#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -n "${PYTHON:-}" ]; then
    exec "$PYTHON" -B packaging/setup_user.py install "$@"
fi
for interpreter in python3 "$(PATH=$(getconf PATH) command -v python3 || true)"; do
    if "$interpreter" -B -c 'import gi,sys; assert sys.version_info >= (3,10); gi.require_version("Gtk","3.0"); from gi.repository import Gtk' 2>/dev/null; then
        exec "$interpreter" -B packaging/setup_user.py install "$@"
    fi
done
echo "Python 3.10+ with PyGObject and GTK 3 is required. See README.md." >&2
exit 1
