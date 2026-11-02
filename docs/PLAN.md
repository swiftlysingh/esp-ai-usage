# esp-ai-usage build plan

A round desk screen that shows how much Claude and Codex usage is left on each
account, fed over USB by a small helper on the Mac mini.

```
CLIProxyAPI (holds the accounts, renews logins)
   │  admin API on 127.0.0.1:8317 (management key)
   ▼
helper/  (Python, launchd)  ── one JSON line every 60 s over USB ──►  firmware/  (ESP-IDF + LVGL)
```

The board never sees a token, a Wi-Fi password, or an API key. It only gets
percentages, reset times and status.

## Hardware

Waveshare ESP32-S3-Touch-LCD-1.46 (plain 1.46, 1.46B or 1.46C: same PCB, different
cover glass). ESP32-S3R8, 8 MB octal PSRAM, 16 MB flash, native USB-Serial/JTAG on
`/dev/cu.usbmodem*`. Factory flash backup: `backups/waveshare-1.46-factory-16MB.bin`
(restore with `esptool write-flash 0 <file>`).

Pins (from Waveshare's ESP-IDF demo, `Display_SPD2010.h` and friends):

| Signal | Pin |
|---|---|
| LCD QSPI D0 / D1 / D2 / D3 | GPIO46 / 45 / 42 / 41 |
| LCD QSPI CLK / CS | GPIO40 / 21 |
| LCD reset | TCA9554 EXIO2 (expander bit P1), not a GPIO |
| LCD TE | GPIO18 (wired, unused by the demo) |
| Backlight | GPIO5, LEDC PWM 5 kHz 13-bit, active high |
| I2C SDA / SCL (shared) | GPIO11 / GPIO10, 400 kHz |
| I2C devices | TCA9554 0x20, SPD2010 touch 0x53, PCF85063 RTC 0x51, QMI8658 IMU 0x6B |
| Touch reset / INT | TCA9554 EXIO1 (P0) / GPIO4 |
| Battery hold / power key | GPIO7 / GPIO6 (not needed on USB power) |
| Debug UART header | TX GPIO43, RX GPIO44 |
| Do not touch | GPIO19/20 (USB), GPIO26-37 (flash + octal PSRAM) |

## Wire protocol (Mac → board)

Newline-terminated JSON, at most ~2 KB per line, sent every 60 s and right after
the port opens. Short keys keep parsing cheap.

```json
{"v":1,"now":1793581200,"accounts":[
 {"id":"a1b2c3d4","p":"claude","label":"work","h5":{"left":72,"reset":1793590000},"wk":{"left":55,"reset":1794000000},"st":"ok","last":true},
 {"id":"01234567","p":"codex","label":"main","h5":{"left":88,"reset":1793586000},"wk":{"left":41,"reset":1794100000},"st":"cooldown","retry":1793588000}]}
```

- `now`: Mac clock (Unix seconds). The board counts down to resets from this, no Wi-Fi/NTP.
- `left`: percent remaining, 0-100. A missing window means unknown, never "100".
- `st`: `ok` | `cooldown` | `error` | `signin` (needs re-login) | `stale`.
- `last`: this account served the most recent proxied request (optional).

Board → Mac: one `{"hello":1,"fw":"0.1.0"}` line at boot. Nothing else needed.

## Mac helper (`helper/`)

Python 3, stdlib + `pyserial`. Runs as a user LaunchAgent.

1. **List accounts** every 5 min:
   `GET http://127.0.0.1:8317/v8/management/credentials`
   with `Authorization: Bearer <management key>`.
   Use `files[].auth_index`, `provider`, `email`/`label`, `status`, `unavailable`,
   `next_retry_after`, and for Codex `id_token.chatgpt_account_id`.
2. **Quota per account** via
   `POST /v8/management/requests/api-call` (the proxy swaps `$TOKEN$` for the real token):
   - Claude: `GET https://api.anthropic.com/api/oauth/usage`, headers
     `Authorization: Bearer $TOKEN$`, `anthropic-beta: oauth-2025-04-20`,
     `User-Agent: claude-cli/<version> (external, cli)`.
     Read `five_hour` / `seven_day` → `utilization` (percent used) and `resets_at` (ISO).
   - Codex: `GET https://chatgpt.com/backend-api/wham/usage`, headers
     `Authorization: Bearer $TOKEN$`, `ChatGPT-Account-Id: <chatgpt_account_id>`.
     Read `rate_limit.primary_window` / `secondary_window` → `used_percent`,
     `reset_at` (Unix s), `limit_window_seconds`. Classify windows by length, not slot.
   - The proxy answers 200 with `{status_code, header, body}`; `body` is a string to
     parse again. Treat upstream 429 as "back off and keep last numbers".
3. **Last-used account** (optional): set `observability.usage.usage-statistics-enabled: true`
   and pop `GET /v8/management/observability/usage/queue?count=50`; the newest record's
   `auth_index` is the account that served the last request. Popping removes records,
   so the helper must be the only consumer.
4. **Serial**: find `/dev/cu.usbmodem*` (Espressif VID 0x303A). On macOS, keep DTR
   asserted during open, clear RTS, then clear DTR and disable HUPCL. Opening with
   both signals low caused a real reset in hardware checks because macOS asserts
   the lines before pyserial clears them. The tested order avoids the reset.
   Write the line and reopen on unplug.
5. **Safety**: the management key lives in the macOS Keychain. Stop and show
   `signin`/`error` on HTTP 401: five wrong keys locks localhost out for 30 minutes.
   Never log `api-call` bodies that could echo headers.
6. `--fake` mode sends canned numbers so the screen can be built before any accounts exist.

## CLIProxyAPI setup

- `brew install cliproxyapi` (8.0.50). Service config: `/opt/homebrew/etc/cliproxyapi.conf`.
- In that file set `server.host: "127.0.0.1"` (default empty = all interfaces) and
  `management.secret-key: <key>`. The key is bcrypt-hashed into the file on first
  start, so put the plain key in the Keychain first.
- `brew services start cliproxyapi`.
- Add accounts: `cliproxyapi --claude-login` and `cliproxyapi --codex-device-login`
  (one per account; each opens a browser or prints a code). Don't copy login files
  between the proxy and the native CLIs: two tools renewing one login logs one out.
- Without a secret key the admin API returns 404.

## Firmware (`firmware/`)

ESP-IDF v5.5.x, LVGL 9 (via `esp_lvgl_port`), components:
`espressif/esp_lcd_spd2010` (display), `espressif/esp_lcd_touch_spd2010` >= 2.1.0 (touch;
2.0.x has an I2C read bug on IDF 5.4+), `cJSON` (built into IDF).

Init order: I2C → TCA9554 (reg 0x03 = 0x00, all outputs) → LCD reset pulse on EXIO2
(100 ms low/high) → QSPI bus (SPI2, mode 0, start at 40 MHz, factory uses 80) →
`esp_lcd_new_panel_spd2010` with `use_qspi_interface = 1` and default vendor init →
backlight → touch reset on EXIO1 (50 ms) → LVGL.

Gotchas to handle:
- Draw areas must start and end on x multiples of 4: LVGL rounder `x1 &= ~3; x2 |= 3`.
- Partial flush buffers in PSRAM, ~412×20 px each (a full frame is ~340 KB).
- RGB565 byte swap needed (LVGL 9: swap in the flush callback).
- `swap_xy` isn't supported; keep rotation 0.
- Logs must not share the USB port: `CONFIG_ESP_CONSOLE_UART_DEFAULT=y` (header pins)
  or `CONFIG_ESP_CONSOLE_NONE=y`. ROM boot text still appears on USB before the app;
  the helper ignores non-JSON lines.

sdkconfig: `CONFIG_IDF_TARGET="esp32s3"`, `CONFIG_ESPTOOLPY_FLASHSIZE_16MB=y`,
`CONFIG_ESPTOOLPY_FLASHMODE_QIO=y`, `CONFIG_SPIRAM=y`, `CONFIG_SPIRAM_MODE_OCT=y`,
`CONFIG_SPIRAM_SPEED_80M=y`.

Tasks:
- `usb_link`: `usb_serial_jtag_read_bytes` into a line buffer → cJSON → copy into a
  mutex-protected model. Sends the hello line at boot.
- `ui`: LVGL pages: overview (5-hour ring per account; long-press adds weekly rings) + one page per account
  (5-hour outer ring, weekly inner ring, % left, reset countdown, status badge).
  Swipe or tap to switch; auto-cycle every 10 s. Ring colors: Claude orange, Codex green;
  turn amber under 25% left, red under 10%.
- Staleness: no line for 10 min → grey rings + "Mac helper offline".
  "Waiting for Mac…" before the first line.

## Build order

1. Back up the factory flash. *(done if `backups/*.bin` exists)*
2. Install ESP-IDF v5.5 (own Python 3.12 if the system 3.15 is too new for it).
3. Firmware milestone A: panel lights up, one static ring. Confirms pins, clock, byte order.
4. Milestone B: parse JSON typed over USB, draw real pages.
5. Helper with `--fake`, then the LaunchAgent. *(done: `helper/install.sh`)*
6. Install CLIProxyAPI, log in accounts, switch the helper to live data.
7. Extras: last-used marker, 90% alert sound, night dimming, touch tweaks.

## Stand

Custom holder and base for the cover-glass version, generated from Waveshare's 3D
model: see `cad/README.md`. Published alternative: `redaphid/waveshare-round-stand`
(MIT), `stl/large/Dock for straight cable - cover glass.stl`.
