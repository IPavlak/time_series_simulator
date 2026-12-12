#!/usr/bin/env bash
# Creates .venv with the packages from requirements.txt and runs the tests.
#     bash setup_venv.sh
# Needs python3-venv (sudo apt install python3-venv). Safe to run again.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

[ -x .venv/bin/python ] || python3 -m venv .venv || exit 1
.venv/bin/pip install -q -r requirements.txt || { echo "pip install into .venv failed"; exit 1; }

echo "tests:"
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -t . 2>&1 \
    | grep -E '^(ERROR|FAIL):|^Ran |^OK|^FAILED'

if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    .venv/bin/python -c 'from PyQt5.QtWidgets import QApplication; a = QApplication([]); print("Qt can open windows, platform:", a.platformName())' \
        || echo "Qt can't start on this desktop - run 'QT_DEBUG_PLUGINS=1 .venv/bin/python app.py' to see the missing library"
fi

cat <<'EOF'

Next:
 - VS Code: Ctrl+Shift+P > "Python: Select Interpreter" > .venv
 - terminal: source .venv/bin/activate   (then python / pip / pyuic5 use .venv)
EOF
