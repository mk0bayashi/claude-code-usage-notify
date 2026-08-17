#!/bin/bash
# uninstall.sh — remove the LaunchAgent and the SwiftBar plugin symlink.
#
# The config file (~/.config/cc-usage/config.json) and the logs are left in
# place; this script prints how to remove them if you want them gone.

set -euo pipefail

LABEL="com.github.mk0bayashi.claude-code-usage-notify"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
CONFIG="$HOME/.config/cc-usage/config.json"

info() { printf '  %s\n' "$*"; }

printf '\033[1mRemoving the LaunchAgent\033[0m\n'
if launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null; then
  info "unloaded: $LABEL"
else
  info "not loaded (nothing to unload)"
fi
if [ -f "$PLIST" ]; then
  rm -f "$PLIST"
  info "removed: $PLIST"
else
  info "not present: $PLIST"
fi

printf '\n\033[1mRemoving the SwiftBar plugin\033[0m\n'
PLUGIN_DIR="$(defaults read com.ameba.SwiftBar PluginDirectory 2>/dev/null || true)"
LINK="${PLUGIN_DIR:-}/cc-usage.5m.py"
if [ -n "$PLUGIN_DIR" ] && [ -L "$LINK" ]; then
  rm -f "$LINK"
  info "removed: $LINK"
  open -g "swiftbar://refreshallplugins" 2>/dev/null || true
else
  info "no plugin symlink found"
fi

printf '\n\033[1mLeft in place\033[0m\n'
info "config: $CONFIG"
info "logs:   ~/Library/Logs/claude-code-usage-notify.log(.err.log)"
printf '\nRemove them too with:\n'
printf '  rm -rf ~/.config/cc-usage ~/Library/Logs/claude-code-usage-notify.*\n'
