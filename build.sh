#!/bin/zsh
# Rebuild "Scantron Scorer.app" after changing the code.
cd "${0:A:h}" && .venv/bin/pyinstaller --noconfirm --windowed --name "Scantron Scorer" --icon "$PWD/icon.icns" \
  --osx-bundle-identifier local.scantron-scorer --workpath "${TMPDIR:-/tmp}/scantron-build" \
  --specpath "${TMPDIR:-/tmp}/scantron-build" --exclude-module tkinter app.py && rm -rf "dist/Scantron Scorer"
