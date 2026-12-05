# Mac helper

A small Python program that reads Claude, Codex and Antigravity usage from CLIProxyAPI on this Mac and sends one JSON line over USB to the round screen.

The board never sees a token or the management key. The key stays in the macOS Keychain (`service` `esp-ai-usage-cliproxy`, `account` `management`).

## Try it

From this directory:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
python3 usage_helper.py --fake --dry-run --once
```

`--fake` sends canned numbers for two Claude accounts, one Codex account and one Antigravity account with two quota groups, so the screen can be built before any accounts are logged in. `--dry-run` prints the line instead of opening a serial port. `--once` does a single cycle and exits.

Live data, still printed instead of sent:

```bash
python3 usage_helper.py --dry-run --once
```

Leave it running and it writes the latest line to the Espressif USB port (VID `0x303A`) every 60 seconds. Pass `--port` if you want a specific device.

On macOS the helper clears RTS before clearing DTR and disables hangup-on-close.
Hardware checks confirmed that forcing both signals low before opening still
resets this board, so the order matters. On reconnect the helper resends after
the board's hello and closes any partial frame with a newline.

The wire format has a ten-row cap and a 2000-byte limit. Each account's label
is its note from CLIProxyAPI's control panel if you set one (open
http://127.0.0.1:8317/management.html, edit the credential, fill in Note), otherwise
the part of the email before the @. Either way it's clipped to twelve ASCII
characters, with spaces turned into dashes. Account
quotas are polled every five minutes. Upstream errors preserve the last numbers;
after fifteen minutes without a successful parse, they are marked stale.

## Antigravity

Antigravity logins carry the Google Cloud project ID CLIProxyAPI stored at login.
The helper asks Google's Cloud Code API for the quota summary the same way
CLIProxyAPI's management panel does: `POST v1internal:retrieveUserQuotaSummary`
with `{"project": "<project_id>"}`, through the proxy so the token never leaves it.
It tries `daily-cloudcode-pa.googleapis.com`, then
`daily-cloudcode-pa.sandbox.googleapis.com`, then `cloudcode-pa.googleapis.com`,
and stops at the first answer with quota groups. A 429 stops there and backs off.

Each quota group (Gemini models, Claude and GPT models) has its own 5-hour and
weekly limit, so each one is its own row and page, named `Gemini` or `Claude+GPT`
on the screen. Percent left is rounded down. A login with no project ID shows as
an error and is never polled. The project ID is never logged or sent to the screen.

## Login item

```bash
./install.sh              # install, start now, and start at every login
./install.sh --uninstall  # stop and remove
```

`install.sh` creates `.venv`, installs `pyserial`, writes
`~/Library/LaunchAgents/com.esp-ai-usage.helper.plist` and starts it. Run it again
after changing the code to restart the helper. macOS lists it under System
Settings > General > Login Items & Extensions as a Python background item.

Logs go to `~/Library/Logs/esp-ai-usage-helper.log`, one line per change (screen
plugged or unplugged, proxy down or back, account count), so it stays small.

Unplugging is fine: the helper checks for the screen every 5 seconds, finds it by
USB vendor ID even if the port name changes, and sends the latest numbers as soon
as it's back. The screen shows the last numbers it got and switches to "Mac helper
offline" after 10 minutes without data.

Cost: about 19 MB of memory (Activity Monitor) and about 0.03% of one CPU core. It wakes once a
second, re-reads the account list from the proxy every minute, and asks each
account's usage every five minutes.

## Flags

| Flag | Default | |
|---|---|---|
| `--fake` | off | Canned, slowly changing numbers |
| `--dry-run` | off | Print lines to stdout |
| `--once` | off | One cycle, then exit |
| `--port PATH` | auto | Serial device. Otherwise the first USB VID `0x303A` |
| `--base-url` | `http://127.0.0.1:8317` | CLIProxyAPI |
| `--quota-interval` | `300` | Seconds between usage calls per account |
| `--send-interval` | `60` | Seconds between lines |
| `-v` | off | More log detail on stderr |

A bad management key stops further admin calls for 30 minutes. Five wrong keys lock localhost out, so the helper never guesses and never retries a 401 quickly.
