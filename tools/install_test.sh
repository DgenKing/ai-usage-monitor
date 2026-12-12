#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
sandbox=$(mktemp -d)
trap 'rm -rf -- "$sandbox"' EXIT
export HOME="$sandbox/home with spaces"
export XDG_DATA_HOME="$HOME/data" XDG_CONFIG_HOME="$HOME/cfg" XDG_CACHE_HOME="$HOME/cache"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$sandbox/no-bus"
desktop=org.desktopai.UsageMonitor.desktop
app="$HOME/.local/bin/ai-usage-monitor"
./install.sh
desktop-file-validate "$XDG_DATA_HOME/applications/$desktop" "$XDG_CONFIG_HOME/autostart/$desktop"
test "$("$app" --version)" = 1.0.0
./install.sh --no-autostart
test ! -e "$XDG_CONFIG_HOME/autostart/$desktop"
./uninstall.sh --purge
test ! -e "$XDG_DATA_HOME/applications/$desktop"
test ! -e "$XDG_DATA_HOME/ai-usage-monitor"
test ! -e "$app"
echo "Installer checks passed"
