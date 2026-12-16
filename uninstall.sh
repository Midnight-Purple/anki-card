#!/usr/bin/env bash
# Removes anki-card. Your Anki cards and ~/.config/anki-card are kept.
set -eu
rm -f "$HOME/.local/bin/anki-card"
rm -rf "$HOME/.local/share/anki-card" "$HOME/.cache/anki-card"
if command -v xfconf-query >/dev/null; then
  cur=$(xfconf-query -c xfce4-keyboard-shortcuts -p '/commands/custom/<Super>a' 2>/dev/null || true)
  [ "$cur" = "$HOME/.local/bin/anki-card" ] && xfconf-query -c xfce4-keyboard-shortcuts -p '/commands/custom/<Super>a' -r
fi
if command -v gsettings >/dev/null; then
  path=/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/anki-card/
  list=$(gsettings get org.gnome.settings-daemon.plugins.media-keys custom-keybindings 2>/dev/null || echo "")
  if [[ "$list" == *"$path"* ]]; then
    new=$(echo "$list" | sed "s#, '$path'##; s#'$path', ##; s#'$path'##")
    gsettings set org.gnome.settings-daemon.plugins.media-keys custom-keybindings "$new"
  fi
fi
echo "anki-card removed. Config kept in ~/.config/anki-card (delete it by hand if you want)."
