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

TARGET="$ROOT"
if [[ "${1:-}" == "--clock" ]]; then
    # The helper must survive deleting the checkout it was installed from.
    TARGET="$HOME/Library/Application Support/esp-ai-usage/clock"
    mkdir -p "$TARGET"
    install -m 644 "$ROOT/usage_helper.py" "$TARGET/usage_helper.py"
elif [[ $# -ne 0 ]]; then
    echo "Usage: $0 [--clock|--uninstall]" >&2
    exit 1
fi

if [[ ! -x "$TARGET/.venv/bin/python" ]]; then
    python3 -m venv "$TARGET/.venv"
fi
"$TARGET/.venv/bin/pip" install --quiet --disable-pip-version-check -r "$ROOT/requirements.txt"

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

python3 - "$ROOT" "$TARGET" "$HOME" "$DEST" "${1:-}" <<'PY'
import pathlib, plistlib, sys
root, target, home, dest, mode = sys.argv[1:]
template = pathlib.Path(root) / "com.esp-ai-usage.helper.plist"
job = plistlib.loads(template.read_bytes())
job["ProgramArguments"] = [target + "/.venv/bin/python", target + "/usage_helper.py"]
if mode == "--clock":
    job["ProgramArguments"].append(mode)
job["WorkingDirectory"] = target
for key in ("StandardOutPath", "StandardErrorPath"):
    job[key] = job[key].replace("__HOME__", home)
pathlib.Path(dest).write_bytes(plistlib.dumps(job))
PY

# Restart if it was already loaded, so code changes take effect.
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$DEST"
echo "Installed and started $LABEL (runs at every login)"
echo "Log: $HOME/Library/Logs/esp-ai-usage-helper.log"
