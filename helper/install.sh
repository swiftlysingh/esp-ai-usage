#!/bin/bash
# Install the helper as a login item (user LaunchAgent) and start it.
# Safe to run again after changing the code: it restarts the agent.
# ./install.sh --uninstall stops it and removes the plist.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
LABEL="com.esp-ai-usage.helper"
DEST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

if [[ "${1:-}" == "--uninstall" ]]; then
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
    rm -f "$DEST"
    echo "Stopped and removed $LABEL"
    exit 0
fi

if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
    python3 -m venv "$ROOT/.venv"
fi
"$ROOT/.venv/bin/pip" install --quiet --disable-pip-version-check -r "$ROOT/requirements.txt"

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

python3 - "$ROOT" "$HOME" "$DEST" <<'PY'
import pathlib, sys
root, home, dest = sys.argv[1:]
text = (pathlib.Path(root) / "com.esp-ai-usage.helper.plist").read_text()
repl = {
    "__PYTHON__": str(pathlib.Path(root) / ".venv" / "bin" / "python"),
    "__SCRIPT__": str(pathlib.Path(root) / "usage_helper.py"),
    "__HELPER__": root,
    "__HOME__": home,
}
for key, value in repl.items():
    if key not in text:
        raise SystemExit(f"plist template is missing {key}")
    text = text.replace(key, value)
pathlib.Path(dest).write_text(text)
PY

# Restart if it was already loaded, so code changes take effect.
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$DEST"
echo "Installed and started $LABEL (runs at every login)"
echo "Log: $HOME/Library/Logs/esp-ai-usage-helper.log"
