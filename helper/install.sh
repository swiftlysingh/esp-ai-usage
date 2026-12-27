#!/bin/bash
# Install the helper as a login item (user LaunchAgent) and start it.
# Safe to run again after changing the code: it restarts the agent.
# ./install.sh --uninstall stops it and removes the plist.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
LABEL="com.esp-ai-usage.helper"
DEST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

MUSIC="$HOME/Library/Application Support/esp-ai-usage/music"
HOSTS="$HOME/Library/Application Support/net.imput.helium/NativeMessagingHosts"
HOST="$HOSTS/com.esp_ai_usage.music.json"
SCRIPT=usage_helper.py
if [[ "${1:-}" == "--uninstall" ]]; then
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
    rm -f "$DEST" "$HOST"
    echo "Stopped and removed $LABEL"
    exit 0
fi

if [[ "${1:-}" == "--music" ]]; then
    umask 077
    mkdir -p "$MUSIC/extension" "$HOSTS"
    cp "$ROOT"/{music,music_helper,native_host,usage_helper}.py "$ROOT"/{requirements.txt,com.esp-ai-usage.helper.plist} "$MUSIC/"
    cp "$ROOT"/../extension/* "$MUSIC/extension/"
    ROOT="$MUSIC"
    SCRIPT=music_helper.py
    python3 -m venv "$ROOT/.venv"
    "$ROOT/.venv/bin/python" -m pip install --quiet --disable-pip-version-check Pillow libusb1
    python3 - "$ROOT" "$HOST" <<'PY'
import base64, hashlib, json, pathlib, shlex, sys
root, host = map(pathlib.Path, sys.argv[1:])
key = json.loads((root / "extension/manifest.json").read_text())["key"]
digest = hashlib.sha256(base64.b64decode(key)).hexdigest()
identifier = "".join(chr(ord("a") + int(c, 16)) for c in digest[:32])
# Helium starts native hosts with a minimal PATH.
script = root / "native_host"
script.write_text("#!/bin/sh\nexec " + shlex.join([str(root / ".venv/bin/python"),
                                                 str(root / "native_host.py")]) + "\n")
script.chmod(0o700)
host.write_text(json.dumps(dict(name="com.esp_ai_usage.music", description="Music Dial",
                                path=str(script), type="stdio",
                                allowed_origins=[f"chrome-extension://{identifier}/"])))
PY
    echo "Load unpacked in Helium: $ROOT/extension"
fi

if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
    python3 -m venv "$ROOT/.venv"
fi
"$ROOT/.venv/bin/pip" install --quiet --disable-pip-version-check -r "$ROOT/requirements.txt"

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

python3 - "$ROOT" "$HOME" "$DEST" "$SCRIPT" <<'PY'
import pathlib, sys
root, home, dest, script = sys.argv[1:]
text = (pathlib.Path(root) / "com.esp-ai-usage.helper.plist").read_text()
repl = {
    "__PYTHON__": str(pathlib.Path(root) / ".venv" / "bin" / "python"),
    "__SCRIPT__": str(pathlib.Path(root) / script),
    "__HELPER__": root,
    "__HOME__": home,
}
for key, value in repl.items():
    if key not in text:
        raise SystemExit(f"plist template is missing {key}")
    text = text.replace(key, value)
pathlib.Path(dest).write_text(text)
PY

# Bootstrap can fail while the old agent is still exiting. Older versions
# of launchctl don't support --wait.
launchctl bootout --wait "$DOMAIN/$LABEL" 2>/dev/null ||
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$DEST"
echo "Installed and started $LABEL (runs at every login)"
echo "Log: $HOME/Library/Logs/esp-ai-usage-helper.log"
