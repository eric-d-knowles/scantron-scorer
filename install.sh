#!/bin/zsh
# Build Scantron Scorer and put it in your personal Applications folder.
set -e
cd "${0:A:h}"
if [[ ! -x .venv/bin/python ]]; then
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null ||
    { echo "Python 3.12 or newer is needed. Get it from https://www.python.org/downloads/ and run this again."; exit 1; }
  python3 -m venv .venv
fi
echo "Downloading what the app needs (a few minutes the first time)..."
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt
echo "Building the app..."
log="$(mktemp)"
./build.sh > "$log" 2>&1 || { tail -20 "$log"; echo "The build failed. Full log: $log"; exit 1; }
app="$HOME/Applications/Scantron Scorer.app"
mkdir -p "$HOME/Applications"
rm -rf "$app"
mv "dist/Scantron Scorer.app" "$app"
echo "Done. Scantron Scorer is in $HOME/Applications"
