#!/bin/zsh
# Build "dist/Scantron Scorer.app".  ./build.sh [NAME.dmg] also makes dist/NAME.dmg
set -e
cd "${0:A:h}"
version=$(sed -nE 's/^VERSION = "([0-9.]+)".*/\1/p' app.py)
work="$(mktemp -d)"
.venv/bin/pyinstaller --noconfirm --windowed --name "Scantron Scorer" --icon "$PWD/icon.icns" \
  --osx-bundle-identifier local.scantron-scorer --workpath "$work" --specpath "$work" --exclude-module tkinter app.py
rm -rf "dist/Scantron Scorer"
app="dist/Scantron Scorer.app"
plist="$app/Contents/Info.plist"
for pair in "CFBundleShortVersionString $version" "CFBundleVersion $version" "LSMinimumSystemVersion 14.0"; do
  /usr/libexec/PlistBuddy -c "Delete :${pair%% *}" "$plist" 2>/dev/null || true
  /usr/libexec/PlistBuddy -c "Add :${pair%% *} string ${pair#* }" "$plist"
done
codesign --force --deep --sign - "$app"          # the edit above undoes the first signature
codesign --verify --deep --strict "$app"
if [[ -n "$1" ]]; then
  mkdir "$work/disk"
  ditto "$app" "$work/disk/Scantron Scorer.app"
  ln -s /Applications "$work/disk/Applications"
  hdiutil create -quiet -ov -volname "Scantron Scorer" -srcfolder "$work/disk" -format UDZO "dist/$1"
fi
rm -rf "$work"
echo "Built version $version"
