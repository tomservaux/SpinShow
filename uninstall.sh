#!/usr/bin/env bash
set -euo pipefail
root="$HOME/.local/share/spinshow"
target=$(readlink "$root/current")
[[ "$target" == "$root"/release.* && "$(dirname "$target")" == "$root" && -f "$target/start" ]] || exit 1
if [[ "$(readlink "$HOME/.local/bin/spinshow" || true)" == "$root/current/start" ]]; then
    rm -f "$HOME/.local/bin/spinshow"
fi
rm -f "$HOME/.local/share/applications/spinshow.desktop" "$HOME/.config/autostart/spinshow-restore.desktop" "$root/current"
rm -rf -- "$target"
rmdir "$root" 2>/dev/null || true
echo 'Removed SpinShow. Your shows, settings and media remain in place.'
