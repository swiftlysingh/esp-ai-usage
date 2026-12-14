# Mac helper

The helper sends one JSON line over USB to the round screen. Use `--clock`
to send just the time and local UTC offset. In usage mode it reads Claude
and Codex usage from CLIProxyAPI on the Mac.

The board never sees a token or the management key. The key stays in the macOS Keychain (`service` `esp-ai-usage-cliproxy`, `account` `management`).

## Try it

From this directory:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
python3 usage_helper.py --fake --dry-run --once
```

`--fake` sends canned numbers for two Claude accounts and one Codex account, so the screen can be built before any accounts are logged in. `--dry-run` prints the line instead of opening a serial port. `--once` does a single cycle and exits.

Live data, still printed instead of sent:

```bash
python3 usage_helper.py --dry-run --once
```

Leave it running and it writes the latest line to the Espressif USB port (VID `0x303A`) every 60 seconds. Pass `--port` if you want a specific device.

On macOS the helper clears RTS before clearing DTR and disables hangup-on-close.
Hardware checks confirmed that forcing both signals low before opening still
resets this board, so the order matters. On reconnect the helper resends after
the board's hello and closes any partial frame with a newline.

The wire format has a ten-account cap and a 2000-byte limit. Each account's label
is its note from CLIProxyAPI's control panel if you set one (open
http://127.0.0.1:8317/management.html, edit the credential, fill in Note), otherwise
the part of the email before the @. Either way it's clipped to twelve ASCII
characters, with spaces turned into dashes. Account
quotas are polled every five minutes. Upstream errors preserve the last numbers;
after fifteen minutes without a successful parse, they are marked stale.

## Login item

```bash
./install.sh --clock      # start the clock now and at every login
./install.sh              # switch to the usage display
./install.sh --uninstall  # stop and remove
```

`install.sh` creates `.venv`, installs `pyserial`, writes
`~/Library/LaunchAgents/com.esp-ai-usage.helper.plist` and starts it. Run it again
after changing the code to restart the helper. macOS lists it under System
Settings > General > Login Items & Extensions as a Python background item.

Clock mode keeps its copy of the helper and Python environment under
`~/Library/Application Support/esp-ai-usage/clock`. The clock keeps ticking
if the Mac stops sending updates. It needs a new sync after losing power.

Logs go to `~/Library/Logs/esp-ai-usage-helper.log`, one line per change (screen
plugged or unplugged, proxy down or back, account count), so it stays small.

Unplugging is fine: the helper checks for the screen every 5 seconds, finds it by
USB vendor ID even if the port name changes, and sends the latest numbers as soon
as it's back. In usage mode the screen keeps the last numbers and switches to "Mac helper
offline" after 10 minutes without data.

Cost: about 19 MB of memory (Activity Monitor) and about 0.03% of one CPU core. It wakes once a
second, re-reads the account list from the proxy every minute, and asks each
account's usage every five minutes.

## Flags

| Flag | Default | |
|---|---|---|
| `--clock` | off | Sync time without using the Keychain or proxy |
| `--fake` | off | Canned, slowly changing numbers |
| `--dry-run` | off | Print lines to stdout |
| `--once` | off | One cycle, then exit |
| `--port PATH` | auto | Serial device. Otherwise the first USB VID `0x303A` |
| `--base-url` | `http://127.0.0.1:8317` | CLIProxyAPI |
| `--quota-interval` | `300` | Seconds between usage calls per account |
| `--send-interval` | `60` | Seconds between lines |
| `-v` | off | More log detail on stderr |

A bad management key stops further admin calls for 30 minutes. Five wrong keys lock localhost out, so the helper never guesses and never retries a 401 quickly.
