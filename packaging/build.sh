#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p dist
output=dist/SpinShow-Linux-x86_64.run
cat > "$output" <<'HEADER'
#!/usr/bin/env bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
line=$(awk '/^__SPINSHOW_ARCHIVE__$/ {print NR+1;exit}' "$0")
tail -n +"$line" "$0" | tar xz -C "$work"
bash "$work/install.sh"
exit
__SPINSHOW_ARCHIVE__
HEADER
tar -czf - -- *.py spinshow.png *.svg *.qss *.ttf emoji.json requirements.txt LICENSE Emoji*LICENSE NOTICE.md README.md install.sh uninstall.sh docs/*.md docs/*.gif docs/*.png examples/Ember.spinclip >> "$output"
chmod +x "$output"
if [[ "$*" != "--linux-only" ]]; then
    makensis -V2 packaging/windows.nsi
fi
(cd dist; if [[ "$*" == "--linux-only" ]]; then
    sha256sum SpinShow-Linux-x86_64.run > SHA256SUMS
else
    sha256sum SpinShow-Linux-x86_64.run SpinShow-Windows-x64-experimental.exe > SHA256SUMS
fi)
