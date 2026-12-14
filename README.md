<img src="assets/icon.svg" width="64" height="64" alt="">

# esp-ai-usage

Use the Waveshare ESP32-S3-Touch-LCD-1.46 as a desk clock or a Claude and
Codex usage display. Both modes use a single Mac login helper over USB.

## Desk clock

After flashing the firmware, run `bash helper/install.sh --clock`. The helper runs
from `~/Library/Application Support/esp-ai-usage/clock` at login. It sends the Mac's
time and UTC offset every minute and on reconnect. Clock mode skips the Keychain,
CLIProxyAPI and network requests.

Both clocks use 24-hour time with fixed-width Barlow digits. The large digits
are white for the Mac's local time and lilac for Delhi. The date and all
three hands follow the large clock. A sun or crescent marks the hour, a mint
arc marks the minute, and a short coral hand sweeps around the rim.

The hour marker changes color with daylight. The horizon behind the smaller
clock follows that city's sky. The board estimates the sun's height offline
using Sacramento and Delhi city coordinates. If the Mac travels, the local
digits follow its time zone, but the local sky stays on Sacramento time.

* Tap the local face to swap the smaller clock for a partly cloudy, 18°C
  sample. Tap again to bring the time back.
* Swipe left or right to bring Delhi to the center. Tap or swipe to return.
  The board remembers your selection.

The clock keeps ticking while the Mac sleeps if USB power stays on. After a
power loss, it waits for the first sync. The next sync picks up time zone and
daylight saving changes.

## Usage display

Run `bash helper/install.sh` without the clock flag to switch back. The Mac reads
per-account quotas through CLIProxyAPI and sends percentages and reset times
over USB. Login tokens and management keys stay on the Mac.

The screen shows an overview of the 5-hour limits and one page per account. Tap or
swipe to switch, or let it cycle every ten seconds. Long-press the overview to
add or hide the weekly rings. Orange is Claude, green is Codex, amber means
less than 25% left, and red means less than 10%. Unknown windows show no value.
Numbers turn grey when stale, and the screen reports when the helper is offline.
Up to ten accounts fit in each USB message.

## On this Mac

CLIProxyAPI runs at `127.0.0.1:8317` using
`/opt/homebrew/etc/cliproxyapi.conf`. Its management and client keys are stored in
the macOS Keychain under service `esp-ai-usage-cliproxy`, accounts `management`
and `client`. The helper only needs the management key.

Add each account with a fresh proxy login:

```sh
cliproxyapi --claude-login
cliproxyapi --codex-device-login
```

Complete each login yourself in the browser. Repeat for additional accounts.
The helper picks them up within a minute. Avoid copying the native CLIs'
login files into the proxy, because independent token refreshes can conflict.

The helper runs as a login item. To install it, or restart it after a code change:

```sh
bash helper/install.sh
```

To pause it before flashing or running hardware checks, and to start it again:

```sh
launchctl bootout gui/$(id -u)/com.esp-ai-usage.helper
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.esp-ai-usage.helper.plist
```

`bash helper/install.sh --uninstall` removes it. The screen can be unplugged and
plugged back in at any time; the helper finds it again within about 5 seconds,
even if the port name changes.

Logs are in `~/Library/Logs/esp-ai-usage-helper.log`. With no signed-in accounts,
the live screen says "No accounts yet". Sample numbers are only sent with
`--fake`; the installed LaunchAgent uses live data.

## Build and flash

ESP-IDF 5.5.6 is installed in `~/esp/esp-idf` with its own Python 3.12 environment.
For an existing build, enable `CONFIG_LV_FONT_MONTSERRAT_36` in
`idf.py -C firmware menuconfig` if it was previously disabled. Fresh builds
enable it by default. From the repo root:

```sh
export IDF_PYTHON_ENV_PATH="$HOME/.espressif/python_env/idf5.5_py3.12_env"
source "$HOME/esp/esp-idf/export.sh"
idf.py -C firmware build
idf.py -C firmware -p /dev/cu.usbmodem1101 flash
```

Dependencies are locked in `firmware/dependencies.lock`. The display uses the
SPD2010 QSPI driver, LVGL 9.6, touch polling, and two 412×20-pixel PSRAM buffers.
Application logs go to the UART header; boot output can still appear over USB.
Wi-Fi and provider credentials are not configured on the board.

The original 16 MB factory flash and its SHA-256 are in `backups/`. The binary is
excluded from git. Stop the helper and restore it with:

```sh
python -m esptool --chip esp32s3 --port /dev/cu.usbmodem1101 write_flash 0 backups/waveshare-1.46-factory-16MB.bin
```

## Verify

```sh
helper/.venv/bin/python -m unittest discover -s helper/tests -v
helper/.venv/bin/python helper/usage_helper.py --fake --dry-run --once
helper/.venv/bin/python scripts/verify_board.py
```

The last command needs the real board and exclusive use of its USB port. It
checks valid and invalid frames, serial reopening, and the real helper's fake
mode for 45 seconds. It finishes with a clock sync and saves
`artifacts/board-e2e.json`. Restart the LaunchAgent afterward. This does not
verify physical LCD colors, clipping, touch, cable unplugging, or live quotas.

A 3D-printable desk stand for the cover-glass version is in [cad/](cad/README.md).

See [the helper guide](helper/README.md), [USB protocol](docs/protocol.md), and
[hardware and implementation notes](docs/PLAN.md).
