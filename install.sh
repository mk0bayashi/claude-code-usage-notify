#!/bin/bash
# install.sh — set up the hourly notification (launchd) and the menu bar
# plugin (SwiftBar).
#
# Safe to re-run: it replaces the LaunchAgent and the plugin symlink, and
# never overwrites an existing config file.

set -euo pipefail

REPO="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPT="$REPO/cc_usage_notify.py"
PLUGIN_SRC="$REPO/plugin/cc-usage.5m.py"

LABEL="com.github.mk0bayashi.claude-code-usage-notify"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
TEMPLATE="$REPO/launchd/$LABEL.plist.template"

CONFIG_DIR="$HOME/.config/cc-usage"
CONFIG="$CONFIG_DIR/config.json"

info() { printf '  %s\n' "$*"; }
step() { printf '\n\033[1m%s\033[0m\n' "$*"; }

# --- prerequisites --------------------------------------------------------
step "Checking prerequisites"

if [ ! -x /usr/bin/python3 ]; then
  echo "error: /usr/bin/python3 not found. Install the Xcode Command Line Tools:" >&2
  echo "       xcode-select --install" >&2
  exit 1
fi
info "python3: $(/usr/bin/python3 -V 2>&1)"

if ! /usr/bin/python3 "$SCRIPT" --accounts >/dev/null 2>&1; then
  info "note: no Claude Code account detected yet (that is fine before first login)"
else
  info "Claude Code accounts found:"
  /usr/bin/python3 "$SCRIPT" --accounts | sed 's/^/    /'
fi

if command -v terminal-notifier >/dev/null 2>&1; then
  info "terminal-notifier: $(command -v terminal-notifier)"
else
  info "terminal-notifier: not installed — falling back to osascript."
  info "  For richer notifications: brew install terminal-notifier"
fi

chmod +x "$SCRIPT" "$PLUGIN_SRC"

# --- config ---------------------------------------------------------------
step "Configuration"
mkdir -p "$CONFIG_DIR"
if [ -f "$CONFIG" ]; then
  info "kept existing config: $CONFIG"
else
  cp "$REPO/config.example.json" "$CONFIG"
  info "created: $CONFIG"
fi

# --- launchd --------------------------------------------------------------
step "Hourly notification (launchd)"
mkdir -p "$HOME/Library/LaunchAgents"
sed -e "s|__LABEL__|$LABEL|g" \
    -e "s|__SCRIPT__|$SCRIPT|g" \
    -e "s|__HOME__|$HOME|g" \
    "$TEMPLATE" > "$PLIST"
plutil -lint "$PLIST" >/dev/null

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
info "installed: $PLIST"
info "runs at the top of every hour; logs to ~/Library/Logs/claude-code-usage-notify.log"

# --- SwiftBar -------------------------------------------------------------
step "Menu bar plugin (SwiftBar)"
if [ ! -d /Applications/SwiftBar.app ] && [ ! -d "$HOME/Applications/SwiftBar.app" ]; then
  info "SwiftBar not found — skipping the menu bar plugin."
  info "  Install it with: brew install --cask swiftbar   (then re-run ./install.sh)"
  info "  The hourly notification works without SwiftBar."
else
  PLUGIN_DIR="$(defaults read com.ameba.SwiftBar PluginDirectory 2>/dev/null || true)"
  if [ -z "$PLUGIN_DIR" ]; then
    info "SwiftBar is installed but no plugin directory is configured yet."
    info "  Launch SwiftBar once, choose a plugin folder, then re-run ./install.sh"
  else
    mkdir -p "$PLUGIN_DIR"
    ln -sfn "$PLUGIN_SRC" "$PLUGIN_DIR/cc-usage.5m.py"
    info "linked: $PLUGIN_DIR/cc-usage.5m.py -> $PLUGIN_SRC"
    open -g "swiftbar://refreshallplugins" 2>/dev/null || true
    info "refreshed SwiftBar"
  fi
fi

# --- done -----------------------------------------------------------------
step "Done"
cat <<EOF
  Check the aggregation now:
    /usr/bin/python3 $SCRIPT --print

  Send one notification now:
    /usr/bin/python3 $SCRIPT --force

  Uninstall:
    $REPO/uninstall.sh

  Note: the first scheduled notification arrives at the next top of the hour.
EOF
