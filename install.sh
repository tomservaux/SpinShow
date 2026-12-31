#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ $EUID == 0 ]]; then echo "Install as your desktop user, without sudo." >&2; exit 1; fi
root="$HOME/.local/share/spinshow"
bin="$HOME/.local/bin"
apps="$HOME/.local/share/applications"
auto="$HOME/.config/autostart"
mkdir -p "$root" "$bin" "$apps" "$auto"
if [[ -e "$root/current" && ! -L "$root/current" ]]; then echo "Unexpected directory $root/current" >&2; exit 1; fi
if [[ -e "$bin/spinshow" && ! -L "$bin/spinshow" ]]; then echo "Another spinshow command exists at $bin/spinshow" >&2; exit 1; fi
stage=$(mktemp -d "$root/release.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
cp -- *.py spinshow.png *.svg *.qss *.ttf emoji.json requirements.txt LICENSE Emoji*LICENSE NOTICE.md README.md uninstall.sh "$stage/"
cp -R docs examples "$stage/"
if command -v uv >/dev/null; then
    uv venv --python 3.13 "$stage/venv"
    uv pip install --python "$stage/venv/bin/python" -r requirements.txt
else
    if ! command -v python3.13 >/dev/null; then
        echo 'Install uv or Python 3.13 with venv and pip, then retry.' >&2
        exit 1
    fi
    python3.13 -m venv "$stage/venv"
    "$stage/venv/bin/python" -m pip install --only-binary=:all: -r requirements.txt
fi
(cd "$stage"; QT_QPA_PLATFORM=offscreen venv/bin/python smoke.py)
cat > "$stage/start" <<'SCRIPT'
#!/usr/bin/env bash
set -e
base=$(dirname "$(readlink -f "$0")")
if [[ "$1" == --restore-wifi ]]; then
    exec "$base/venv/bin/python" "$base/network.py" --restore
fi
exec "$base/venv/bin/python" "$base/studio.py" "$@"
SCRIPT
chmod +x "$stage/start" "$stage/uninstall.sh"
previous=$(readlink "$root/current" || true)
ln -sfnT "$stage" "$root/current"
trap - EXIT
ln -sfnT "$root/current/start" "$bin/spinshow"
cat > "$apps/spinshow.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=SpinShow
Comment=Edit and publish shows for MS52 LED fans
Exec="$bin/spinshow"
Icon=$root/current/spinshow.png
Terminal=false
Categories=AudioVideo;Video;AudioVideoEditing;
Actions=Offline;

[Desktop Action Offline]
Name=Edit offline
Exec="$bin/spinshow" --offline
DESKTOP
cat > "$auto/spinshow-restore.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=SpinShow Wi-Fi recovery
Exec="$bin/spinshow" --restore-wifi
NoDisplay=true
Terminal=false
DESKTOP
if [[ "$previous" == "$root"/release.* && "$previous" != "$stage" && -f "$previous/start" && "$(dirname "$previous")" == "$root" ]]; then
    rm -rf -- "$previous"
fi
version=$(awk -F'"' '/^VERSION = / {print $2; exit}' updates.py)
echo "Installed SpinShow $version. Open it from Applications or run $bin/spinshow"
