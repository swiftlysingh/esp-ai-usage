<img src="assets/icon.svg" width="64" height="64" alt="">

# esp-ai-usage

Use a Waveshare ESP32-S3-Touch-LCD-1.46 as a USB remote for YouTube Music
or as a Claude and Codex usage display.

## YouTube Music

Audio plays on the Mac through its selected output. The remote controls the
standalone YouTube Music app installed through Helium. The Mac keeps the
sign-in session and a local list of the last 20 songs played since setup.

1. Install YouTube Music as a web app in Helium and sign in. Build and flash
   the ESP using the instructions below. Stop any existing helper before flashing.
2. Run `bash helper/install.sh --music`. This replaces the login helper and
   registers a native messaging host for Music Dial.
3. Open `chrome://extensions` in the same Helium profile, enable Developer mode
   and choose **Load unpacked**. Press Command-Shift-G and enter
   `~/Library/Application Support/esp-ai-usage/music/extension`.
4. Reload the standalone YouTube Music window with Command-R. Play a song to
   start Recents. To save a playlist, open it in the app and click **Pin to dial**.
   This saves up to 200 loaded tracks. Unpin and pin again to refresh the list.

Tap anywhere on the player to play or pause. Swipe left for next or right for
previous. Swipe down for Recents, or up for the live queue when available.
In a list, swipe sideways to change lists, swipe vertically to page through tracks,
tap a row to open it and tap the heading to go back.

The helper starts at login and checks once a minute for a closed app while the
display is awake. It also opens the app on a playback request. If Helium blocks
autoplay, press Play in the app. Browsing saved songs works with the app closed
as long as the Mac is awake.

If USB writes stall after a Mac restart, the helper retries twice, then asks
macOS to reconnect the display once. It checks the serial number saved when
the display last confirmed music mode. This recovery needs libusb, available
with `brew install libusb`.

The backlight drops from 60% to 1% when all Mac displays sleep or the ESP misses
12 seconds of updates. It returns to 60% on the next awake signal. The Mac can
sleep normally. These settings do not keep it awake.

For updates run the music installer again, reload Music Dial in Helium and reload
the app. To remove it, run `bash helper/install.sh --uninstall` and remove Music
Dial in Helium. Cached song names, thumbnail URLs and pins stay in
`~/Library/Application Support/esp-ai-usage/music/library.json` until deleted.

## Usage display
The Mac reads per-account quotas through CLIProxyAPI and sends percentages and
reset times over USB. Login tokens and management keys stay on the Mac.

The screen shows an overview of the 5-hour limits and one page per account. Tap or
swipe to switch, or let it cycle every ten seconds. Long-press the overview to
add or hide the weekly rings. Orange is Claude, green is Codex, amber means
less than 25% left, and red means less than 10%. Unknown windows show no value.
Numbers turn grey when stale, and the screen reports when the helper is offline.
Up to ten accounts fit in each USB message.

### Usage helper on this Mac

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
From the repo root:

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

For music, run the following commands with a Python environment that has
`pyserial`, `Pillow` and `libusb1`. The music installer creates one under
Application Support.

```sh
make -C sim run
PY="$HOME/Library/Application Support/esp-ai-usage/music/.venv/bin/python"
"$PY" scripts/verify_music.py
```

The simulator renders the player and song list. The script tests the native
messaging relay, simulated USB, library and playback commands without audio.
For a hardware check, stop the helper, run the script with
`--port /dev/cu.usbmodem…` using the board's actual path and restart the helper.
It reads back the backlight duty after display sleep, wake and a missed heartbeat.

For the usage display, run the following commands.

```sh
helper/.venv/bin/python -m unittest discover -s helper/tests -v
helper/.venv/bin/python helper/usage_helper.py --fake --dry-run --once
helper/.venv/bin/python scripts/verify_board.py
```

The last command needs the real board and exclusive use of its USB port. It
checks valid and invalid frames, serial reopening, and the real helper's fake
mode for 45 seconds, then saves `artifacts/board-e2e.json`. It leaves sample
numbers on the screen; restart the LaunchAgent for live data. This does not
verify physical LCD colors, clipping, touch, cable unplugging, or live quotas.

A 3D-printable desk stand for the cover-glass version is in [cad/](cad/README.md).

See [the helper guide](helper/README.md), [USB protocol](docs/protocol.md), and
[hardware and implementation notes](docs/PLAN.md).
