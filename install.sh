#!/usr/bin/env bash
# anki-card installer (Linux). Installs for the current user only; no sudo.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="$HOME/.local/share/anki-card"
VENV="$DATA/venv"
BIN="$HOME/.local/bin"
CONFIG="$HOME/.config/anki-card/config.json"
HOTKEY_XFCE="<Super>a"
HOTKEY_GNOME="<Super>a"

say()  { printf '\033[1m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[33m!!  %s\033[0m\n' "$*"; }

# ---------------------------------------------------------------- 1. checks
say "Checking dependencies"
missing=()
command -v python3 >/dev/null || missing+=(python3)
python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' 2>/dev/null \
  || missing+=(python3-gi gir1.2-gtk-3.0)
python3 -c 'import venv, ensurepip' 2>/dev/null || missing+=(python3-venv)
if [ -n "${WAYLAND_DISPLAY:-}" ]; then
  command -v wl-paste >/dev/null || missing+=(wl-clipboard)
else
  command -v xclip >/dev/null || missing+=(xclip)
  command -v xprop >/dev/null || missing+=(x11-utils)
fi
command -v ffplay >/dev/null || command -v mpv >/dev/null || command -v paplay >/dev/null \
  || warn "No audio player found (ffplay, mpv or paplay): the ▶ Listen button won't play."
command -v notify-send >/dev/null || warn "notify-send not found: no desktop notification after saving."
if [ ${#missing[@]} -gt 0 ]; then
  warn "Missing packages: ${missing[*]}"
  echo "    Debian/Ubuntu: sudo apt install ${missing[*]}"
  echo "    Fedora:        sudo dnf install python3-gobject gtk3 xclip xprop wl-clipboard"
  echo "    Arch:          sudo pacman -S python-gobject gtk3 xclip xorg-xprop wl-clipboard"
  exit 1
fi

# ------------------------------------- 2. venv (edge-tts, anthropic, google-genai)
say "Creating Python environment in $VENV"
if [ -x "$VENV/bin/python" ] && ! "$VENV/bin/python" -c 'import gi' 2>/dev/null; then
  rm -rf "$VENV"   # old venv without access to the system's GTK bindings
fi
[ -x "$VENV/bin/python" ] || python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install --quiet --upgrade edge-tts anthropic google-genai

# ------------------------------------------------------------- 3. the app
say "Installing anki-card"
mkdir -p "$DATA" "$BIN"
install -m 644 "$HERE/anki_card.py" "$DATA/anki_card.py"
cat > "$BIN/anki-card" <<EOF
#!/bin/sh
exec "$VENV/bin/python" "$DATA/anki_card.py" "\$@"
EOF
chmod +x "$BIN/anki-card"

# ------------------------------------------------------------- 4. config
if [ ! -f "$CONFIG" ]; then
  say "First-time setup (press Enter to accept the default)"
  read -rp "    Language you are learning [auto]: " src;  src=${src:-auto}
  read -rp "    Translate into [English]: " tgt;         tgt=${tgt:-English}
  read -rp "    Anki deck [Reading]: " deck;              deck=${deck:-Reading}
  gkey=""
  if ! command -v claude >/dev/null && [ ! -x "$BIN/claude" ]; then
    echo "    Claude Code is not installed. You can use Google Gemini instead:"
    echo "    get a free API key at https://aistudio.google.com/apikey"
    read -rsp "    Paste your Gemini API key (or press Enter to skip): " gkey; echo
  fi
  mkdir -p "$(dirname "$CONFIG")"
  ( umask 077
    SRC="$src" TGT="$tgt" DECK="$deck" GKEY="$gkey" "$VENV/bin/python" - "$CONFIG" <<'PY'
import json, os, sys
cfg = {"source_language": os.environ["SRC"], "target_language": os.environ["TGT"],
       "deck": os.environ["DECK"]}
if os.environ["GKEY"]:
    cfg["backend"] = "gemini-api"
    cfg["gemini_api_key"] = os.environ["GKEY"]
json.dump(cfg, open(sys.argv[1], "w"), ensure_ascii=False, indent=2)
PY
  )
  echo "    Saved to $CONFIG (see config.example.json for every option)."
else
  say "Keeping your existing config: $CONFIG"
fi

# ------------------------------------------------------------- 5. hotkey
say "Setting up the keyboard shortcut"
if command -v xfconf-query >/dev/null && [ "${XDG_CURRENT_DESKTOP:-}" = "XFCE" ]; then
  current=$(xfconf-query -c xfce4-keyboard-shortcuts -p "/commands/custom/$HOTKEY_XFCE" 2>/dev/null || true)
  if [ -z "$current" ] || [ "$current" = "$BIN/anki-card" ]; then
    xfconf-query -c xfce4-keyboard-shortcuts -p "/commands/custom/$HOTKEY_XFCE" -n -t string -s "$BIN/anki-card"
    echo "    XFCE: Super+A → anki-card"
  else
    warn "Super+A is already used by '$current'. Add a shortcut for $BIN/anki-card in Settings → Keyboard."
  fi
elif command -v gsettings >/dev/null && [[ "${XDG_CURRENT_DESKTOP:-}" == *GNOME* ]]; then
  base=/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings
  path="$base/anki-card/"
  list=$(gsettings get org.gnome.settings-daemon.plugins.media-keys custom-keybindings)
  if [[ "$list" != *"$path"* ]]; then
    if [ "$list" = "@as []" ] || [ "$list" = "[]" ]; then list="['$path']"; else list="${list%]}, '$path']"; fi
    gsettings set org.gnome.settings-daemon.plugins.media-keys custom-keybindings "$list"
  fi
  schema="org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:$path"
  gsettings set "$schema" name "anki-card"
  gsettings set "$schema" command "$BIN/anki-card"
  gsettings set "$schema" binding "$HOTKEY_GNOME"
  echo "    GNOME: Super+A → anki-card"
else
  warn "Couldn't set a shortcut automatically on this desktop."
  echo "    Add one in your keyboard settings that runs: $BIN/anki-card"
fi

# ------------------------------------------------------------- 6. checks
say "Almost done"
chmod 600 "$CONFIG"
if grep -q '"backend": *"gemini-api"' "$CONFIG"; then
  echo "    Translator: Google Gemini API."
elif grep -q '"backend": *"antigravity"' "$CONFIG"; then
  echo "    Translator: Antigravity CLI (experimental)."
elif command -v claude >/dev/null || [ -x "$BIN/claude" ]; then
  echo "    Translator: Claude Code (uses your Claude subscription)."
elif grep -q '"\(gemini\|anthropic\)_api_key": *"[^"]' "$CONFIG"; then
  echo "    Translator: API key from your config."
else
  warn "No translator yet. Either install Claude Code (https://claude.com/claude-code),"
  echo "    or put a free Gemini key (https://aistudio.google.com/apikey) in $CONFIG:"
  echo '      "backend": "gemini-api", "gemini_api_key": "YOUR-KEY"'
fi
addon_found=""
for d in "$HOME/.local/share/Anki2/addons21" "$HOME/.var/app/net.ankiweb.Anki/data/Anki2/addons21"; do
  [ -d "$d/2055492159" ] && addon_found=1
done
if [ -z "$addon_found" ]; then
  warn "AnkiConnect not found. In Anki: Tools → Add-ons → Get Add-ons… → code 2055492159, then restart Anki."
fi
echo
echo "Select some text anywhere and press Super+A. Enjoy!"
